//! Lowerer for `linked_exile_return (phase: exile)` effect nodes into
//! [`Operation::LinkedExileSetup`] (Wave 4 / schema-v6).
//!
//! Admits the four closed timing modes in scope:
//! - `"source_departure"` (CR 610.3 single-trigger, `spec.schema_version == 2`,
//!   `ExileLinkLifetime::ReturnOnSourceDeparture`, `controller == "owner"`, `tapped == false`)
//! - `"linked_ability"` (CR 607.2a two-trigger, `spec.schema_version == 3`,
//!   `spec.schema_version == 7` with `batch_departure_scope: "two_target_lands"`,
//!   or `spec.schema_version == 8` with `fading_scope: "creature" | "land"`,
//!   `ExileLinkLifetime::LinkedSourceEffect`)
//! - `"immediate"` (instant blink, `spec.schema_version == 1`,
//!   `ExileLinkLifetime::LinkedSourceEffect`)
//! - `"next_end_step"` (slow blink, `spec.schema_version == 1`,
//!   `ExileLinkLifetime::LinkedSourceEffect`)
//!
//! Supported `cards` bindings:
//! - `"$targets"` -> [`LinkedExileSubject::Targets`] over `0..targets.len()`
//! - `"$target.0"` -> [`LinkedExileSubject::Targets`] over `[0]` (requires 1 target)
//! - `"$source.zone_object"` -> [`LinkedExileSubject::SourceObject`] (requires empty targets,
//!   non-spell source, and non-`source_departure` timing)
//!
//! Out-of-scope shapes (`public_end_step_scope`,
//! non-target `batch_departure_scope` such as `all_lands` / `other_controlled_permanents`,
//! `announced_opponents`, `opponent_monarch`,
//! `owner_next_end_step`, `controller_next_end_step`, `next_combat`, non-empty
//! `entry_counters` / `keywords`, `transformed: true`, `graveyard_exile_sacrifice_return`,
//! `$controller`, `$event.permanent_object`, and mismatched `spec.schema_version`) fail closed
//! with explicit diagnostics.

pub(super) mod cohorts;
pub(super) mod delayed_blink;
pub(crate) mod activation_pair;
pub(crate) mod assimilation;
pub(crate) mod death_copy;
pub(crate) mod hideaway;

pub(crate) mod hand;

use std::collections::BTreeSet;

use serde_json::{Map, Value};

use np_card_program::artifacts::CardType;
use np_card_program::artifacts::TokenDefinition;
use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::{
    LinkedBattlefieldSet, LinkedEntryCounter, LinkedExileSubject, Operation, SameNameExileScope,
};
use np_game_types::object::ExileLinkLifetime;
use np_game_types::object::Zone;

use super::context::{LoweringContext, LoweringResult, err};

const EXILE_KEYS: &[&str] = &["op", "phase", "binding_id", "cards", "spec"];

const REQUIRED_SPEC_KEYS: &[&str] = &[
    "controller",
    "entry_counters",
    "keywords",
    "schema_version",
    "tapped",
    "timing",
];

const OPTIONAL_SPEC_KEYS: &[&str] = &[
    "batch_departure_scope",
    "destination",
    "fading_scope",
    "same_name_scope",
    "transformed",
];

const FORBIDDEN_SPEC_KEYS: &[(&str, &str)] = &[
    ("public_end_step_scope", "public_end_step_scope"),
    ("announced_opponents", "announced_opponents"),
];

fn require_exact_keys(
    map: &Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<()> {
    if map.len() == expected.len() && expected.iter().all(|k| map.contains_key(*k)) {
        Ok(())
    } else {
        Err(err(format!(
            "{label} has unexpected fields: got {:?}, expected {:?}",
            map.keys().collect::<BTreeSet<_>>(),
            expected
        )))
    }
}

fn req_str<'a>(map: &'a Map<String, Value>, key: &str, label: &str) -> LoweringResult<&'a str> {
    map.get(key)
        .ok_or_else(|| err(format!("{label} missing required field `{key}`")))?
        .as_str()
        .ok_or_else(|| err(format!("{label} field `{key}` must be a string")))
}

fn req_bool(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<bool> {
    map.get(key)
        .ok_or_else(|| err(format!("{label} missing required field `{key}`")))?
        .as_bool()
        .ok_or_else(|| err(format!("{label} field `{key}` must be a boolean")))
}

/// Parse `spec.entry_counters` (`[[name, amount], ...]`) for
/// `linked_exile_return` nodes using `quorune/linked_exile_return_model.py` rules.
pub(crate) fn parse_linked_entry_counters(
    spec: &Map<String, Value>,
    schema_version: u16,
    label: &str,
) -> LoweringResult<Vec<LinkedEntryCounter>> {
    let Some(raw) = spec.get("entry_counters") else {
        return Ok(Vec::new());
    };
    let arr = raw
        .as_array()
        .ok_or_else(|| err(format!("{label} field `entry_counters` must be an array")))?;
    let mut result = Vec::with_capacity(arr.len());
    let mut seen = BTreeSet::new();
    for item in arr {
        let pair = item.as_array().ok_or_else(|| {
            err(format!(
                "{label} `entry_counters` entries must be `[name, amount]` pairs"
            ))
        })?;
        if pair.len() != 2 {
            return Err(err(format!(
                "{label} `entry_counters` entries must be `[name, amount]` pairs"
            )));
        }
        let name = pair[0].as_str().ok_or_else(|| {
            err(format!(
                "{label} `entry_counters` counter name must be a string"
            ))
        })?;
        let amount = pair[1]
            .as_u64()
            .and_then(|n| u32::try_from(n).ok())
            .ok_or_else(|| {
                err(format!(
                    "{label} `entry_counters` amount must be a positive integer"
                ))
            })?;
        if !(1..=3).contains(&amount) {
            return Err(err(format!(
                "{label} `entry_counters` amount {amount} is outside 1..=3"
            )));
        }
        if !matches!(name, "+1/+1" | "flying" | "vigilance" | "lifelink") {
            return Err(err(format!(
                "{label} `entry_counters` kind `{name}` is not supported"
            )));
        }
        if !seen.insert(name) {
            return Err(err(format!(
                "{label} `entry_counters` must not repeat `{name}`"
            )));
        }
        let kind = super::quantities::lower_counter_kind(name, schema_version)?;
        let counter = LinkedEntryCounter {
            kind,
            count: amount,
        };
        counter
            .validate()
            .map_err(|e| err(format!("invalid linked entry counter: {e}")))?;
        result.push(counter);
    }
    Ok(result)
}

fn req_empty_array(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<()> {
    let arr = map
        .get(key)
        .ok_or_else(|| err(format!("{label} missing required field `{key}`")))?
        .as_array()
        .ok_or_else(|| err(format!("{label} field `{key}` must be an array")))?;
    if !arr.is_empty() {
        return Err(err(format!(
            "{label} with non-empty `{key}` is not supported"
        )));
    }
    Ok(())
}

fn req_u16(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<u16> {
    map.get(key)
        .ok_or_else(|| err(format!("{label} missing required field `{key}`")))?
        .as_u64()
        .and_then(|n| u16::try_from(n).ok())
        .ok_or_else(|| err(format!("{label} field `{key}` must be a u16 integer")))
}

fn validate_spec_keys(spec: &Map<String, Value>) -> LoweringResult<()> {
    for (forbidden, label) in FORBIDDEN_SPEC_KEYS {
        if spec.contains_key(*forbidden) {
            return Err(err(format!(
                "linked_exile_return (phase: exile) with `{label}` is not supported"
            )));
        }
    }
    for key in spec.keys() {
        if !REQUIRED_SPEC_KEYS.contains(&key.as_str())
            && !OPTIONAL_SPEC_KEYS.contains(&key.as_str())
        {
            return Err(err(format!(
                "linked_exile_return (phase: exile) spec has unsupported field `{key}`"
            )));
        }
    }
    for key in REQUIRED_SPEC_KEYS {
        if !spec.contains_key(*key) {
            return Err(err(format!(
                "linked_exile_return (phase: exile) spec missing required field `{key}`"
            )));
        }
    }
    Ok(())
}

/// Returns `true` when `curr` is the companion `phase: "return"` node for a
/// CR 610.3 `source_departure` `phase: "exile"` node in `prev`.
///
/// For `source_departure`, the runtime performs the return immediately when the
/// source leaves the battlefield without using the stack, so the companion
/// `effect_nodes[1]` (`phase: "return"`) must be skipped rather than emitted as
/// an immediate `Operation::ReturnLinkedExiled`.
pub(super) fn is_paired_source_departure_return(prev: &Value, curr: &Value) -> bool {
    let (Some(prev_map), Some(curr_map)) = (prev.as_object(), curr.as_object()) else {
        return false;
    };
    if prev_map.get("op").and_then(Value::as_str) != Some("linked_exile_return")
        || curr_map.get("op").and_then(Value::as_str) != Some("linked_exile_return")
        || prev_map.get("phase").and_then(Value::as_str) != Some("exile")
        || curr_map.get("phase").and_then(Value::as_str) != Some("return")
    {
        return false;
    }
    let Some(prev_binding) = prev_map.get("binding_id").and_then(Value::as_str) else {
        return false;
    };
    if prev_binding.is_empty()
        || curr_map.get("binding_id").and_then(Value::as_str) != Some(prev_binding)
    {
        return false;
    }
    let prev_timing = prev_map
        .get("spec")
        .and_then(Value::as_object)
        .and_then(|s| s.get("timing"))
        .and_then(Value::as_str);
    let curr_timing = curr_map
        .get("spec")
        .and_then(Value::as_object)
        .and_then(|s| s.get("timing"))
        .and_then(Value::as_str);
    prev_timing == Some("source_departure") && curr_timing == Some("source_departure")
}

pub(super) fn lower_immediate_subtype_draw(
    ctx: &LoweringContext<'_>, ability: &super::input::AbilityIR, targets: &[TargetRequirement],
) -> LoweringResult<Option<Vec<Operation>>> {
    use serde_json::json;
    if ability.template_id() != Some("linked-return-matching-creature-subtype-draw-v1") {
        return Ok(None);
    }
    let invalid = || err("subtype draw needs the exact controlled-creature return and printed condition");
    if ctx.schema_version != 6 || ability.event != "resolve" || ability.active_zone != "stack"
        || !ability.modes.is_empty()
        || !["target.revalidate_resolution", "zone.draw.library_to_hand", "zone.linked_exile_return.fixed",
            "zone.linked_exile_return.post_return_creature_subtype_draw"].iter().all(|cap| ability.has_capability(cap))
        || !matches!(targets, [target] if LinkedExileSubject::matches_controlled_creature(target))
        || !ctx.face.is_some_and(|face| face.oracle_text.trim() ==
            "Exile target creature you control, then return it to the battlefield under its owner's control. If that creature is a Bird, Frog, Otter, or Rat, draw a card.")
    {
        return Err(invalid());
    }
    let [exile, returned, draw] = ability.effects.as_slice() else { return Err(invalid()); };
    let binding = exile.get("binding_id").and_then(Value::as_str)
        .filter(|binding| !binding.is_empty()).ok_or_else(invalid)?;
    let spec = json!({"controller":"owner","entry_counters":[],"keywords":[],
        "schema_version":1,"tapped":false,"timing":"immediate"});
    if *exile != json!({"binding_id":binding,"cards":"$targets","op":"linked_exile_return","phase":"exile","spec":spec})
        || *returned != json!({"binding_id":binding,"op":"linked_exile_return","phase":"return","spec":spec})
        || *draw != json!({"count":1,"op":"draw","player":"$controller",
            "post_return_creature_subtype_draw":binding,"private":true})
    {
        return Err(invalid());
    }
    Ok(Some(vec![
        Operation::LinkedExileSetup { lifetime: ExileLinkLifetime::LinkedSourceEffect,
            subject: LinkedExileSubject::Targets { slots: vec![0] }},
        Operation::ReturnLinkedWithSubtypeDraw {
            subtypes: ["bird","frog","otter","rat"].map(str::to_owned).to_vec(),
        }
    ]))
}

pub(super) fn lower_immediate_first_strike(
    ctx: &LoweringContext<'_>, ability: &super::input::AbilityIR, targets: &[TargetRequirement],
) -> LoweringResult<Option<Vec<Operation>>> {
    use serde_json::json;
    let Some(spec) = ability.effects.first().and_then(|effect| effect.get("spec")) else { return Ok(None); };
    if spec["keywords"] != json!(["First Strike"]) {
        return Ok(None);
    }
    let invalid = || err("first-strike return needs the exact controlled-creature blink");
    if ctx.schema_version != 6 || ability.event != "resolve" || ability.active_zone != "stack"
        || !ability.modes.is_empty() || !ability.has_capability("combat.damage.participation.strike_steps")
        || !ability.has_capability("zone.linked_exile_return.fixed")
        || !matches!(targets, [target] if LinkedExileSubject::matches_controlled_creature(target))
        || *spec != json!({"controller":"owner","entry_counters":[],"keywords":["First Strike"],
            "schema_version":1,"tapped":false,"timing":"immediate"})
    {
        return Err(invalid());
    }
    let [exile, returned] = ability.effects.as_slice() else { return Err(invalid()); };
    let binding = exile.get("binding_id").and_then(Value::as_str)
        .filter(|binding| !binding.is_empty()).ok_or_else(invalid)?;
    if *exile != json!({"binding_id":binding,"cards":"$targets","op":"linked_exile_return","phase":"exile","spec":spec})
        || *returned != json!({"binding_id":binding,"op":"linked_exile_return","phase":"return","spec":spec})
    {
        return Err(invalid());
    }
    Ok(Some(vec![
        Operation::LinkedExileSetup { lifetime: ExileLinkLifetime::LinkedSourceEffect, subject: LinkedExileSubject::Targets { slots: vec![0] }},
        Operation::ReturnLinkedWithFirstStrike,
    ]))
}

pub(super) fn lower_post_return_subtype_counter(
    ctx: &LoweringContext<'_>,
    ability: &super::input::AbilityIR,
    targets: &[TargetRequirement],
) -> LoweringResult<Option<Vec<Operation>>> {
    if ability.template_id() != Some("linked-return-subtype-counter-v1") {
        return Ok(None);
    }
    use np_card_program::artifacts::instruction::CounterKind;

    let invalid = || err("invalid linked post-return subtype-counter clause");
    if ctx.schema_version != 6 || ability.event != "resolve" || ability.active_zone != "stack"
        || !ability.has_capability("zone.linked_exile_return.post_return_subtype_counter")
        || !matches!(targets, [target] if LinkedExileSubject::matches_controlled_creature(target))
    {
        return Err(invalid());
    }
    let [exile, ret, counter] = &ability.effects[..] else { return Err(invalid()) };
    let binding = exile.get("binding_id").and_then(Value::as_str)
        .filter(|binding| !binding.is_empty()).ok_or_else(invalid)?;
    let spec = serde_json::json!({
        "controller": "owner", "entry_counters": [], "keywords": [],
        "schema_version": 17, "tapped": false, "timing": "immediate",
    });
    let phase = |phase| serde_json::json!({
        "op": "linked_exile_return", "binding_id": binding, "phase": phase, "spec": spec,
    });
    let mut expected_exile = phase("exile");
    expected_exile["cards"] = serde_json::json!("$targets");
    if *exile != expected_exile || *ret != phase("return") || *counter != phase("post_return_counter") {
        return Err(invalid());
    }
    Ok(Some(vec![
        Operation::LinkedExileSetup {
            lifetime: ExileLinkLifetime::LinkedSourceEffect,
            subject: LinkedExileSubject::Targets { slots: vec![0] },
        },
        Operation::ReturnLinkedExiledWithSubtypeCounter {
            subtype: "spirit".into(),
            counter: LinkedEntryCounter { kind: CounterKind::PlusOnePlusOne, count: 1 },
        },
    ]))
}

fn lower_entrant_departure_exile(
    ctx: &LoweringContext<'_>, ability: &super::input::AbilityIR,
    map: &Map<String, Value>, spec: &Map<String, Value>, targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use np_card_program::artifacts::AbilityKind;
    use np_card_program::artifacts::TriggerEvent;
    use np_card_program::event_spec::EntryComparison;
    use serde_json::json;
    let invalid = || err("entrant exile requires its intervening comparison and paired source departure");
    let binding = req_str(map, "binding_id", "entrant exile")?;
    if ctx.has_instruction_children() || !targets.is_empty() || ability.target_schema.is_some()
        || !matches!(ability.effects.as_slice(), [exile, returned]
            if exile.as_object() == Some(map)
            && *returned == json!({"op":"linked_exile_return","binding_id":binding,"phase":"return","spec":spec}))
        || serde_json::to_value(spec).ok() != Some(json!({"controller":"owner","entry_counters":[],"keywords":[],
            "schema_version":2,"tapped":false,"timing":"source_departure"}))
        || !["resolution.event_object.fixed_result", "trigger.event.normalized_zone_change",
            "zone.exile_until_source_departure.fixed", "zone.linked_exile_return.fixed"]
            .iter().all(|cap| ability.has_capability(cap))
        || !matches!(crate::lowering::triggers::lower_trigger(ctx, ability)?,
            Some(AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) })
                if sub == EntryComparison::TwoOtherCreatures.subscription())
    {
        return Err(invalid());
    }
    Ok(Operation::LinkedExileSetup {
        lifetime: ExileLinkLifetime::ReturnOnSourceDeparture, subject: LinkedExileSubject::ZoneEntrant,
    })
}

fn lower_damage_source_blink(
    ability: &super::input::AbilityIR,
    map: &Map<String, Value>,
    spec: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    let binding = req_str(map, "binding_id", "combat damage source blink")?;
    let ret = serde_json::json!({
        "op": "linked_exile_return", "binding_id": binding, "phase": "return", "spec": spec,
    });
    let exact_spec = serde_json::json!({
        "controller": "owner", "entry_counters": [], "keywords": [],
        "schema_version": 1, "tapped": false, "timing": "immediate",
    });
    let expected_optional = serde_json::json!({
        "op": "offer_optional_effect", "player": "$controller", "effects": [map, ret],
    });
    if !targets.is_empty() || ability.target_schema.is_some()
        || ability.event != "damage.dealt" || ability.active_zone != "battlefield"
        || ability.template_id() != Some("fixed-typed-effect-public-damage-trigger-v1")
        || !ability.has_capability("trigger.event.normalized_damage")
        || !ability.has_capability("zone.linked_exile_return.fixed")
        || exact_spec.as_object() != Some(spec)
        || ability.effects != [expected_optional]
    {
        return Err(err("unsupported exact combat damage source blink"));
    }
    Ok(Operation::LinkedExileSetup {
        lifetime: ExileLinkLifetime::LinkedSourceEffect,
        subject: LinkedExileSubject::CombatDamageSource,
    })
}

fn lower_same_name_exile(
    ctx: &LoweringContext<'_>,
    exile: &Map<String, Value>,
    spec: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    let ability = ctx.current_ability.ok_or_else(|| err("same-name exile requires source entry"))?;
    let scope = match req_str(spec, "same_name_scope", "same-name exile")? {
        "opponents" => SameNameExileScope::Opponents,
        "anchor_controller" => SameNameExileScope::AnchorController,
        _ => return Err(err("unsupported same-name exile scope")),
    };
    let binding = req_str(exile, "binding_id", "same-name exile")?;
    let ret = serde_json::json!({
        "op": "linked_exile_return", "binding_id": binding, "phase": "return", "spec": spec,
    });
    if spec.len() != 7
        || req_u16(spec, "schema_version", "same-name exile")? != 5
        || req_str(spec, "timing", "same-name exile")? != "source_departure"
        || req_str(spec, "controller", "same-name exile")? != "owner"
        || req_bool(spec, "tapped", "same-name exile")?
        || req_str(exile, "cards", "same-name exile")? != "$targets"
        || ability.event != "permanent.enter.self"
        || ability.active_zone != "battlefield"
        || ability.template_id() != Some("conditional-source-same-name-exile-v1")
        || !ability.has_capability("zone.exile_until_source_departure.same_name_public_set")
        || !matches!(targets, [anchor] if LinkedExileSubject::matches_same_name_anchor(anchor))
        || !matches!(&ability.effects[..], [first, last] if first.as_object() == Some(exile) && last == &ret)
    {
        return Err(err("unsupported same_name_scope source-departure clause"));
    }
    req_empty_array(spec, "entry_counters", "same-name exile")?;
    req_empty_array(spec, "keywords", "same-name exile")?;
    Ok(Operation::LinkedExileSetup {
        lifetime: ExileLinkLifetime::ReturnOnSourceDeparture,
        subject: LinkedExileSubject::SameNameNonlands { scope },
    })
}

fn validate_battlefield_link_pair(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    spec: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<()> {
    let ability = ctx.current_ability.ok_or_else(|| err("linked battlefield set requires a source ability"))?;
    let scope = req_str(spec, "batch_departure_scope", "linked battlefield set")?;
    if !targets.is_empty() {
        return Err(err("linked exile `batch_departure_scope` battlefield sets cannot announce targets"));
    }
    let phase = req_str(map, "phase", "linked battlefield set")?;
    let entry = phase == "exile";
    let (event, companion_event) = if entry {
        ("permanent.enter.self", "permanent.leave.self")
    } else {
        ("permanent.leave.self", "permanent.enter.self")
    };
    let (template, companion_template) = if entry {
        ("linked-batch-exile-v1", "linked-ability-owner-return-v1")
    } else {
        ("linked-ability-owner-return-v1", "linked-batch-exile-v1")
    };
    let check_event = |a: &super::input::AbilityIR, event: &str, template: &str| {
        a.event == event
            && a.active_zone == "battlefield"
            && a.template_id() == Some(template)
            && a.effects.len() == 1
            && a.target_schema.is_none()
            && a.resolved_face_id() == ability.resolved_face_id()
    };
    validate_spec_keys(spec)?;
    let tapped = req_bool(spec, "tapped", "linked battlefield set")?;
    if !matches!(phase, "exile" | "return")
        || !matches!(scope, "all_lands" | "other_controlled_permanents")
        || spec.len() != 7
        || req_u16(spec, "schema_version", "linked battlefield set")? != 7
        || req_str(spec, "timing", "linked battlefield set")? != "linked_ability"
        || req_str(spec, "controller", "linked battlefield set")? != "owner"
        || tapped != (scope == "all_lands")
        || !check_event(ability, event, template)
    {
        return Err(err("unsupported linked exile `batch_departure_scope` battlefield-set envelope"));
    }
    req_empty_array(spec, "entry_counters", "linked battlefield set")?;
    req_empty_array(spec, "keywords", "linked battlefield set")?;

    let binding = req_str(map, "binding_id", "linked battlefield set")?;
    let mut matching = ctx.program.abilities.iter().filter(|candidate| {
        check_event(candidate, companion_event, companion_template)
            && candidate.effects.first().and_then(Value::as_object).is_some_and(|effect| {
                effect.len() == if entry { 4 } else { 5 }
                    && effect.get("op").and_then(Value::as_str) == Some("linked_exile_return")
                    && effect.get("phase").and_then(Value::as_str) == Some(if entry { "return" } else { "exile" })
                    && effect.get("binding_id").and_then(Value::as_str) == Some(binding)
                    && effect.get("spec").and_then(Value::as_object) == Some(spec)
                    && (entry || effect.get("cards").and_then(Value::as_str) == Some("$targets"))
            })
    });
    if binding.is_empty() || matching.next().is_none() || matching.next().is_some()
        || ctx.program.abilities.iter().flat_map(|candidate| &candidate.effects).filter(|effect| {
            effect.get("op").and_then(Value::as_str) == Some("linked_exile_return")
        }).count() != 2
    {
        return Err(err("linked exile `batch_departure_scope` requires one unambiguous source pair"));
    }
    Ok(())
}

fn validate_front_face_return_pair(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    spec: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<()> {
    let ability = ctx.current_ability.ok_or_else(|| err("front-face blink requires a source ability"))?;
    let phase = req_str(map, "phase", "front-face blink")?;
    let binding = req_str(map, "binding_id", "front-face blink")?;
    validate_spec_keys(spec)?;
    req_empty_array(spec, "entry_counters", "front-face blink")?;
    req_empty_array(spec, "keywords", "front-face blink")?;
    if !targets.is_empty()
        || binding.is_empty()
        || !matches!(phase, "exile" | "return")
        || spec.len() != 6
        || req_str(spec, "timing", "front-face blink")? != "immediate"
        || req_str(spec, "controller", "front-face blink")? != "actor"
        || req_bool(spec, "tapped", "front-face blink")?
        || ability.active_zone != "battlefield"
        || !ability.template_id().is_some_and(|template| template.starts_with("ordinary-saga-chapter-"))
    {
        return Err(err("invalid saga front-face blink envelope"));
    }
    let expected_exile = serde_json::json!({
        "op": "linked_exile_return", "phase": "exile", "cards": "$source.zone_object",
        "binding_id": binding, "spec": spec,
    });
    let expected_return = serde_json::json!({
        "op": "linked_exile_return", "phase": "return", "binding_id": binding, "spec": spec,
    });
    if !ability.effects.windows(2).any(|pair| pair[0] == expected_exile && pair[1] == expected_return)
        || (phase == "exile" && expected_exile.as_object() != Some(map))
        || (phase == "return" && expected_return.as_object() != Some(map))
    {
        return Err(err("front-face blink must have an adjacent matching exile and return"));
    }
    Ok(())
}

pub(super) fn validate_extended_linked_return(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    spec: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<()> {
    if spec.contains_key("same_name_scope") {
        return Err(err("same-name linked exile requires the source-departure companion"));
    }
    match spec.get("batch_departure_scope") {
        Some(scope) if matches!(scope.as_str(), Some("all_lands" | "other_controlled_permanents")) => {
            require_exact_keys(map, &["op", "phase", "binding_id", "spec"], "linked battlefield return")?;
            validate_battlefield_link_pair(ctx, map, spec, targets)?;
        }
        Some(scope) if scope.as_str() != Some("two_target_lands") => {
            return Err(err("unsupported linked exile departure scope"));
        }
        _ => {}
    }
    if spec.get("schema_version").and_then(Value::as_u64) == Some(21) {
        validate_front_face_return_pair(ctx, map, spec, targets)?;
    }
    Ok(())
}

/// Lower a `linked_exile_return (phase: exile)` effect node into
/// [`Operation::LinkedExileSetup`].
pub(super) fn lower_linked_exile_setup(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "linked_exile_return (phase: exile) requires schema version 6+",
        ));
    }
    let ability = ctx.current_ability.ok_or_else(|| {
        err("linked_exile_return (phase: exile) lacks its checked source ability")
    })?;
    let is_spell_source = ability.event == "resolve" && ability.active_zone == "stack";

    if map.contains_key("graveyard_exile_sacrifice_return") {
        return Err(err(
            "linked_exile_return (phase: exile) with `graveyard_exile_sacrifice_return` is not supported",
        ));
    }
    require_exact_keys(map, EXILE_KEYS, "linked_exile_return (phase: exile)")?;

    if req_str(map, "op", "linked_exile_return (phase: exile)")? != "linked_exile_return" {
        return Err(err("linked_exile_return (phase: exile) op mismatch"));
    }
    if req_str(map, "phase", "linked_exile_return (phase: exile)")? != "exile" {
        return Err(err("lower_linked_exile_setup requires `phase: \"exile\"`"));
    }
    let binding_id = req_str(map, "binding_id", "linked_exile_return (phase: exile)")?;
    if binding_id.is_empty() {
        return Err(err(
            "linked_exile_return (phase: exile) requires non-empty `binding_id`",
        ));
    }

    let spec = map
        .get("spec")
        .and_then(Value::as_object)
        .ok_or_else(|| err("linked_exile_return (phase: exile) `spec` must be an object"))?;
    validate_spec_keys(spec)?;
    if req_str(map, "cards", "linked exile setup")? == "$event.permanent_object" {
        if ability.event == "creature.enter" {
            return lower_entrant_departure_exile(ctx, ability, map, spec, targets);
        }
        return lower_damage_source_blink(ability, map, spec, targets);
    }
    if spec.contains_key("same_name_scope") {
        return lower_same_name_exile(ctx, map, spec, targets);
    }
    let set_selection = match spec.get("batch_departure_scope").and_then(Value::as_str) {
        Some("all_lands") => Some(LinkedBattlefieldSet::AllLands),
        Some("other_controlled_permanents") => Some(LinkedBattlefieldSet::OtherControlledPermanents),
        _ => None,
    };
    if let Some(selection) = set_selection {
        validate_battlefield_link_pair(ctx, map, spec, targets)?;
        if req_str(map, "cards", "linked battlefield set")? != "$targets" {
            return Err(err("linked battlefield set has unexpected cards binding"));
        }
        return Ok(Operation::LinkedExileSetup {
            lifetime: ExileLinkLifetime::LinkedSourceEffect,
            subject: LinkedExileSubject::BattlefieldSet { selection },
        });
    }

    let fading_scope = match spec.get("fading_scope") {
        None => None,
        Some(raw) => {
            let scope = raw.as_str().ok_or_else(|| {
                err("linked_exile_return spec field `fading_scope` must be a string")
            })?;
            match scope {
                "creature" | "land" => Some(scope),
                other => {
                    return Err(err(format!(
                        "linked_exile_return (phase: exile) has unsupported spec.fading_scope `{other}`"
                    )));
                }
            }
        }
    };

    let batch_departure_scope = match spec.get("batch_departure_scope") {
        None => None,
        Some(raw) => {
            let scope = raw.as_str().ok_or_else(|| {
                err("linked_exile_return spec field `batch_departure_scope` must be a string")
            })?;
            match scope {
                "two_target_lands" => Some(scope),
                other => {
                    return Err(err(format!(
                        "linked_exile_return (phase: exile) with `batch_departure_scope` `{other}` is not supported"
                    )));
                }
            }
        }
    };

    if fading_scope.is_some() && batch_departure_scope.is_some() {
        return Err(err(
            "linked_exile_return cannot combine `fading_scope` and `batch_departure_scope`",
        ));
    }

    let transformed = match spec.get("transformed") {
        None => false,
        Some(raw) => raw.as_bool().ok_or_else(|| {
            err("linked_exile_return spec field `transformed` must be a boolean")
        })?,
    };
    let controller = req_str(spec, "controller", "linked_exile_return spec")?;
    match controller {
        "owner" | "actor" => {}
        other => {
            return Err(err(format!(
                "linked_exile_return (phase: exile) has unsupported spec.controller `{other}`"
            )));
        }
    }
    let timing = req_str(spec, "timing", "linked_exile_return spec")?;
    let (lifetime, expected_schema_version) = match timing {
        "source_departure" => (ExileLinkLifetime::ReturnOnSourceDeparture, 2),
        "linked_ability" => (
            ExileLinkLifetime::LinkedSourceEffect,
            if fading_scope.is_some() {
                8
            } else if batch_departure_scope.is_some() {
                7
            } else {
                3
            },
        ),
        "immediate" if transformed => (
            ExileLinkLifetime::LinkedSourceEffect,
            if controller == "owner" { 16 } else { 4 },
        ),
        "immediate" | "next_end_step" => (ExileLinkLifetime::LinkedSourceEffect, 1),
        other => {
            return Err(err(format!(
                "linked_exile_return (phase: exile) has unsupported spec.timing `{other}`"
            )));
        }
    };

    if transformed && timing != "immediate" {
        return Err(err(
            "linked_exile_return (phase: exile) with `transformed: true` requires spec.timing `immediate`",
        ));
    }
    if transformed && (fading_scope.is_some() || batch_departure_scope.is_some()) {
        return Err(err(
            "linked_exile_return (phase: exile) with `transformed: true` cannot combine scope filters",
        ));
    }
    if fading_scope.is_some() && timing != "linked_ability" {
        return Err(err(
            "linked_exile_return `fading_scope` requires spec.timing `linked_ability`",
        ));
    }
    if batch_departure_scope.is_some() && timing != "linked_ability" {
        return Err(err(
            "linked_exile_return `batch_departure_scope` requires spec.timing `linked_ability`",
        ));
    }

    let spec_schema_version = req_u16(spec, "schema_version", "linked_exile_return spec")?;
    if spec_schema_version == 21 {
        validate_front_face_return_pair(ctx, map, spec, targets)?;
    } else if spec_schema_version != expected_schema_version {
        return Err(err(format!(
            "linked_exile_return (phase: exile) {}timing `{timing}` requires spec.schema_version {expected_schema_version}, got {spec_schema_version}",
            if transformed {
                "with `transformed: true` and "
            } else {
                ""
            }
        )));
    }

    if !spec.contains_key("entry_counters") {
        return Err(err(
            "linked_exile_return spec missing required field `entry_counters`",
        ));
    }
    let entry_counters =
        parse_linked_entry_counters(spec, ctx.schema_version, "linked_exile_return spec")?;
    if transformed && !entry_counters.is_empty() {
        return Err(err(
            "linked_exile_return (phase: exile) with `transformed: true` cannot carry entry_counters",
        ));
    }
    if !entry_counters.is_empty() && !matches!(timing, "immediate" | "next_end_step") {
        return Err(err(format!(
            "linked_exile_return spec with non-empty `entry_counters` is not supported for timing `{timing}`"
        )));
    }
    req_empty_array(spec, "keywords", "linked_exile_return spec")?;
    let tapped = req_bool(spec, "tapped", "linked_exile_return spec")?;

    let destination = match spec.get("destination") {
        None => None,
        Some(raw) => {
            let dest = raw.as_str().ok_or_else(|| {
                err("linked_exile_return spec field `destination` must be a string")
            })?;
            match dest {
                "battlefield" | "hand" => Some(dest),
                other => {
                    return Err(err(format!(
                        "linked_exile_return (phase: exile) has unsupported spec.destination `{other}`"
                    )));
                }
            }
        }
    };
    if tapped && destination == Some("hand") {
        return Err(err(
            "linked_exile_return (phase: exile) returned to hand cannot enter tapped",
        ));
    }
    if !entry_counters.is_empty() && destination == Some("hand") {
        return Err(err(
            "linked_exile_return (phase: exile) returned to hand cannot enter with counters",
        ));
    }
    if transformed {
        if is_spell_source {
            return Err(err(
                "linked_exile_return (phase: exile) with `transformed: true` requires a non-spell source ability",
            ));
        }
        if tapped {
            return Err(err(
                "linked_exile_return (phase: exile) with `transformed: true` requires spec.tapped `false`",
            ));
        }
        if destination == Some("hand") {
            return Err(err(
                "linked_exile_return (phase: exile) with `transformed: true` requires battlefield destination",
            ));
        }
    }

    if lifetime == ExileLinkLifetime::ReturnOnSourceDeparture {
        if is_spell_source {
            return Err(err(
                "linked_exile_return `source_departure` requires a non-spell source ability",
            ));
        }
        if controller != "owner" {
            return Err(err(
                "linked_exile_return `source_departure` requires spec.controller `owner`",
            ));
        }
        if tapped {
            return Err(err(
                "linked_exile_return `source_departure` requires spec.tapped `false`",
            ));
        }
        if destination == Some("hand") {
            return Err(err(
                "linked_exile_return `source_departure` requires battlefield destination",
            ));
        }
    }

    if fading_scope.is_some() {
        if is_spell_source {
            return Err(err(
                "linked_exile_return `fading_scope` requires a non-spell source ability",
            ));
        }
        if controller != "owner" {
            return Err(err(
                "linked_exile_return `fading_scope` requires spec.controller `owner`",
            ));
        }
        if tapped {
            return Err(err(
                "linked_exile_return `fading_scope` requires spec.tapped `false`",
            ));
        }
        if destination == Some("hand") {
            return Err(err(
                "linked_exile_return `fading_scope` requires battlefield destination",
            ));
        }
    }

    if batch_departure_scope.is_some() {
        if is_spell_source {
            return Err(err(
                "linked_exile_return `batch_departure_scope` requires a non-spell source ability",
            ));
        }
        if controller != "owner" {
            return Err(err(
                "linked_exile_return `batch_departure_scope` requires spec.controller `owner`",
            ));
        }
        if tapped {
            return Err(err(
                "linked_exile_return `batch_departure_scope` requires spec.tapped `false`",
            ));
        }
        if destination == Some("hand") {
            return Err(err(
                "linked_exile_return `batch_departure_scope` requires battlefield destination",
            ));
        }
    }

    let cards = req_str(map, "cards", "linked_exile_return (phase: exile)")?;
    if transformed && cards != "$source.zone_object" {
        return Err(err(
            "linked_exile_return (phase: exile) with `transformed: true` requires `cards: \"$source.zone_object\"`",
        ));
    }
    let subject = match cards {
        "$targets" => {
            if targets.is_empty() {
                return Err(err(
                    "linked_exile_return `cards: \"$targets\"` requires at least one target",
                ));
            }
            if fading_scope.is_some() && targets.len() != 1 {
                return Err(err(format!(
                    "linked_exile_return `fading_scope` requires exactly 1 target, got {}",
                    targets.len()
                )));
            }
            if batch_departure_scope == Some("two_target_lands") {
                if targets.len() != 2 {
                    return Err(err(format!(
                        "linked_exile_return `batch_departure_scope: \"two_target_lands\"` requires exactly 2 targets, got {}",
                        targets.len()
                    )));
                }
                if !targets.iter().all(|t| {
                    matches!(t, TargetRequirement::Object { predicate }
                        if predicate.zones == [Zone::Battlefield]
                            && (predicate.types_all.contains(&CardType::Land)
                                || predicate.types_any.as_slice() == [CardType::Land]))
                }) {
                    return Err(err(
                        "linked_exile_return `batch_departure_scope: \"two_target_lands\"` requires land targets",
                    ));
                }
            }
            if targets.len() > usize::from(u8::MAX) {
                return Err(err(
                    "linked_exile_return target count exceeds u8 slot range",
                ));
            }
            let slots = (0..targets.len() as u8).collect();
            LinkedExileSubject::Targets { slots }
        }
        "$target.0" => {
            if batch_departure_scope.is_some() {
                return Err(err(
                    "linked_exile_return `batch_departure_scope` requires `cards: \"$targets\"`",
                ));
            }
            if targets.len() != 1 {
                return Err(err(format!(
                    "linked_exile_return `cards: \"$target.0\"` requires exactly 1 target, got {}",
                    targets.len()
                )));
            }
            LinkedExileSubject::Targets { slots: vec![0] }
        }
        "$source.zone_object" => {
            if fading_scope.is_some() {
                return Err(err(
                    "linked_exile_return `fading_scope` cannot exile `$source.zone_object`",
                ));
            }
            if batch_departure_scope.is_some() {
                return Err(err(
                    "linked_exile_return `batch_departure_scope` cannot exile `$source.zone_object`",
                ));
            }
            if !targets.is_empty() {
                return Err(err(
                    "linked_exile_return `cards: \"$source.zone_object\"` does not accept targets",
                ));
            }
            if is_spell_source {
                return Err(err(
                    "linked_exile_return `cards: \"$source.zone_object\"` is not valid on a resolving spell",
                ));
            }
            if lifetime == ExileLinkLifetime::ReturnOnSourceDeparture {
                return Err(err(
                    "linked_exile_return `source_departure` cannot exile `$source.zone_object`",
                ));
            }
            LinkedExileSubject::SourceObject
        }
        other => {
            return Err(err(format!(
                "linked_exile_return (phase: exile) has unsupported `cards` binding `{other}`"
            )));
        }
    };

    let operation = Operation::LinkedExileSetup { lifetime, subject };
    operation
        .validate()
        .map_err(|e| err(format!("invalid linked exile setup operation: {e}")))?;
    Ok(operation)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use np_card_program::artifacts::object_predicate::ObjectPredicate;
    use serde_json::json;

    #[test]
    fn optional_combat_damage_blink_binds_the_event_source_without_targets() {
        let spec = json!({
            "controller": "owner", "entry_counters": [], "keywords": [],
            "schema_version": 1, "tapped": false, "timing": "immediate",
        });
        let exile = exile_node("blink:damage", "$event.permanent_object", spec.clone());
        let ret = json!({
            "op": "linked_exile_return", "phase": "return", "binding_id": "blink:damage", "spec": spec,
        });
        let (record, mut program) = make_ctx_data("damage.dealt", "battlefield", vec![json!({
            "op":"offer_optional_effect", "player":"$controller", "effects":[exile.clone(), ret],
        })]);
        program.abilities[0].provenance["template_id"] = json!("fixed-typed-effect-public-damage-trigger-v1");
        program.abilities[0].capability_dependencies = vec![
            "trigger.event.normalized_damage".into(), "zone.linked_exile_return.fixed".into(),
        ];
        let lower = |program: &CardProgram, targets: &[TargetRequirement]| {
            let mut ctx = LoweringContext::new(&record, program, 6);
            ctx.current_ability = Some(&program.abilities[0]);
            lower_linked_exile_setup(&ctx, exile.as_object().unwrap(), targets, &mut Vec::new())
        };
        assert_eq!(lower(&program, &[]).unwrap(), Operation::LinkedExileSetup {
            lifetime: ExileLinkLifetime::LinkedSourceEffect, subject: LinkedExileSubject::CombatDamageSource,
        });
        assert!(lower(&program, &[TargetRequirement::Creature]).is_err());
        program.abilities[0].effects[0]["effects"][1]["spec"]["controller"] = json!("actor");
        assert!(lower(&program, &[]).is_err());
    }

    #[test]
    fn post_return_counter_requires_the_exact_ordered_source_triplet() {
        use np_card_program::artifacts::object_predicate::ControllerRelation;
        let spec = json!({
            "controller": "owner", "entry_counters": [], "keywords": [], "schema_version": 17,
            "tapped": false, "timing": "immediate",
        });
        let nodes = vec![
            exile_node("blink:post", "$targets", spec.clone()),
            json!({"op":"linked_exile_return", "phase":"return", "binding_id":"blink:post", "spec":spec}),
            json!({"op":"linked_exile_return", "phase":"post_return_counter", "binding_id":"blink:post", "spec":spec}),
        ];
        let (record, mut program) = make_ctx_data("resolve", "stack", nodes);
        program.abilities[0].provenance["template_id"] = json!("linked-return-subtype-counter-v1");
        program.abilities[0].capability_dependencies.push("zone.linked_exile_return.post_return_subtype_counter".into());
        let target = TargetRequirement::Object { predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature],
            controller: ControllerRelation::ContextController, ..Default::default()
        }};
        let lower = |program: &CardProgram, target: TargetRequirement| lower_post_return_subtype_counter(
            &LoweringContext::new(&record, program, 6), &program.abilities[0], &[target],
        );
        let operations = lower(&program, target.clone()).unwrap().unwrap();
        assert!(matches!(&operations[..], [
            Operation::LinkedExileSetup { .. },
            Operation::ReturnLinkedExiledWithSubtypeCounter { subtype, counter },
        ] if subtype == "spirit" && counter.count == 1));
        assert!(lower(&program, TargetRequirement::Creature).is_err());
        program.abilities[0].effects.swap(1, 2);
        assert!(lower(&program, target).is_err());
    }

    #[test]
    fn linked_same_name_requires_exact_opponent_nonland_and_matching_return() {
        use np_card_program::artifacts::object_predicate::ControllerRelation;
        let target = TargetRequirement::Object { predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_none: vec![CardType::Land],
            controller: ControllerRelation::Opponent,
            ..ObjectPredicate::default()
        }};
        for (raw, expected) in [
            ("opponents", SameNameExileScope::Opponents),
            ("anchor_controller", SameNameExileScope::AnchorController),
        ] {
            let spec = json!({
                "controller": "owner", "entry_counters": [], "keywords": [],
                "schema_version": 5, "tapped": false, "timing": "source_departure",
                "same_name_scope": raw,
            });
            let exile = exile_node("blink:pair", "$targets", spec.clone());
            let ret = json!({
                "op": "linked_exile_return", "phase": "return", "binding_id": "blink:pair",
                "spec": spec,
            });
            let (record, mut program) =
                make_ctx_data("permanent.enter.self", "battlefield", vec![exile.clone(), ret]);
            program.abilities[0].provenance["template_id"] = json!("conditional-source-same-name-exile-v1");
            program.abilities[0].capability_dependencies.push("zone.exile_until_source_departure.same_name_public_set".into());
            let lower = |program: &CardProgram, target: TargetRequirement| {
                let mut ctx = LoweringContext::new(&record, program, 6);
                ctx.current_ability = Some(&program.abilities[0]);
                lower_linked_exile_setup(&ctx, exile.as_object().unwrap(), &[target], &mut Vec::new())
            };
            assert_eq!(lower(&program, target.clone()).unwrap(), Operation::LinkedExileSetup {
                lifetime: ExileLinkLifetime::ReturnOnSourceDeparture,
                subject: LinkedExileSubject::SameNameNonlands { scope: expected },
            });
            assert!(lower(&program, TargetRequirement::Creature).is_err());
            program.abilities[0].effects[1]["spec"]["tapped"] = json!(true);
            assert!(lower(&program, target.clone()).is_err());
        }
    }

    #[test]
    fn front_face_saga_blink_requires_matching_adjacent_pair() {
        let spec = json!({
            "controller": "actor", "entry_counters": [], "keywords": [],
            "schema_version": 21, "tapped": false, "timing": "immediate",
        });
        let exile = json!({
            "op": "linked_exile_return", "phase": "exile", "binding_id": "blink:test",
            "cards": "$source.zone_object", "spec": spec,
        });
        let ret = json!({
            "op": "linked_exile_return", "phase": "return", "binding_id": "blink:test",
            "spec": spec,
        });
        let (record, mut program) = make_ctx_data("saga.chapter", "battlefield", vec![exile.clone(), ret.clone()]);
        program.abilities[0].provenance["template_id"] = json!("ordinary-saga-chapter-3-v1");
        let lower = |program: &CardProgram, index: usize| {
            let mut ctx = LoweringContext::new(&record, program, 6);
            ctx.current_ability = Some(&program.abilities[0]);
            ctx.current_instruction_index = Some(index);
            super::super::instructions::lower_instruction(&ctx, &program.abilities[0].effects[index], &[])
        };
        assert!(matches!(lower(&program, 0).unwrap(), Operation::LinkedExileSetup {
            subject: LinkedExileSubject::SourceObject, ..
        }));
        assert!(matches!(lower(&program, 1).unwrap(), Operation::ReturnLinkedExiled {
            transformed: false, delayed_next_end_step: false, ..
        }));
        program.abilities[0].effects[1]["binding_id"] = json!("blink:unrelated");
        assert!(lower(&program, 0).is_err());
        assert!(lower(&program, 1).is_err());
    }

    #[test]
    fn linked_battlefield_set_checks_the_departure_companion_and_subject() {
        let spec = json!({
            "batch_departure_scope": "all_lands", "controller": "owner", "entry_counters": [],
            "keywords": [], "schema_version": 7, "tapped": true, "timing": "linked_ability",
        });
        let exile = json!({
            "op": "linked_exile_return", "phase": "exile", "binding_id": "linked:pair",
            "cards": "$targets", "spec": spec,
        });
        let companion = json!({
            "op": "linked_exile_return", "phase": "return", "binding_id": "linked:pair",
            "spec": spec,
        });
        let (record, mut program) = make_ctx_data("permanent.enter.self", "battlefield", vec![exile.clone()]);
        program.abilities[0].provenance["template_id"] = json!("linked-batch-exile-v1");
        let departure = AbilityIR {
            event: "permanent.leave.self".into(),
            active_zone: "battlefield".into(),
            face_id: Some("front".into()),
            effects: vec![companion.clone()],
            provenance: json!({"template_id": "linked-ability-owner-return-v1"}),
            ..AbilityIR::default()
        };
        program.abilities.push(departure);
        let lower = |program: &CardProgram, targets: &[TargetRequirement]| {
            let mut ctx = LoweringContext::new(&record, program, 6);
            ctx.current_ability = Some(&program.abilities[0]);
            lower_linked_exile_setup(&ctx, exile.as_object().unwrap(), targets, &mut Vec::new())
        };
        assert_eq!(lower(&program, &[]).unwrap(), Operation::LinkedExileSetup {
            lifetime: ExileLinkLifetime::LinkedSourceEffect,
            subject: LinkedExileSubject::BattlefieldSet { selection: LinkedBattlefieldSet::AllLands },
        });
        assert!(lower(&program, &[land_target()]).is_err());
        program.abilities[1].effects[0]["binding_id"] = json!("linked:other");
        assert!(lower(&program, &[]).is_err());
        program.abilities[1].effects[0] = companion;
        program.abilities[1].effects[0]["spec"]["tapped"] = json!(false);
        assert!(lower(&program, &[]).is_err());
    }

    fn land_target() -> TargetRequirement {
        TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Land],
                ..Default::default()
            },
        }
    }

    fn make_ctx_data(event: &str, zone: &str, effects: Vec<Value>) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: format!("card-1:{event}:front:n1"),
            ability_id: format!("card-1:{event}:front:n1"),
            face_id: Some("front".to_string()),
            event: event.to_string(),
            active_zone: zone.to_string(),
            destination: (event == "resolve").then(|| "graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: Vec::new(),
            coverage: vec!["generated_oracle_ir".to_string()],
            effects,
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card-1".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: if event == "resolve" {
                "Instant"
            } else {
                "Enchantment"
            }
            .to_string(),
            mana_cost: Some("{2}{W}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "card-1".to_string(),
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            fingerprint: "0".repeat(64),
            trust_level: "trusted".to_string(),
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                type_line: record.type_line.clone(),
                ..Default::default()
            }],
            abilities: vec![ability],
            ..Default::default()
        };
        (record, program)
    }

    fn lower_with(
        schema_version: u16,
        event: &str,
        zone: &str,
        effect: Value,
        targets: &[TargetRequirement],
    ) -> LoweringResult<Operation> {
        let (record, program) = make_ctx_data(event, zone, vec![effect.clone()]);
        let base = LoweringContext::new(&record, &program, schema_version);
        let ctx = base
            .for_ability(&program.abilities[0])
            .unwrap()
            .for_instruction(0);
        let map = effect.as_object().unwrap();
        let mut derivatives = Vec::new();
        lower_linked_exile_setup(&ctx, map, targets, &mut derivatives)
    }

    fn exile_node(binding_id: &str, cards: &str, spec: Value) -> Value {
        json!({
            "op": "linked_exile_return",
            "phase": "exile",
            "binding_id": binding_id,
            "cards": cards,
            "spec": spec,
        })
    }

    fn return_node(binding_id: &str, timing: &str, schema_version: u16) -> Value {
        json!({
            "op": "linked_exile_return",
            "phase": "return",
            "binding_id": binding_id,
            "spec": {
                "controller": "owner",
                "entry_counters": [],
                "keywords": [],
                "schema_version": schema_version,
                "tapped": false,
                "timing": timing,
            }
        })
    }

    #[test]
    fn lowers_source_departure_targets() {
        let effect = exile_node(
            "blink:banishing-light",
            "$targets",
            json!({
                "controller": "owner",
                "entry_counters": [],
                "keywords": [],
                "schema_version": 2,
                "tapped": false,
                "timing": "source_departure",
            }),
        );
        let op = lower_with(
            6,
            "permanent.enter.self",
            "battlefield",
            effect,
            &[TargetRequirement::Creature],
        )
        .unwrap();
        assert_eq!(
            op,
            Operation::LinkedExileSetup {
                lifetime: ExileLinkLifetime::ReturnOnSourceDeparture,
                subject: LinkedExileSubject::Targets { slots: vec![0] },
            }
        );
    }

    #[test]
    fn lowers_linked_ability_targets() {
        let effect = exile_node(
            "ability-exile:oring",
            "$targets",
            json!({
                "controller": "owner",
                "entry_counters": [],
                "keywords": [],
                "schema_version": 3,
                "tapped": false,
                "timing": "linked_ability",
            }),
        );
        let op = lower_with(
            6,
            "permanent.enter.self",
            "battlefield",
            effect,
            &[TargetRequirement::Creature],
        )
        .unwrap();
        assert_eq!(
            op,
            Operation::LinkedExileSetup {
                lifetime: ExileLinkLifetime::LinkedSourceEffect,
                subject: LinkedExileSubject::Targets { slots: vec![0] },
            }
        );
    }

    #[test]
    fn lowers_immediate_targets_multi_and_actor_and_tapped() {
        // Multi-target with controller: actor (e.g. Ghostly Flicker)
        let flicker = exile_node(
            "blink:ghostly-flicker",
            "$targets",
            json!({
                "controller": "actor",
                "entry_counters": [],
                "keywords": [],
                "schema_version": 1,
                "tapped": false,
                "timing": "immediate",
            }),
        );
        let op = lower_with(
            6,
            "resolve",
            "stack",
            flicker,
            &[TargetRequirement::Creature, TargetRequirement::Creature],
        )
        .unwrap();
        assert_eq!(
            op,
            Operation::LinkedExileSetup {
                lifetime: ExileLinkLifetime::LinkedSourceEffect,
                subject: LinkedExileSubject::Targets { slots: vec![0, 1] },
            }
        );

        // Single target with tapped: true (e.g. Eldrazi Displacer)
        let displacer = exile_node(
            "blink:displacer",
            "$target.0",
            json!({
                "controller": "owner",
                "entry_counters": [],
                "keywords": [],
                "schema_version": 1,
                "tapped": true,
                "timing": "immediate",
            }),
        );
        let op = lower_with(
            6,
            "activate",
            "battlefield",
            displacer,
            &[TargetRequirement::Creature],
        )
        .unwrap();
        assert_eq!(
            op,
            Operation::LinkedExileSetup {
                lifetime: ExileLinkLifetime::LinkedSourceEffect,
                subject: LinkedExileSubject::Targets { slots: vec![0] },
            }
        );
    }

    #[test]
    fn lowers_immediate_and_next_end_step_source_object() {
        for timing in ["immediate", "next_end_step"] {
            let effect = exile_node(
                "blink:self",
                "$source.zone_object",
                json!({
                    "controller": "owner",
                    "entry_counters": [],
                    "keywords": [],
                    "schema_version": 1,
                    "tapped": false,
                    "timing": timing,
                }),
            );
            let op = lower_with(6, "activate", "battlefield", effect, &[]).unwrap();
            assert_eq!(
                op,
                Operation::LinkedExileSetup {
                    lifetime: ExileLinkLifetime::LinkedSourceEffect,
                    subject: LinkedExileSubject::SourceObject,
                }
            );
        }
    }

    #[test]
    fn lowers_next_end_step_targets() {
        let effect = exile_node(
            "blink:touch",
            "$targets",
            json!({
                "controller": "owner",
                "entry_counters": [],
                "keywords": [],
                "schema_version": 1,
                "tapped": false,
                "timing": "next_end_step",
            }),
        );
        let op = lower_with(
            6,
            "activate",
            "hand",
            effect,
            &[TargetRequirement::Creature],
        )
        .unwrap();
        assert_eq!(
            op,
            Operation::LinkedExileSetup {
                lifetime: ExileLinkLifetime::LinkedSourceEffect,
                subject: LinkedExileSubject::Targets { slots: vec![0] },
            }
        );
    }

    #[test]
    fn detects_paired_source_departure_return_node() {
        let exile = exile_node(
            "blink:1",
            "$targets",
            json!({
                "controller": "owner",
                "entry_counters": [],
                "keywords": [],
                "schema_version": 2,
                "tapped": false,
                "timing": "source_departure",
            }),
        );
        let ret_same = return_node("blink:1", "source_departure", 2);
        let ret_other_binding = return_node("blink:2", "source_departure", 2);
        let ret_immediate = return_node("blink:1", "immediate", 1);

        assert!(is_paired_source_departure_return(&exile, &ret_same));
        assert!(!is_paired_source_departure_return(
            &exile,
            &ret_other_binding
        ));
        assert!(!is_paired_source_departure_return(&exile, &ret_immediate));
        assert!(!is_paired_source_departure_return(&ret_same, &exile));
    }

    #[test]
    fn lowers_fading_scope_linked_ability_targets() {
        for (scope, target) in [
            ("creature", TargetRequirement::Creature),
            ("land", land_target()),
        ] {
            let effect = exile_node(
                "ability-exile:parallax",
                "$targets",
                json!({
                    "controller": "owner",
                    "entry_counters": [],
                    "fading_scope": scope,
                    "keywords": [],
                    "schema_version": 8,
                    "tapped": false,
                    "timing": "linked_ability",
                }),
            );
            let op = lower_with(6, "activate", "battlefield", effect, &[target]).unwrap();
            assert_eq!(
                op,
                Operation::LinkedExileSetup {
                    lifetime: ExileLinkLifetime::LinkedSourceEffect,
                    subject: LinkedExileSubject::Targets { slots: vec![0] },
                }
            );
        }
    }

    #[test]
    fn rejects_invalid_fading_scope_shapes() {
        let targets = [TargetRequirement::Creature];
        let cases = [
            (
                "fading_scope",
                json!({
                    "controller": "owner",
                    "entry_counters": [],
                    "fading_scope": "artifact",
                    "keywords": [],
                    "schema_version": 8,
                    "tapped": false,
                    "timing": "linked_ability",
                }),
            ),
            (
                "spec.schema_version",
                json!({
                    "controller": "owner",
                    "entry_counters": [],
                    "fading_scope": "creature",
                    "keywords": [],
                    "schema_version": 3,
                    "tapped": false,
                    "timing": "linked_ability",
                }),
            ),
            (
                "linked_ability",
                json!({
                    "controller": "owner",
                    "entry_counters": [],
                    "fading_scope": "creature",
                    "keywords": [],
                    "schema_version": 2,
                    "tapped": false,
                    "timing": "source_departure",
                }),
            ),
            (
                "controller",
                json!({
                    "controller": "actor",
                    "entry_counters": [],
                    "fading_scope": "creature",
                    "keywords": [],
                    "schema_version": 8,
                    "tapped": false,
                    "timing": "linked_ability",
                }),
            ),
            (
                "tapped",
                json!({
                    "controller": "owner",
                    "entry_counters": [],
                    "fading_scope": "creature",
                    "keywords": [],
                    "schema_version": 8,
                    "tapped": true,
                    "timing": "linked_ability",
                }),
            ),
            (
                "battlefield destination",
                json!({
                    "controller": "owner",
                    "destination": "hand",
                    "entry_counters": [],
                    "fading_scope": "creature",
                    "keywords": [],
                    "schema_version": 8,
                    "tapped": false,
                    "timing": "linked_ability",
                }),
            ),
        ];

        for (expected_fragment, spec) in cases {
            let effect = exile_node("ability-exile:bad-fading", "$targets", spec.clone());
            let err = lower_with(6, "activate", "battlefield", effect, &targets).unwrap_err();
            assert!(
                err.message.contains(expected_fragment),
                "spec {spec} expected error containing `{expected_fragment}`, got: {}",
                err.message
            );
        }

        let valid_fading = json!({
            "controller": "owner",
            "entry_counters": [],
            "fading_scope": "creature",
            "keywords": [],
            "schema_version": 8,
            "tapped": false,
            "timing": "linked_ability",
        });
        assert!(
            lower_with(
                6,
                "activate",
                "battlefield",
                exile_node(
                    "ability-exile:bad-fading",
                    "$source.zone_object",
                    valid_fading.clone()
                ),
                &[],
            )
            .is_err()
        );
        assert!(
            lower_with(
                6,
                "resolve",
                "stack",
                exile_node("ability-exile:bad-fading", "$targets", valid_fading.clone()),
                &targets,
            )
            .is_err()
        );
        assert!(
            lower_with(
                6,
                "activate",
                "battlefield",
                exile_node("ability-exile:bad-fading", "$targets", valid_fading),
                &[TargetRequirement::Creature, TargetRequirement::Creature],
            )
            .is_err()
        );
    }

    #[test]
    fn lowers_batch_departure_two_target_lands() {
        let effect = exile_node(
            "ability-exile:petradon",
            "$targets",
            json!({
                "batch_departure_scope": "two_target_lands",
                "controller": "owner",
                "entry_counters": [],
                "keywords": [],
                "schema_version": 7,
                "tapped": false,
                "timing": "linked_ability",
            }),
        );
        let op = lower_with(
            6,
            "permanent.enter.self",
            "battlefield",
            effect,
            &[land_target(), land_target()],
        )
        .unwrap();
        assert_eq!(
            op,
            Operation::LinkedExileSetup {
                lifetime: ExileLinkLifetime::LinkedSourceEffect,
                subject: LinkedExileSubject::Targets { slots: vec![0, 1] },
            }
        );
    }

    #[test]
    fn lowers_batch_departure_two_target_lands_types_any_and_rejects_multi_type() {
        let effect = exile_node(
            "ability-exile:petradon",
            "$targets",
            json!({
                "batch_departure_scope": "two_target_lands",
                "controller": "owner",
                "entry_counters": [],
                "keywords": [],
                "schema_version": 7,
                "tapped": false,
                "timing": "linked_ability",
            }),
        );
        let land_any = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_any: vec![CardType::Land],
                ..Default::default()
            },
        };
        let op = lower_with(
            6,
            "permanent.enter.self",
            "battlefield",
            effect.clone(),
            &[land_any.clone(), land_any.clone()],
        )
        .unwrap();
        assert_eq!(
            op,
            Operation::LinkedExileSetup {
                lifetime: ExileLinkLifetime::LinkedSourceEffect,
                subject: LinkedExileSubject::Targets { slots: vec![0, 1] },
            }
        );

        let land_or_creature = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_any: vec![CardType::Land, CardType::Creature],
                ..Default::default()
            },
        };
        assert!(
            lower_with(
                6,
                "permanent.enter.self",
                "battlefield",
                effect,
                &[land_any, land_or_creature],
            )
            .is_err()
        );
    }

    #[test]
    fn rejects_invalid_batch_departure_scope_shapes() {
        let two_lands = [land_target(), land_target()];
        let cases = [
            (
                "batch_departure_scope",
                json!({
                    "batch_departure_scope": "all_lands",
                    "controller": "owner",
                    "entry_counters": [],
                    "keywords": [],
                    "schema_version": 7,
                    "tapped": false,
                    "timing": "linked_ability",
                }),
            ),
            (
                "batch_departure_scope",
                json!({
                    "batch_departure_scope": "other_controlled_permanents",
                    "controller": "owner",
                    "entry_counters": [],
                    "keywords": [],
                    "schema_version": 7,
                    "tapped": false,
                    "timing": "linked_ability",
                }),
            ),
            (
                "spec.schema_version",
                json!({
                    "batch_departure_scope": "two_target_lands",
                    "controller": "owner",
                    "entry_counters": [],
                    "keywords": [],
                    "schema_version": 3,
                    "tapped": false,
                    "timing": "linked_ability",
                }),
            ),
            (
                "linked_ability",
                json!({
                    "batch_departure_scope": "two_target_lands",
                    "controller": "owner",
                    "entry_counters": [],
                    "keywords": [],
                    "schema_version": 2,
                    "tapped": false,
                    "timing": "source_departure",
                }),
            ),
            (
                "controller",
                json!({
                    "batch_departure_scope": "two_target_lands",
                    "controller": "actor",
                    "entry_counters": [],
                    "keywords": [],
                    "schema_version": 7,
                    "tapped": false,
                    "timing": "linked_ability",
                }),
            ),
            (
                "tapped",
                json!({
                    "batch_departure_scope": "two_target_lands",
                    "controller": "owner",
                    "entry_counters": [],
                    "keywords": [],
                    "schema_version": 7,
                    "tapped": true,
                    "timing": "linked_ability",
                }),
            ),
            (
                "battlefield destination",
                json!({
                    "batch_departure_scope": "two_target_lands",
                    "controller": "owner",
                    "destination": "hand",
                    "entry_counters": [],
                    "keywords": [],
                    "schema_version": 7,
                    "tapped": false,
                    "timing": "linked_ability",
                }),
            ),
        ];

        for (expected_fragment, spec) in cases {
            let effect = exile_node("ability-exile:bad-batch", "$targets", spec.clone());
            let err = lower_with(6, "permanent.enter.self", "battlefield", effect, &two_lands)
                .unwrap_err();
            assert!(
                err.message.contains(expected_fragment),
                "spec {spec} expected error containing `{expected_fragment}`, got: {}",
                err.message
            );
        }

        let valid_batch = json!({
            "batch_departure_scope": "two_target_lands",
            "controller": "owner",
            "entry_counters": [],
            "keywords": [],
            "schema_version": 7,
            "tapped": false,
            "timing": "linked_ability",
        });
        assert!(
            lower_with(
                6,
                "permanent.enter.self",
                "battlefield",
                exile_node("ability-exile:bad-batch", "$target.0", valid_batch.clone()),
                &[land_target()],
            )
            .is_err()
        );
        assert!(
            lower_with(
                6,
                "permanent.enter.self",
                "battlefield",
                exile_node(
                    "ability-exile:bad-batch",
                    "$source.zone_object",
                    valid_batch.clone()
                ),
                &[],
            )
            .is_err()
        );
        assert!(
            lower_with(
                6,
                "resolve",
                "stack",
                exile_node("ability-exile:bad-batch", "$targets", valid_batch.clone()),
                &two_lands,
            )
            .is_err()
        );
        assert!(
            lower_with(
                6,
                "permanent.enter.self",
                "battlefield",
                exile_node("ability-exile:bad-batch", "$targets", valid_batch.clone()),
                &[land_target()],
            )
            .is_err()
        );
        assert!(
            lower_with(
                6,
                "permanent.enter.self",
                "battlefield",
                exile_node("ability-exile:bad-batch", "$targets", valid_batch),
                &[TargetRequirement::Creature, land_target()],
            )
            .is_err()
        );
    }

    #[test]
    fn rejects_out_of_scope_spec_variants() {
        let targets = [TargetRequirement::Creature];
        let cases = [
            (
                "same_name_scope",
                json!({
                    "controller": "owner",
                    "entry_counters": [],
                    "keywords": [],
                    "same_name_scope": "anchor_controller",
                    "schema_version": 5,
                    "tapped": false,
                    "timing": "source_departure",
                }),
            ),
            (
                "public_end_step_scope",
                json!({
                    "controller": "owner",
                    "entry_counters": [],
                    "keywords": [],
                    "public_end_step_scope": "all_creatures",
                    "schema_version": 14,
                    "tapped": false,
                    "timing": "next_end_step",
                }),
            ),
            (
                "batch_departure_scope",
                json!({
                    "batch_departure_scope": "all_lands",
                    "controller": "owner",
                    "entry_counters": [],
                    "keywords": [],
                    "schema_version": 7,
                    "tapped": true,
                    "timing": "linked_ability",
                }),
            ),
            (
                "announced_opponents",
                json!({
                    "announced_opponents": true,
                    "controller": "owner",
                    "entry_counters": [],
                    "keywords": [],
                    "schema_version": 6,
                    "tapped": false,
                    "timing": "source_departure",
                }),
            ),
            (
                "opponent_monarch",
                json!({
                    "controller": "owner",
                    "entry_counters": [],
                    "keywords": [],
                    "schema_version": 24,
                    "tapped": false,
                    "timing": "opponent_monarch",
                }),
            ),
            (
                "controller_next_end_step",
                json!({
                    "controller": "owner",
                    "entry_counters": [],
                    "keywords": [],
                    "schema_version": 15,
                    "tapped": false,
                    "timing": "controller_next_end_step",
                }),
            ),
            (
                "owner_next_end_step",
                json!({
                    "controller": "owner",
                    "entry_counters": [],
                    "keywords": [],
                    "schema_version": 22,
                    "tapped": false,
                    "timing": "owner_next_end_step",
                }),
            ),
            (
                "entry_counters",
                json!({
                    "controller": "owner",
                    "entry_counters": [{ "kind": "+1/+1", "count": 1 }],
                    "keywords": [],
                    "schema_version": 1,
                    "tapped": false,
                    "timing": "immediate",
                }),
            ),
            (
                "keywords",
                json!({
                    "controller": "owner",
                    "entry_counters": [],
                    "keywords": ["Haste"],
                    "schema_version": 1,
                    "tapped": false,
                    "timing": "immediate",
                }),
            ),
            (
                "transformed",
                json!({
                    "controller": "owner",
                    "entry_counters": [],
                    "keywords": [],
                    "schema_version": 1,
                    "tapped": false,
                    "timing": "immediate",
                    "transformed": true,
                }),
            ),
            (
                "spec.schema_version",
                json!({
                    "controller": "owner",
                    "entry_counters": [],
                    "keywords": [],
                    "schema_version": 20,
                    "tapped": false,
                    "timing": "source_departure",
                }),
            ),
            (
                "source_departure",
                json!({
                    "controller": "actor",
                    "entry_counters": [],
                    "keywords": [],
                    "schema_version": 2,
                    "tapped": false,
                    "timing": "source_departure",
                }),
            ),
            (
                "source_departure",
                json!({
                    "controller": "owner",
                    "entry_counters": [],
                    "keywords": [],
                    "schema_version": 2,
                    "tapped": true,
                    "timing": "source_departure",
                }),
            ),
        ];

        for (expected_fragment, spec) in cases {
            let effect = exile_node("blink:bad", "$targets", spec.clone());
            let err =
                lower_with(6, "permanent.enter.self", "battlefield", effect, &targets).unwrap_err();
            assert!(
                err.message.contains(expected_fragment),
                "spec {spec} expected error containing `{expected_fragment}`, got: {}",
                err.message
            );
        }
    }

    #[test]
    fn rejects_invalid_envelopes_schema_and_bindings() {
        let valid_immediate = json!({
            "controller": "owner",
            "entry_counters": [],
            "keywords": [],
            "schema_version": 1,
            "tapped": false,
            "timing": "immediate",
        });
        let valid_departure = json!({
            "controller": "owner",
            "entry_counters": [],
            "keywords": [],
            "schema_version": 2,
            "tapped": false,
            "timing": "source_departure",
        });

        // Schema < 6
        assert!(
            lower_with(
                5,
                "resolve",
                "stack",
                exile_node("blink:1", "$targets", valid_immediate.clone()),
                &[TargetRequirement::Creature],
            )
            .is_err()
        );

        // Empty binding_id
        assert!(
            lower_with(
                6,
                "resolve",
                "stack",
                exile_node("", "$targets", valid_immediate.clone()),
                &[TargetRequirement::Creature],
            )
            .is_err()
        );

        // graveyard_exile_sacrifice_return (Living End)
        assert!(
            lower_with(
                6,
                "resolve",
                "stack",
                json!({
                    "op": "linked_exile_return",
                    "phase": "exile",
                    "graveyard_exile_sacrifice_return": 1,
                }),
                &[],
            )
            .is_err()
        );

        // Unsupported cards bindings ($controller, $event.permanent_object)
        for bad_cards in ["$controller", "$event.permanent_object"] {
            assert!(
                lower_with(
                    6,
                    "permanent.enter.self",
                    "battlefield",
                    exile_node("blink:1", bad_cards, valid_immediate.clone()),
                    &[],
                )
                .is_err()
            );
        }

        // $targets with empty targets
        assert!(
            lower_with(
                6,
                "resolve",
                "stack",
                exile_node("blink:1", "$targets", valid_immediate.clone()),
                &[],
            )
            .is_err()
        );

        // $target.0 with 2 targets
        assert!(
            lower_with(
                6,
                "resolve",
                "stack",
                exile_node("blink:1", "$target.0", valid_immediate.clone()),
                &[TargetRequirement::Creature, TargetRequirement::Creature],
            )
            .is_err()
        );

        // $source.zone_object on resolving spell
        assert!(
            lower_with(
                6,
                "resolve",
                "stack",
                exile_node("blink:1", "$source.zone_object", valid_immediate.clone()),
                &[],
            )
            .is_err()
        );

        // $source.zone_object with non-empty targets
        assert!(
            lower_with(
                6,
                "activate",
                "battlefield",
                exile_node("blink:1", "$source.zone_object", valid_immediate),
                &[TargetRequirement::Creature],
            )
            .is_err()
        );

        // source_departure on resolving spell
        assert!(
            lower_with(
                6,
                "resolve",
                "stack",
                exile_node("blink:1", "$targets", valid_departure.clone()),
                &[TargetRequirement::Creature],
            )
            .is_err()
        );

        // source_departure with $source.zone_object
        assert!(
            lower_with(
                6,
                "activate",
                "battlefield",
                exile_node("blink:1", "$source.zone_object", valid_departure),
                &[],
            )
            .is_err()
        );
    }

    #[test]
    fn linked_exile_setup_allows_entry_counters_on_immediate_and_next_end_step_only() {
        let plus_one_next_end = json!({
            "controller": "owner",
            "entry_counters": [["+1/+1", 1]],
            "keywords": [],
            "schema_version": 1,
            "tapped": false,
            "timing": "next_end_step",
        });
        assert!(
            lower_with(
                6,
                "resolve",
                "stack",
                exile_node("blink:daydream", "$targets", plus_one_next_end),
                &[TargetRequirement::Creature],
            )
            .is_ok()
        );

        let flying_immediate = json!({
            "controller": "owner",
            "entry_counters": [["flying", 1]],
            "keywords": [],
            "schema_version": 1,
            "tapped": false,
            "timing": "immediate",
        });
        assert!(
            lower_with(
                6,
                "permanent.enter",
                "battlefield",
                exile_node("blink:swan", "$targets", flying_immediate),
                &[TargetRequirement::Creature],
            )
            .is_ok()
        );

        let hand_with_counter = json!({
            "controller": "owner",
            "destination": "hand",
            "entry_counters": [["+1/+1", 1]],
            "keywords": [],
            "schema_version": 1,
            "tapped": false,
            "timing": "next_end_step",
        });
        assert!(
            lower_with(
                6,
                "resolve",
                "stack",
                exile_node("blink:bad-hand", "$targets", hand_with_counter),
                &[TargetRequirement::Creature],
            )
            .is_err()
        );

        let departure_with_counter = json!({
            "controller": "owner",
            "entry_counters": [["+1/+1", 1]],
            "keywords": [],
            "schema_version": 2,
            "tapped": false,
            "timing": "source_departure",
        });
        assert!(
            lower_with(
                6,
                "permanent.enter",
                "battlefield",
                exile_node("blink:bad-dep", "$targets", departure_with_counter),
                &[TargetRequirement::Creature],
            )
            .is_err()
        );

        let bad_amount = json!({
            "controller": "owner",
            "entry_counters": [["+1/+1", 4]],
            "keywords": [],
            "schema_version": 1,
            "tapped": false,
            "timing": "immediate",
        });
        assert!(
            lower_with(
                6,
                "resolve",
                "stack",
                exile_node("blink:bad-amt", "$targets", bad_amount),
                &[TargetRequirement::Creature],
            )
            .is_err()
        );
    }

    #[test]
    fn lowers_transformed_source_exile_setup_v4_and_v16() {
        for (controller, version) in [("actor", 4), ("owner", 16)] {
            let effect = exile_node(
                "blink:transformed-saga",
                "$source.zone_object",
                json!({
                    "controller": controller,
                    "entry_counters": [],
                    "keywords": [],
                    "schema_version": version,
                    "tapped": false,
                    "timing": "immediate",
                    "transformed": true,
                }),
            );
            let op = lower_with(6, "saga.chapter.3", "battlefield", effect, &[]).unwrap();
            assert_eq!(
                op,
                Operation::LinkedExileSetup {
                    lifetime: ExileLinkLifetime::LinkedSourceEffect,
                    subject: LinkedExileSubject::SourceObject,
                }
            );
        }
        let bad_cases = [
            (
                "$source.zone_object",
                json!({"controller": "actor", "entry_counters": [], "keywords": [], "schema_version": 16, "tapped": false, "timing": "immediate", "transformed": true}),
            ),
            (
                "$source.zone_object",
                json!({"controller": "owner", "entry_counters": [], "keywords": [], "schema_version": 4, "tapped": false, "timing": "immediate", "transformed": true}),
            ),
            (
                "$source.zone_object",
                json!({"controller": "actor", "entry_counters": [], "keywords": [], "schema_version": 4, "tapped": true, "timing": "immediate", "transformed": true}),
            ),
            (
                "$source.zone_object",
                json!({"controller": "actor", "entry_counters": [], "keywords": [], "schema_version": 4, "tapped": false, "timing": "next_end_step", "transformed": true}),
            ),
            (
                "$targets",
                json!({"controller": "actor", "entry_counters": [], "keywords": [], "schema_version": 4, "tapped": false, "timing": "immediate", "transformed": true}),
            ),
        ];
        for (cards, spec) in bad_cases {
            let targets = if cards == "$targets" {
                vec![TargetRequirement::Creature]
            } else {
                vec![]
            };
            let effect = exile_node("blink:bad-xform", cards, spec);
            assert!(lower_with(6, "saga.chapter.3", "battlefield", effect, &targets).is_err());
        }
    }
}
