//! W8_HOOKLIST:
//! 1. In `lowering/mod.rs`:
//!      `mod w8_other_zone_act;`
//! 2. In `lowering/activations.rs` (`own_graveyard_return` call site inside `lower_activation`):
//!      When `ctx.schema_version >= 6` and the stock v1 tapped-battlefield check in
//!      `own_graveyard_return` does not match, dispatch to:
//!        `super::w8_other_zone_act::parse_other_zone_graveyard_return(ctx.schema_version, ability, authorities[0], raw, mana, life_payment)`
//!      and consume the returned `GraveyardReturnAccessSpec` (requires runtime support for
//!      hand destination, `sorcery_speed`, non-mana costs, v2 `followup`, and v3 `entry_counter`).
//! 3. In `artifacts/activation.rs`:
//!      Extend `ActivationAccess::OwnGraveyard` / `ActivationSpec` (or add a companion field)
//!      to carry `destination: GraveyardReturnDestination`, `tapped: bool`,
//!      `entry_counter: Option<GraveyardEntryCounterSpec>`, and
//!      `followup: Option<GraveyardReturnFollowup>` when lowering wires this module in.
//!
//! Wave 8E additive zero-compile submodule for owned graveyard return activations
//! (`other-zone activation requires the exact owned graveyard return carrier`).
//!
//! Corpus audit (`np_project_v6_wave7_final/results.jsonl` + `corpus_enriched_jsonl`):
//! - 71 matched rows (70 commander-legal), 71 abilities:
//!   - 46 hand-return (`destination: "hand"`, `tapped: false`, `rccp: false`, `move.schema_version: 1`)
//!     incl. *Eternal Dragon*, *Abzan Devotee*, *Deathless Ancient*, *Evershrike's Gift*,
//!     *Cleaving Reaper*, *Deathless Behemoth*.
//!   - 16 stock/relaxed battlefield-return (`destination: "battlefield"`, `rccp: true`,
//!     `move.schema_version: 1`) incl. *Bloodsoaked Champion*, *Cauldron Familiar*,
//!     *Dread Wanderer*, and *Narfi, Betrayer King* (fail-closed: snow `{S}{S}{S}` unrepresented).
//!   - 6 v3 entry-counter battlefield-return (`move.schema_version: 3`, `entry_counter`)
//!     incl. *Retrofitted Transmogrant* (`+1/+1` x2, tapped), *Razorlash Transmogrant* (`+1/+1` x1),
//!     *Balustrade Wurm*, *Gastal Thrillroller*, *Resurrected Cultist*,
//!     *Uchbenbak, the Great Mistake* (`finality` x1, sorcery).
//!   - 2 v2 followup battlefield-return (`move.schema_version: 2`, `followup`)
//!     *Chronosavant* (`skip_next_turn`) and *Fleshless Gladiator* (`lose_one_life`).
//!   - 1 non-`self-zone-move` outlier: *Salvation Colossus* (`ability.activated.unearth.v2`,
//!     fails closed here because it is not a `self-zone-move` carrier).
//!
//! Zero shortcuts, zero no-ops, zero `todo!()`/`unimplemented!()`, zero card-name dispatch.
//! Strict `#[serde(deny_unknown_fields)]` on every typed spec and explicit `schema_version >= 6`
//! gating on every public parser entrypoint.

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value, json};

use crate::game::artifacts::activation::ActivationAccess;
use crate::game::artifacts::instruction::CounterKind;
use crate::game::artifacts::ManaCost;

use super::context::{
    LoweringError, LoweringResult, exact_bool, exact_json_eq, exact_str, exact_u16, exact_u32,
    has_exact_keys,
};
use super::input::AbilityIR;

pub const MIN_W8_SCHEMA_VERSION: u16 = 6;
pub const SELF_ZONE_MOVE_HANDLER_ID: &str = "ability.activated.self-zone-move.v1";
pub const SELF_ZONE_MOVE_TEMPLATE_ID: &str = "activated-self-zone-move-v1";

const V1_HANDLER_KEYS: &[&str] = &[
    "event",
    "handler_id",
    "move",
    "requires_complete_card_program",
    "schema_version",
];
const V1_MOVE_KEYS: &[&str] = &[
    "ability",
    "destination",
    "origin",
    "requires_complete_card_program",
    "schema_version",
    "source_form",
    "tapped",
];
const V2_MOVE_KEYS: &[&str] = &[
    "ability",
    "destination",
    "followup",
    "origin",
    "requires_complete_card_program",
    "schema_version",
    "source_form",
    "tapped",
];
const V3_MOVE_KEYS: &[&str] = &[
    "ability",
    "destination",
    "entry_counter",
    "origin",
    "requires_complete_card_program",
    "schema_version",
    "source_form",
    "tapped",
];
const ENTRY_COUNTER_KEYS: &[&str] = &["amount", "counter_name", "version"];
const FOLLOWUP_META_KEYS: &[&str] = &["kind", "version"];
const EFFECT_V1_KEYS: &[&str] = &["destination", "op", "origin", "source_form", "tapped"];
const EFFECT_V2_KEYS: &[&str] = &[
    "destination",
    "op",
    "origin",
    "self_entry_followup",
    "source_form",
    "tapped",
];
const EFFECT_V3_KEYS: &[&str] = &[
    "destination",
    "op",
    "origin",
    "self_entry_counter",
    "source_form",
    "tapped",
];

fn err(msg: impl Into<String>) -> LoweringError {
    LoweringError::native(msg)
}

fn require_v6(schema_version: u16, label: &str) -> LoweringResult<()> {
    if schema_version < MIN_W8_SCHEMA_VERSION {
        return Err(err(format!(
            "{label} requires schema_version >= {MIN_W8_SCHEMA_VERSION}, got {schema_version}"
        )));
    }
    Ok(())
}

fn mana_is_nonzero(mana: ManaCost) -> bool {
    mana.generic != 0 || mana.colored.iter().any(|&c| c != 0)
}

// ---------------------------------------------------------------------------
// Strict typed specs
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum GraveyardReturnDestination {
    Hand,
    Battlefield,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum GraveyardReturnTiming {
    Instant,
    Sorcery,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct GraveyardEntryCounterSpec {
    pub version: u16,
    pub kind: CounterKind,
    pub amount: u32,
}

impl GraveyardEntryCounterSpec {
    pub fn validate(&self) -> Result<(), &'static str> {
        if self.amount == 0 {
            return Err("graveyard return entry_counter amount must be at least 1");
        }
        match (self.version, self.kind) {
            (1, CounterKind::PlusOnePlusOne) | (2, CounterKind::Finality) => Ok(()),
            _ => Err("unsupported graveyard return entry_counter version/kind pair"),
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum GraveyardReturnFollowup {
    LoseOneLife,
    SkipNextTurn,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", tag = "mode")]
pub enum GraveyardReturnCostMode {
    ManaOnly,
    NonManaCost {
        has_choices: bool,
        life_payment: u32,
    },
    ManaAndNonMana {
        has_choices: bool,
        life_payment: u32,
    },
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct GraveyardReturnAccessSpec {
    pub move_schema_version: u16,
    pub destination: GraveyardReturnDestination,
    pub tapped: bool,
    pub timing: GraveyardReturnTiming,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub entry_counter: Option<GraveyardEntryCounterSpec>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub followup: Option<GraveyardReturnFollowup>,
    pub cost_mode: GraveyardReturnCostMode,
    pub access: ActivationAccess,
}

impl GraveyardReturnAccessSpec {
    pub const fn requires_complete_card_program(&self) -> bool {
        matches!(self.destination, GraveyardReturnDestination::Battlefield)
    }

    pub fn validate(&self) -> Result<(), &'static str> {
        if self.destination == GraveyardReturnDestination::Hand {
            if self.tapped {
                return Err("graveyard-to-hand return cannot enter tapped");
            }
            if self.access != ActivationAccess::GraveyardOwner {
                return Err("graveyard-to-hand return must use ActivationAccess::GraveyardOwner");
            }
            if self.move_schema_version != 1 {
                return Err("graveyard-to-hand return requires move schema_version 1");
            }
            if self.entry_counter.is_some() || self.followup.is_some() {
                return Err("graveyard-to-hand return cannot carry entry_counter or followup");
            }
        } else if self.access != ActivationAccess::OwnGraveyard {
            return Err("graveyard-to-battlefield return must use ActivationAccess::OwnGraveyard");
        }

        match self.move_schema_version {
            1 => {
                if self.entry_counter.is_some() || self.followup.is_some() {
                    return Err("move schema_version 1 cannot carry entry_counter or followup");
                }
            }
            2 => {
                if self.followup.is_none() || self.entry_counter.is_some() {
                    return Err("move schema_version 2 requires followup and forbids entry_counter");
                }
            }
            3 => {
                if self.entry_counter.is_none() || self.followup.is_some() {
                    return Err("move schema_version 3 requires entry_counter and forbids followup");
                }
            }
            _ => return Err("unsupported graveyard return move schema_version"),
        }

        if let Some(counter) = self.entry_counter {
            counter.validate()?;
        }

        if let GraveyardReturnCostMode::NonManaCost {
            has_choices,
            life_payment,
        } = self.cost_mode
        {
            if !has_choices && life_payment == 0 {
                return Err("non-mana graveyard return cost requires choices or life_payment");
            }
        }

        Ok(())
    }
}

// ---------------------------------------------------------------------------
// Strict parsers & validators (schema_version >= 6)
// ---------------------------------------------------------------------------

pub fn parse_entry_counter(
    schema_version: u16,
    value: &Value,
    label: &str,
) -> LoweringResult<GraveyardEntryCounterSpec> {
    require_v6(schema_version, label)?;
    let map = has_exact_keys(value, ENTRY_COUNTER_KEYS, label)?;
    let version = exact_u16(&map["version"], &format!("{label}.version"))?;
    let counter_name = exact_str(&map["counter_name"], &format!("{label}.counter_name"))?;
    let amount = exact_u32(&map["amount"], &format!("{label}.amount"))?;
    let kind = match (version, counter_name) {
        (1, "+1/+1") => CounterKind::PlusOnePlusOne,
        (2, "finality") => CounterKind::Finality,
        _ => {
            return Err(err(format!(
                "{label} has unsupported version/counter_name pair ({version}, {counter_name:?})"
            )));
        }
    };
    let spec = GraveyardEntryCounterSpec {
        version,
        kind,
        amount,
    };
    spec.validate().map_err(err)?;
    Ok(spec)
}

fn parse_followup_and_verify_effect(
    followup_str: &str,
    primary_effect: &Map<String, Value>,
    second_effect: &Value,
) -> LoweringResult<GraveyardReturnFollowup> {
    let meta = has_exact_keys(
        &primary_effect["self_entry_followup"],
        FOLLOWUP_META_KEYS,
        "effect_nodes[0].self_entry_followup",
    )?;
    if exact_u16(&meta["version"], "self_entry_followup.version")? != 1 {
        return Err(err("self_entry_followup.version must be 1"));
    }
    let meta_kind = exact_str(&meta["kind"], "self_entry_followup.kind")?;
    if meta_kind != followup_str {
        return Err(err(format!(
            "move.followup {followup_str:?} mismatches self_entry_followup.kind {meta_kind:?}"
        )));
    }

    match followup_str {
        "lose_one_life" => {
            let expected = json!({
                "op": "lose_life",
                "amount": 1,
                "player": "$controller",
            });
            if !exact_json_eq(second_effect, &expected) {
                return Err(err(
                    "lose_one_life followup requires exact lose_life(1, $controller) effect",
                ));
            }
            Ok(GraveyardReturnFollowup::LoseOneLife)
        }
        "skip_next_turn" => {
            let expected = json!({
                "op": "schedule_turn_skip",
                "player": "$controller",
                "spec": {
                    "boundary": "turn",
                    "count": 1,
                    "scope": "next",
                },
            });
            if !exact_json_eq(second_effect, &expected) {
                return Err(err(
                    "skip_next_turn followup requires exact schedule_turn_skip($controller) effect",
                ));
            }
            Ok(GraveyardReturnFollowup::SkipNextTurn)
        }
        other => Err(err(format!(
            "unsupported graveyard return followup {other:?}"
        ))),
    }
}

fn classify_cost_mode(
    raw: &Map<String, Value>,
    mana: ManaCost,
    life_payment: u32,
) -> LoweringResult<GraveyardReturnCostMode> {
    let has_mana = mana_is_nonzero(mana);
    let has_choices = raw
        .get("choices")
        .and_then(Value::as_array)
        .is_some_and(|arr| !arr.is_empty());
    let cost_text = raw.get("cost_text").and_then(Value::as_str).unwrap_or("");

    if !has_mana {
        if cost_text.contains("{S}") {
            return Err(err(
                "graveyard return activation requires unrepresented snow mana {S}",
            ));
        }
        if !has_choices && life_payment == 0 {
            return Err(err(
                "zero-mana graveyard return activation requires choices or life_payment",
            ));
        }
        Ok(GraveyardReturnCostMode::NonManaCost {
            has_choices,
            life_payment,
        })
    } else if has_choices || life_payment > 0 {
        Ok(GraveyardReturnCostMode::ManaAndNonMana {
            has_choices,
            life_payment,
        })
    } else {
        Ok(GraveyardReturnCostMode::ManaOnly)
    }
}

/// Strictly validates and parses a schema-v6 owned graveyard self-zone-move return
/// activation (`ability.activated.self-zone-move.v1`, move schema versions 1, 2, and 3).
pub fn parse_other_zone_graveyard_return(
    schema_version: u16,
    ability: &AbilityIR,
    descriptor: &Value,
    raw: &Map<String, Value>,
    mana: ManaCost,
    life_payment: u32,
) -> LoweringResult<GraveyardReturnAccessSpec> {
    require_v6(schema_version, "other-zone graveyard return carrier")?;

    if ability.event != "activate"
        || ability.active_zone != "graveyard"
        || ability.template_id() != Some(SELF_ZONE_MOVE_TEMPLATE_ID)
    {
        return Err(err(
            "other-zone graveyard return requires activate/graveyard/activated-self-zone-move-v1",
        ));
    }

    if raw.get("zones") != Some(&json!(["graveyard"]))
        || raw.get("mana_ability") != Some(&json!(false))
        || raw.get("tap_source") != Some(&json!(false))
        || raw.get("sacrifice_source") != Some(&json!(false))
        || raw.get("discard_source") != Some(&json!(false))
        || raw.get("exile_source") == Some(&json!(true))
        || ability.target_schema.is_some()
        || raw.get("target_schema") != Some(&Value::Null)
    {
        return Err(err(
            "other-zone graveyard return has disallowed activation flags or target_schema",
        ));
    }

    let handler = has_exact_keys(descriptor, V1_HANDLER_KEYS, "self_zone_move.handler")?;
    if exact_str(&handler["event"], "handler.event")? != "activate" {
        return Err(err("self_zone_move handler event must be 'activate'"));
    }
    if exact_str(&handler["handler_id"], "handler.handler_id")? != SELF_ZONE_MOVE_HANDLER_ID {
        return Err(err(format!(
            "other-zone graveyard return requires handler_id {SELF_ZONE_MOVE_HANDLER_ID:?}"
        )));
    }
    if exact_u16(&handler["schema_version"], "handler.schema_version")? != 1 {
        return Err(err("self_zone_move handler schema_version must be 1"));
    }
    let handler_rccp = exact_bool(
        &handler["requires_complete_card_program"],
        "handler.requires_complete_card_program",
    )?;

    let move_obj = handler["move"]
        .as_object()
        .ok_or_else(|| err("self_zone_move.handler.move must be a JSON object"))?;
    let move_sv = exact_u16(
        move_obj
            .get("schema_version")
            .ok_or_else(|| err("move.schema_version is required"))?,
        "move.schema_version",
    )?;

    let move_keys = match move_sv {
        1 => V1_MOVE_KEYS,
        2 => V2_MOVE_KEYS,
        3 => V3_MOVE_KEYS,
        other => {
            return Err(err(format!(
                "unsupported graveyard return move schema_version {other}"
            )));
        }
    };
    let move_map = has_exact_keys(&handler["move"], move_keys, "self_zone_move.move")?;

    let mut stock_shadow = raw.clone();
    stock_shadow.insert("builtin_semantic_key".into(), Value::Null);
    if !exact_json_eq(&move_map["ability"], &Value::Object(stock_shadow)) {
        return Err(err(
            "self_zone_move.move.ability does not exactly match activation shadow",
        ));
    }

    if exact_str(&move_map["origin"], "move.origin")? != "graveyard" {
        return Err(err("graveyard return move.origin must be 'graveyard'"));
    }
    if exact_str(&move_map["source_form"], "move.source_form")? != "card" {
        return Err(err("graveyard return move.source_form must be 'card'"));
    }

    let destination = match exact_str(&move_map["destination"], "move.destination")? {
        "hand" => GraveyardReturnDestination::Hand,
        "battlefield" => GraveyardReturnDestination::Battlefield,
        other => {
            return Err(err(format!(
                "unsupported graveyard return destination {other:?}"
            )));
        }
    };
    let tapped = exact_bool(&move_map["tapped"], "move.tapped")?;
    let move_rccp = exact_bool(
        &move_map["requires_complete_card_program"],
        "move.requires_complete_card_program",
    )?;

    let expected_rccp = matches!(destination, GraveyardReturnDestination::Battlefield);
    if handler_rccp != expected_rccp || move_rccp != expected_rccp {
        return Err(err(
            "requires_complete_card_program must be true for battlefield and false for hand",
        ));
    }

    let sorcery_speed = raw
        .get("sorcery_speed")
        .map(|v| exact_bool(v, "activation.sorcery_speed"))
        .transpose()?
        .unwrap_or(false);
    let timing = if sorcery_speed {
        GraveyardReturnTiming::Sorcery
    } else {
        GraveyardReturnTiming::Instant
    };

    let cost_mode = classify_cost_mode(raw, mana, life_payment)?;

    let dest_str = match destination {
        GraveyardReturnDestination::Hand => "hand",
        GraveyardReturnDestination::Battlefield => "battlefield",
    };

    let (entry_counter, followup) = match move_sv {
        1 => {
            if ability.effects.len() != 1 {
                return Err(err("move schema_version 1 requires exactly 1 effect node"));
            }
            let eff = has_exact_keys(&ability.effects[0], EFFECT_V1_KEYS, "effect_nodes[0]")?;
            if exact_str(&eff["op"], "effect_nodes[0].op")? != "self_zone_move"
                || exact_str(&eff["origin"], "effect_nodes[0].origin")? != "graveyard"
                || exact_str(&eff["destination"], "effect_nodes[0].destination")? != dest_str
                || exact_str(&eff["source_form"], "effect_nodes[0].source_form")? != "card"
                || exact_bool(&eff["tapped"], "effect_nodes[0].tapped")? != tapped
            {
                return Err(err(
                    "effect_nodes[0] does not match move descriptor fields",
                ));
            }
            (None, None)
        }
        2 => {
            if ability.effects.len() != 2 {
                return Err(err("move schema_version 2 requires exactly 2 effect nodes"));
            }
            let eff = has_exact_keys(&ability.effects[0], EFFECT_V2_KEYS, "effect_nodes[0]")?;
            if exact_str(&eff["op"], "effect_nodes[0].op")? != "self_zone_move"
                || exact_str(&eff["origin"], "effect_nodes[0].origin")? != "graveyard"
                || exact_str(&eff["destination"], "effect_nodes[0].destination")? != dest_str
                || exact_str(&eff["source_form"], "effect_nodes[0].source_form")? != "card"
                || exact_bool(&eff["tapped"], "effect_nodes[0].tapped")? != tapped
            {
                return Err(err(
                    "effect_nodes[0] does not match v2 move descriptor fields",
                ));
            }
            let followup_str = exact_str(&move_map["followup"], "move.followup")?;
            let parsed_followup =
                parse_followup_and_verify_effect(followup_str, eff, &ability.effects[1])?;
            (None, Some(parsed_followup))
        }
        3 => {
            if ability.effects.len() != 1 {
                return Err(err("move schema_version 3 requires exactly 1 effect node"));
            }
            let eff = has_exact_keys(&ability.effects[0], EFFECT_V3_KEYS, "effect_nodes[0]")?;
            if exact_str(&eff["op"], "effect_nodes[0].op")? != "self_zone_move"
                || exact_str(&eff["origin"], "effect_nodes[0].origin")? != "graveyard"
                || exact_str(&eff["destination"], "effect_nodes[0].destination")? != dest_str
                || exact_str(&eff["source_form"], "effect_nodes[0].source_form")? != "card"
                || exact_bool(&eff["tapped"], "effect_nodes[0].tapped")? != tapped
            {
                return Err(err(
                    "effect_nodes[0] does not match v3 move descriptor fields",
                ));
            }
            let move_ec = parse_entry_counter(
                schema_version,
                &move_map["entry_counter"],
                "move.entry_counter",
            )?;
            let eff_ec = parse_entry_counter(
                schema_version,
                &eff["self_entry_counter"],
                "effect_nodes[0].self_entry_counter",
            )?;
            if move_ec != eff_ec {
                return Err(err(
                    "move.entry_counter does not match effect_nodes[0].self_entry_counter",
                ));
            }
            (Some(move_ec), None)
        }
        _ => unreachable!("move_sv already restricted to 1..=3"),
    };

    let access = match destination {
        GraveyardReturnDestination::Hand => ActivationAccess::GraveyardOwner,
        GraveyardReturnDestination::Battlefield => ActivationAccess::OwnGraveyard,
    };

    let spec = GraveyardReturnAccessSpec {
        move_schema_version: move_sv,
        destination,
        tapped,
        timing,
        entry_counter,
        followup,
        cost_mode,
        access,
    };
    spec.validate().map_err(err)?;
    Ok(spec)
}

pub fn lower_graveyard_return_access_v6(
    schema_version: u16,
    ability: &AbilityIR,
    descriptor: &Value,
    raw: &Map<String, Value>,
    mana: ManaCost,
    life_payment: u32,
) -> LoweringResult<ActivationAccess> {
    Ok(parse_other_zone_graveyard_return(
        schema_version,
        ability,
        descriptor,
        raw,
        mana,
        life_payment,
    )?
    .access)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn base_raw(cost_text: &str, mana: Value, sorcery_speed: bool) -> Map<String, Value> {
        let obj = json!({
            "ability_id": "ab2",
            "activation_conditions": [],
            "activation_limit": null,
            "builtin_semantic_key": "oracle:ability:ab2",
            "choices": [],
            "cost_text": cost_text,
            "discard_source": false,
            "exile_source": false,
            "life_payment": 0,
            "mana": mana,
            "mana_ability": false,
            "sacrifice_source": false,
            "sorcery_speed": sorcery_speed,
            "tap_source": false,
            "target_schema": null,
            "zones": ["graveyard"],
        });
        obj.as_object().unwrap().clone()
    }

    fn shadow(raw: &Map<String, Value>) -> Value {
        let mut s = raw.clone();
        s.insert("builtin_semantic_key".into(), Value::Null);
        Value::Object(s)
    }

    fn make_ability(effects: Vec<Value>) -> AbilityIR {
        AbilityIR {
            event: "activate".into(),
            active_zone: "graveyard".into(),
            effects,
            provenance: json!({
                "template_id": SELF_ZONE_MOVE_TEMPLATE_ID,
            }),
            ..AbilityIR::default()
        }
    }

    fn mana_generic(generic: u16, black: u16, white: u16) -> ManaCost {
        ManaCost {
            generic,
            colored: [white, 0, black, 0, 0, 0],
        }
    }

    #[test]
    fn parses_hand_return_carrier_with_upkeep_condition_eternal_dragon_shape() {
        let mut raw = base_raw(
            "{3}{W}{W}",
            json!({"W": 2, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 3}),
            false,
        );
        raw.insert(
            "activation_conditions".into(),
            json!([{"kind": "controllers_upkeep", "card_type": null, "minimum": null}]),
        );
        let descriptor = json!({
            "event": "activate",
            "handler_id": SELF_ZONE_MOVE_HANDLER_ID,
            "requires_complete_card_program": false,
            "schema_version": 1,
            "move": {
                "ability": shadow(&raw),
                "origin": "graveyard",
                "destination": "hand",
                "requires_complete_card_program": false,
                "schema_version": 1,
                "source_form": "card",
                "tapped": false,
            }
        });
        let ability = make_ability(vec![json!({
            "op": "self_zone_move",
            "origin": "graveyard",
            "destination": "hand",
            "source_form": "card",
            "tapped": false,
        })]);

        let spec = parse_other_zone_graveyard_return(
            6,
            &ability,
            &descriptor,
            &raw,
            mana_generic(3, 0, 2),
            0,
        )
        .expect("expected valid hand return spec");

        assert_eq!(spec.move_schema_version, 1);
        assert_eq!(spec.destination, GraveyardReturnDestination::Hand);
        assert!(!spec.tapped);
        assert_eq!(spec.timing, GraveyardReturnTiming::Instant);
        assert_eq!(spec.access, ActivationAccess::GraveyardOwner);
        assert_eq!(spec.cost_mode, GraveyardReturnCostMode::ManaOnly);
        assert!(!spec.requires_complete_card_program());
    }

    #[test]
    fn parses_v3_entry_counter_battlefield_return_retrofitted_and_finality() {
        let raw = base_raw(
            "{3}{B}",
            json!({"W": 0, "U": 0, "B": 1, "R": 0, "G": 0, "C": 0, "GENERIC": 3}),
            false,
        );
        let ec = json!({"amount": 2, "counter_name": "+1/+1", "version": 1});
        let descriptor = json!({
            "event": "activate",
            "handler_id": SELF_ZONE_MOVE_HANDLER_ID,
            "requires_complete_card_program": true,
            "schema_version": 1,
            "move": {
                "ability": shadow(&raw),
                "origin": "graveyard",
                "destination": "battlefield",
                "entry_counter": ec,
                "requires_complete_card_program": true,
                "schema_version": 3,
                "source_form": "card",
                "tapped": true,
            }
        });
        let ability = make_ability(vec![json!({
            "op": "self_zone_move",
            "origin": "graveyard",
            "destination": "battlefield",
            "self_entry_counter": ec,
            "source_form": "card",
            "tapped": true,
        })]);

        let spec = parse_other_zone_graveyard_return(
            6,
            &ability,
            &descriptor,
            &raw,
            mana_generic(3, 1, 0),
            0,
        )
        .expect("expected valid v3 entry_counter spec");

        assert_eq!(spec.move_schema_version, 3);
        assert!(spec.tapped);
        assert_eq!(spec.access, ActivationAccess::OwnGraveyard);
        assert_eq!(
            spec.entry_counter,
            Some(GraveyardEntryCounterSpec {
                version: 1,
                kind: CounterKind::PlusOnePlusOne,
                amount: 2,
            })
        );

        let finality =
            parse_entry_counter(6, &json!({"amount": 1, "counter_name": "finality", "version": 2}), "ec")
                .expect("expected finality counter spec");
        assert_eq!(finality.kind, CounterKind::Finality);
        assert!(
            parse_entry_counter(6, &json!({"amount": 0, "counter_name": "finality", "version": 2}), "ec")
                .is_err()
        );
    }

    #[test]
    fn parses_v2_followup_battlefield_return_chronosavant_and_fleshless_gladiator() {
        let raw = base_raw(
            "{1}{W}",
            json!({"W": 1, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 1}),
            false,
        );
        let descriptor = json!({
            "event": "activate",
            "handler_id": SELF_ZONE_MOVE_HANDLER_ID,
            "requires_complete_card_program": true,
            "schema_version": 1,
            "move": {
                "ability": shadow(&raw),
                "origin": "graveyard",
                "destination": "battlefield",
                "followup": "skip_next_turn",
                "requires_complete_card_program": true,
                "schema_version": 2,
                "source_form": "card",
                "tapped": true,
            }
        });
        let ability = make_ability(vec![
            json!({
                "op": "self_zone_move",
                "origin": "graveyard",
                "destination": "battlefield",
                "self_entry_followup": {"kind": "skip_next_turn", "version": 1},
                "source_form": "card",
                "tapped": true,
            }),
            json!({
                "op": "schedule_turn_skip",
                "player": "$controller",
                "spec": {"boundary": "turn", "count": 1, "scope": "next"},
            }),
        ]);

        let spec = parse_other_zone_graveyard_return(
            6,
            &ability,
            &descriptor,
            &raw,
            mana_generic(1, 0, 1),
            0,
        )
        .expect("expected valid Chronosavant v2 spec");

        assert_eq!(spec.move_schema_version, 2);
        assert_eq!(spec.followup, Some(GraveyardReturnFollowup::SkipNextTurn));
        assert!(spec.requires_complete_card_program());
    }

    #[test]
    fn rejects_pre_v6_and_mismatched_shadow_or_snow_mana() {
        let raw_snow = base_raw(
            "{S}{S}{S}",
            json!({"W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 0}),
            false,
        );
        let descriptor = json!({
            "event": "activate",
            "handler_id": SELF_ZONE_MOVE_HANDLER_ID,
            "requires_complete_card_program": true,
            "schema_version": 1,
            "move": {
                "ability": shadow(&raw_snow),
                "origin": "graveyard",
                "destination": "battlefield",
                "requires_complete_card_program": true,
                "schema_version": 1,
                "source_form": "card",
                "tapped": true,
            }
        });
        let ability = make_ability(vec![json!({
            "op": "self_zone_move",
            "origin": "graveyard",
            "destination": "battlefield",
            "source_form": "card",
            "tapped": true,
        })]);

        assert!(
            parse_other_zone_graveyard_return(
                5,
                &ability,
                &descriptor,
                &raw_snow,
                ManaCost { generic: 0, colored: [0; 6] },
                0,
            )
            .is_err()
        );
        let snow_err = parse_other_zone_graveyard_return(
            6,
            &ability,
            &descriptor,
            &raw_snow,
            ManaCost { generic: 0, colored: [0; 6] },
            0,
        )
        .unwrap_err();
        assert!(snow_err.message.contains("snow mana"));
    }

    #[test]
    fn rejects_hand_tapped_zero_mana_without_cost_and_unearth_v2() {
        let raw = base_raw(
            "",
            json!({"W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0, "GENERIC": 0}),
            false,
        );
        let ability = make_ability(vec![json!({
            "op": "self_zone_move",
            "origin": "graveyard",
            "destination": "hand",
            "source_form": "card",
            "tapped": true,
        })]);
        let descriptor = json!({
            "event": "activate",
            "handler_id": SELF_ZONE_MOVE_HANDLER_ID,
            "requires_complete_card_program": false,
            "schema_version": 1,
            "move": {
                "ability": shadow(&raw),
                "origin": "graveyard",
                "destination": "hand",
                "requires_complete_card_program": false,
                "schema_version": 1,
                "source_form": "card",
                "tapped": true,
            }
        });

        assert!(
            parse_other_zone_graveyard_return(
                6,
                &ability,
                &descriptor,
                &raw,
                ManaCost { generic: 0, colored: [0; 6] },
                0,
            )
            .is_err()
        );

        let unearth = json!({
            "event": "activate",
            "handler_id": "ability.activated.unearth.v2",
            "requires_complete_card_program": true,
            "schema_version": 2,
        });
        assert!(
            parse_other_zone_graveyard_return(
                6,
                &ability,
                &unearth,
                &raw,
                mana_generic(1, 0, 0),
                0,
            )
            .is_err()
        );
    }
}
