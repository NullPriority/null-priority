//! Strict V6 lowering for `choose_cards_apnap` with `any_number_sacrifice_result`
//! (CR 701.17 committed sacrifice and count-bound follow-up).

#[allow(unused_imports)]
use np_card_program::OperationValidateExt;
use serde_json::{Map, Value};

use np_card_program::artifacts::action_targets::TargetRequirement;
use np_card_program::artifacts::instruction::{Operation, RecipientRef};
use np_card_program::artifacts::{
    CommittedSacrificeSpec, ManaColor, SacrificeDomain, SacrificeFollowup, TokenDefinition,
};
use np_game_types::object::Zone;

use np_lowering_input::context::{LoweringContext, LoweringResult, err, str_field};
use np_lower_queries::predicates::lower_object_predicate_ext;

const OUTER_ALLOWED_KEYS: &[&str] = &[
    "op",
    "actor",
    "players",
    "zone",
    "predicate",
    "count",
    "then",
    "prompt",
    "exclude_ref",
    "any_number_sacrifice_result",
];

const MARKER_ALLOWED_KEYS: &[&str] = &["schema_version", "domain", "followup"];

fn as_positive_u16(value: &Value) -> Option<u16> {
    let raw = value.as_u64()?;
    let n = u16::try_from(raw).ok()?;
    (n > 0).then_some(n)
}

fn is_any_number_count(value: &Value) -> bool {
    let Some(obj) = value.as_object() else {
        return false;
    };
    obj.len() == 2
        && obj.get("kind").and_then(Value::as_str) == Some("any_number_sacrifice")
        && obj.get("schema_version").and_then(Value::as_u64) == Some(1)
}

fn parse_players(value: &Value) -> LoweringResult<RecipientRef> {
    match value {
        Value::String(s) if s == "all" => Ok(RecipientRef::AllPlayers),
        Value::Array(arr) if arr.len() == 1 && arr[0].as_str() == Some("$controller") => {
            Ok(RecipientRef::Controller)
        }
        _ => Err(err(
            "choose_cards_apnap `any_number_sacrifice_result` requires players `[\"$controller\"]` or `\"all\"`",
        )),
    }
}

fn parse_domain(
    name: &str,
    players: RecipientRef,
    any_number: bool,
    exclude_ref: Option<&str>,
) -> LoweringResult<SacrificeDomain> {
    match name {
        "permanents" if players == RecipientRef::Controller && exclude_ref.is_none() => {
            Ok(SacrificeDomain::Permanents)
        }
        "other_permanents"
            if players == RecipientRef::Controller
                && matches!(exclude_ref, Some("$source" | "$source.zone_object")) =>
        {
            Ok(SacrificeDomain::OtherPermanents)
        }
        "artifact_creature_land"
            if players == RecipientRef::Controller && exclude_ref.is_none() =>
        {
            Ok(SacrificeDomain::ArtifactCreatureLand)
        }
        "artifact_enchantment_token"
            if players == RecipientRef::Controller && exclude_ref.is_none() =>
        {
            Ok(SacrificeDomain::ArtifactEnchantmentToken)
        }
        "lands" if players == RecipientRef::Controller && exclude_ref.is_none() => {
            Ok(SacrificeDomain::Lands)
        }
        "mountains" if players == RecipientRef::Controller && exclude_ref.is_none() => {
            Ok(SacrificeDomain::Mountains)
        }
        "creatures" if players == RecipientRef::Controller && exclude_ref.is_none() => {
            Ok(SacrificeDomain::Creatures)
        }
        "each_player_creature"
            if players == RecipientRef::AllPlayers && !any_number && exclude_ref.is_none() =>
        {
            Ok(SacrificeDomain::Creatures)
        }
        "each_player_creature_or_planeswalker"
            if players == RecipientRef::AllPlayers && !any_number && exclude_ref.is_none() =>
        {
            Ok(SacrificeDomain::CreatureOrPlaneswalker)
        }
        other => Err(err(format!(
            "choose_cards_apnap `any_number_sacrifice_result` has unsupported domain/player/exclude combination `{other}`"
        ))),
    }
}

fn is_permanent_return_types(val: &Value) -> bool {
    let Some(arr) = val.as_array() else {
        return false;
    };
    const EXPECTED: &[&str] = &[
        "artifact",
        "battle",
        "creature",
        "enchantment",
        "land",
        "planeswalker",
    ];
    arr.len() == EXPECTED.len()
        && arr
            .iter()
            .zip(EXPECTED.iter())
            .all(|(v, expected)| v.as_str() == Some(*expected))
}

fn parse_followup(
    marker_sv: u64,
    domain: SacrificeDomain,
    players: RecipientRef,
    any_number: bool,
    followup: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<SacrificeFollowup> {
    if str_field(followup, "player") != Some("$controller") {
        return Err(err(
            "choose_cards_apnap `any_number_sacrifice_result.followup` requires `$controller` player",
        ));
    }
    let op = str_field(followup, "op")
        .ok_or_else(|| err("choose_cards_apnap `any_number_sacrifice_result.followup` missing `op`"))?;
    match (marker_sv, op) {
        (1, "draw") => {
            if !targets.is_empty()
                || followup.len() != 4
                || followup.get("private").and_then(Value::as_bool) != Some(true)
            {
                return Err(err(
                    "any_number_sacrifice_result draw follow-up must be exact untargeted private draw",
                ));
            }
            let count = followup
                .get("count")
                .and_then(as_positive_u16)
                .ok_or_else(|| err("any_number_sacrifice_result draw count must be positive u16"))?;
            Ok(SacrificeFollowup::Draw {
                per_sacrifice: count,
            })
        }
        (1, "life") => {
            if !targets.is_empty() || followup.len() != 3 {
                return Err(err(
                    "any_number_sacrifice_result life follow-up must be exact untargeted life gain",
                ));
            }
            let delta = followup
                .get("delta")
                .and_then(as_positive_u16)
                .ok_or_else(|| err("any_number_sacrifice_result life delta must be positive u16"))?;
            Ok(SacrificeFollowup::GainLife {
                per_sacrifice: delta,
            })
        }
        (2, "mana") => {
            if !targets.is_empty()
                || followup.len() != 4
                || str_field(followup, "color") != Some("C")
            {
                return Err(err(
                    "any_number_sacrifice_result mana follow-up must produce colorless mana without targets",
                ));
            }
            let amount = followup
                .get("amount")
                .and_then(as_positive_u16)
                .ok_or_else(|| err("any_number_sacrifice_result mana amount must be positive u16"))?;
            Ok(SacrificeFollowup::AddMana {
                color: ManaColor::Colorless,
                per_sacrifice: amount,
            })
        }
        (3, "damage") => {
            if targets.len() != 1
                || followup.len() != 4
                || !matches!(
                    str_field(followup, "recipient"),
                    Some("damageable" | "player_or_planeswalker")
                )
            {
                return Err(err(
                    "any_number_sacrifice_result damage follow-up requires exactly one compatible target",
                ));
            }
            let amount = followup
                .get("amount")
                .and_then(as_positive_u16)
                .ok_or_else(|| err("any_number_sacrifice_result damage amount must be positive u16"))?;
            Ok(SacrificeFollowup::DealDamage {
                target: 0,
                per_sacrifice: amount,
            })
        }
        (4, "put_cards_from_hand") => {
            if !targets.is_empty() || followup.len() != 3 {
                return Err(err(
                    "any_number_sacrifice_result put_cards_from_hand follow-up must be untargeted",
                ));
            }
            let sel = followup
                .get("selection")
                .and_then(Value::as_object)
                .ok_or_else(|| err("any_number_sacrifice_result put_cards_from_hand missing selection"))?;
            if sel.get("schema_version").and_then(Value::as_u64) != Some(2)
                || sel.get("maximum").and_then(Value::as_u64) != Some(2)
                || sel.get("tapped").and_then(Value::as_bool) != Some(false)
            {
                return Err(err(
                    "any_number_sacrifice_result put_cards_from_hand selection outside supported contract",
                ));
            }
            let query = sel
                .get("query")
                .ok_or_else(|| err("any_number_sacrifice_result put_cards_from_hand missing query"))?;
            let pred = lower_object_predicate_ext(
                query,
                Some(&[Zone::Hand]),
                None,
                None,
                6,
                true,
                true,
                true,
            )?;
            if pred.types_any
                != vec![
                    np_card_program::artifacts::CardType::Creature,
                    np_card_program::artifacts::CardType::Land,
                ]
            {
                return Err(err(
                    "any_number_sacrifice_result put_cards_from_hand requires creature/land query",
                ));
            }
            Ok(SacrificeFollowup::DrawThenPutHandCards { maximum: 2 })
        }
        (5, "search") if followup.contains_key("creature_search_from_committed_sacrifices") => {
            if !targets.is_empty()
                || followup.len() != 3
                || followup
                    .get("creature_search_from_committed_sacrifices")
                    .and_then(Value::as_u64)
                    != Some(1)
            {
                return Err(err(
                    "any_number_sacrifice_result creature search outside supported contract",
                ));
            }
            Ok(SacrificeFollowup::SearchCreatureByManaValue)
        }
        (5, "search") => {
            if !targets.is_empty()
                || str_field(followup, "zone") != Some("library")
                || str_field(followup, "destination") != Some("battlefield")
                || followup.get("enters_tapped_override").and_then(Value::as_bool) != Some(true)
                || followup.get("reveal").and_then(Value::as_bool) != Some(false)
                || followup.get("shuffle_after").and_then(Value::as_bool) != Some(true)
                || followup.get("schema_version").and_then(Value::as_u64) != Some(33)
            {
                return Err(err(
                    "any_number_sacrifice_result land search outside supported contract",
                ));
            }
            let count = followup.get("count").and_then(Value::as_object).ok_or_else(|| {
                err("any_number_sacrifice_result land search missing count object")
            })?;
            if count.get("minimum").and_then(Value::as_u64) != Some(0)
                || !matches!(count.get("maximum"), Some(Value::Null))
            {
                return Err(err(
                    "any_number_sacrifice_result land search requires 0..=sacrificed count",
                ));
            }
            let selector = followup
                .get("selector")
                .and_then(Value::as_object)
                .ok_or_else(|| err("any_number_sacrifice_result land search missing selector"))?;
            let types = selector
                .get("types")
                .and_then(Value::as_array)
                .ok_or_else(|| err("any_number_sacrifice_result land search selector missing types"))?;
            if types.len() != 1 || types[0].as_str() != Some("land") {
                return Err(err(
                    "any_number_sacrifice_result land search selector requires `[\"land\"]`",
                ));
            }
            Ok(SacrificeFollowup::SearchLandsToBattlefieldTapped)
        }
        (5, "choose_own_graveyard_return") => {
            if !targets.is_empty() || followup.len() != 3 {
                return Err(err(
                    "any_number_sacrifice_result graveyard return must be untargeted",
                ));
            }
            let sel = followup
                .get("selection")
                .and_then(Value::as_object)
                .ok_or_else(|| err("any_number_sacrifice_result graveyard return missing selection"))?;
            let committed = sel
                .get("committed_count")
                .and_then(Value::as_object)
                .ok_or_else(|| err("any_number_sacrifice_result graveyard return missing committed_count"))?;
            let types = sel
                .get("types_any")
                .and_then(Value::as_array)
                .ok_or_else(|| err("any_number_sacrifice_result graveyard return missing types_any"))?;
            if sel.get("schema_version").and_then(Value::as_u64) != Some(7)
                || committed.get("kind").and_then(Value::as_str) != Some("committed_sacrifice_count")
                || committed.get("schema_version").and_then(Value::as_u64) != Some(1)
                || types.len() != 1
                || types[0].as_str() != Some("creature")
            {
                return Err(err(
                    "any_number_sacrifice_result graveyard creature return outside supported contract",
                ));
            }
            Ok(SacrificeFollowup::ReturnCreaturesFromGraveyard { exact_count: true })
        }
        (6, "choose_own_graveyard_return") if players == RecipientRef::AllPlayers && !any_number => {
            if !targets.is_empty() || followup.len() != 3 || domain != SacrificeDomain::Creatures {
                return Err(err(
                    "each-player creature sacrifice graveyard return outside supported contract",
                ));
            }
            let sel = followup
                .get("selection")
                .and_then(Value::as_object)
                .ok_or_else(|| err("each-player sacrifice return missing selection"))?;
            if sel.get("schema_version").and_then(Value::as_u64) != Some(9)
                || sel.get("excluded_object_ids").and_then(Value::as_array).is_none_or(|a| !a.is_empty())
                || !sel.get("types_any").is_some_and(is_permanent_return_types)
            {
                return Err(err(
                    "each-player creature sacrifice graveyard return selection mismatch",
                ));
            }
            Ok(SacrificeFollowup::ReturnOtherPermanentFromGraveyard { to_hand: false })
        }
        (7, "choose_own_graveyard_return") if players == RecipientRef::AllPlayers && !any_number => {
            if !targets.is_empty()
                || followup.len() != 3
                || domain != SacrificeDomain::CreatureOrPlaneswalker
            {
                return Err(err(
                    "each-player creature/planeswalker sacrifice hand return outside supported contract",
                ));
            }
            let sel = followup
                .get("selection")
                .and_then(Value::as_object)
                .ok_or_else(|| err("each-player sacrifice hand return missing selection"))?;
            if sel.get("schema_version").and_then(Value::as_u64) != Some(10)
                || sel.get("excluded_object_ids").and_then(Value::as_array).is_none_or(|a| !a.is_empty())
                || !sel.get("types_any").is_some_and(is_permanent_return_types)
            {
                return Err(err(
                    "each-player creature/planeswalker sacrifice hand return selection mismatch",
                ));
            }
            Ok(SacrificeFollowup::ReturnOtherPermanentFromGraveyard { to_hand: true })
        }
        _ => Err(err(format!(
            "choose_cards_apnap `any_number_sacrifice_result` has unsupported follow-up sv={marker_sv} op=`{op}`"
        ))),
    }
}

/// Lower V6 `choose_cards_apnap` containing `any_number_sacrifice_result` into
/// `Operation::CommittedSacrifice { spec }`.
pub fn lower_any_number_sacrifice_result(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err(
            "choose_cards_apnap `any_number_sacrifice_result` requires schema version 6+",
        ));
    }
    if str_field(map, "op") != Some("choose_cards_apnap") {
        return Err(err("expected opcode `choose_cards_apnap`"));
    }
    for key in map.keys() {
        if !OUTER_ALLOWED_KEYS.contains(&key.as_str()) {
            return Err(err(format!(
                "choose_cards_apnap `any_number_sacrifice_result` has unsupported field `{key}`"
            )));
        }
    }
    if str_field(map, "actor") != Some("$controller")
        || str_field(map, "zone") != Some("battlefield")
        || str_field(map, "then") != Some("sacrifice")
    {
        return Err(err(
            "choose_cards_apnap `any_number_sacrifice_result` requires controller battlefield sacrifice",
        ));
    }
    if map
        .get("prompt")
        .and_then(Value::as_str)
        .is_none_or(|s| s.trim().is_empty())
    {
        return Err(err(
            "choose_cards_apnap `any_number_sacrifice_result` requires a non-empty prompt",
        ));
    }
    let players = parse_players(
        map.get("players")
            .ok_or_else(|| err("choose_cards_apnap missing `players`"))?,
    )?;
    let count_val = map
        .get("count")
        .ok_or_else(|| err("choose_cards_apnap missing `count`"))?;
    let any_number = if is_any_number_count(count_val) {
        true
    } else if count_val.as_u64() == Some(1) {
        false
    } else {
        return Err(err(
            "choose_cards_apnap `any_number_sacrifice_result` requires `any_number_sacrifice` or count 1",
        ));
    };
    let exclude_ref = match map.get("exclude_ref") {
        None | Some(Value::Null) => None,
        Some(Value::String(s)) => Some(s.as_str()),
        Some(_) => {
            return Err(err(
                "choose_cards_apnap `exclude_ref` must be a string or null",
            ));
        }
    };
    let raw_pred = map
        .get("predicate")
        .ok_or_else(|| err("choose_cards_apnap missing `predicate`"))?;
    let _ = lower_object_predicate_ext(
        raw_pred,
        Some(&[Zone::Battlefield]),
        None,
        exclude_ref.map(|_| true),
        ctx.schema_version,
        true,
        true,
        true,
    )?;

    let marker = map
        .get("any_number_sacrifice_result")
        .and_then(Value::as_object)
        .ok_or_else(|| err("choose_cards_apnap `any_number_sacrifice_result` must be an object"))?;
    for key in marker.keys() {
        if !MARKER_ALLOWED_KEYS.contains(&key.as_str()) {
            return Err(err(format!(
                "choose_cards_apnap `any_number_sacrifice_result` has unsupported marker field `{key}`"
            )));
        }
    }
    let marker_sv = marker
        .get("schema_version")
        .and_then(Value::as_u64)
        .ok_or_else(|| err("any_number_sacrifice_result missing integer `schema_version`"))?;
    let domain_name = marker
        .get("domain")
        .and_then(Value::as_str)
        .ok_or_else(|| err("any_number_sacrifice_result missing string `domain`"))?;
    let domain = parse_domain(domain_name, players.clone(), any_number, exclude_ref)?;
    let followup_obj = marker
        .get("followup")
        .and_then(Value::as_object)
        .ok_or_else(|| err("any_number_sacrifice_result missing object `followup`"))?;
    let followup = parse_followup(marker_sv, domain, players.clone(), any_number, followup_obj, targets)?;
    let spec = CommittedSacrificeSpec {
        players,
        domain,
        any_number,
        followup,
    };
    spec.validate()
        .map_err(|e| err(format!("invalid committed sacrifice spec: {}", e.detail)))?;
    Ok(Operation::CommittedSacrifice { spec })
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_lowering_input::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn as_map(v: &Value) -> &Map<String, Value> {
        v.as_object().expect("object")
    }

    fn test_ctx() -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: "w8:resolve:front:n1".to_string(),
            ability_id: "w8:resolve:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            destination: Some("graveyard".to_string()),
            trust_level: "trusted".to_string(),
            capability_dependencies: Vec::new(),
            coverage: vec!["generated_oracle_ir".to_string()],
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "w8-card-1".to_string(),
            name: "Test Card".to_string(),
            layout: "normal".to_string(),
            type_line: "Sorcery".to_string(),
            mana_cost: Some("{1}{B}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "w8-card-1".to_string(),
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

    fn bf_pred(types_all: &[&str], types_any: &[&str], subtypes_all: &[&str]) -> Value {
        json!({
            "colors_all": [],
            "colors_any": [],
            "controller": null,
            "exclude_ref": null,
            "excluded_types": [],
            "include_phased_out": false,
            "keywords_all": [],
            "known_to_actor": null,
            "owner": null,
            "subtypes_all": subtypes_all,
            "supertypes_all": [],
            "tapped": null,
            "token": null,
            "types_all": types_all,
            "types_any": types_any,
            "zones": ["battlefield"]
        })
    }

    #[test]
    fn lowers_bontu_landslide_scapeshift_deadly_brew_and_yuna() {
        let (record, program) = test_ctx();
        let ctx = LoweringContext::new(&record, &program, 6);
        let mut derivs = Vec::new();

        let bontu = json!({
            "actor": "$controller",
            "any_number_sacrifice_result": {
                "domain": "other_permanents",
                "followup": {"count": 1, "op": "draw", "player": "$controller", "private": true},
                "schema_version": 1
            },
            "count": {"kind": "any_number_sacrifice", "schema_version": 1},
            "exclude_ref": "$source.zone_object",
            "op": "choose_cards_apnap",
            "players": ["$controller"],
            "predicate": bf_pred(&[], &[], &[]),
            "prompt": "Choose any number of permanents you control to sacrifice.",
            "then": "sacrifice",
            "zone": "battlefield"
        });
        assert_eq!(
            lower_any_number_sacrifice_result(&ctx, as_map(&bontu), &[], &mut derivs).unwrap(),
            Operation::CommittedSacrifice {
                spec: CommittedSacrificeSpec {
                    players: RecipientRef::Controller,
                    domain: SacrificeDomain::OtherPermanents,
                    any_number: true,
                    followup: SacrificeFollowup::Draw { per_sacrifice: 1 },
                }
            }
        );

        let landslide = json!({
            "actor": "$controller",
            "any_number_sacrifice_result": {
                "domain": "mountains",
                "followup": {"amount": 1, "op": "damage", "player": "$controller", "recipient": "player_or_planeswalker"},
                "schema_version": 3
            },
            "count": {"kind": "any_number_sacrifice", "schema_version": 1},
            "op": "choose_cards_apnap",
            "players": ["$controller"],
            "predicate": bf_pred(&["land"], &[], &["mountain"]),
            "prompt": "Choose any number of permanents you control to sacrifice.",
            "then": "sacrifice",
            "zone": "battlefield"
        });
        assert_eq!(
            lower_any_number_sacrifice_result(
                &ctx,
                as_map(&landslide),
                &[TargetRequirement::PlayerOrPlaneswalker],
                &mut derivs
            )
            .unwrap(),
            Operation::CommittedSacrifice {
                spec: CommittedSacrificeSpec {
                    players: RecipientRef::Controller,
                    domain: SacrificeDomain::Mountains,
                    any_number: true,
                    followup: SacrificeFollowup::DealDamage {
                        target: 0,
                        per_sacrifice: 1,
                    },
                }
            }
        );

        let scapeshift = json!({
            "actor": "$controller",
            "any_number_sacrifice_result": {
                "domain": "lands",
                "followup": {
                    "count": {"maximum": null, "minimum": 0},
                    "destination": "battlefield",
                    "enters_tapped_override": true,
                    "op": "search",
                    "player": "$controller",
                    "reveal": false,
                    "schema_version": 33,
                    "selector": {"types": ["land"]},
                    "shuffle_after": true,
                    "zone": "library"
                },
                "schema_version": 5
            },
            "count": {"kind": "any_number_sacrifice", "schema_version": 1},
            "op": "choose_cards_apnap",
            "players": ["$controller"],
            "predicate": bf_pred(&["land"], &[], &[]),
            "prompt": "Choose any number of permanents you control to sacrifice.",
            "then": "sacrifice",
            "zone": "battlefield"
        });
        assert!(lower_any_number_sacrifice_result(&ctx, as_map(&scapeshift), &[], &mut derivs).is_ok());

        let deadly_brew = json!({
            "actor": "$controller",
            "any_number_sacrifice_result": {
                "domain": "each_player_creature_or_planeswalker",
                "followup": {
                    "op": "choose_own_graveyard_return",
                    "player": "$controller",
                    "selection": {
                        "excluded_object_ids": [],
                        "schema_version": 10,
                        "types_any": ["artifact", "battle", "creature", "enchantment", "land", "planeswalker"]
                    }
                },
                "schema_version": 7
            },
            "count": 1,
            "op": "choose_cards_apnap",
            "players": "all",
            "predicate": bf_pred(&[], &["creature", "planeswalker"], &[]),
            "prompt": "Choose a creature or planeswalker you control to sacrifice.",
            "then": "sacrifice",
            "zone": "battlefield"
        });
        assert!(lower_any_number_sacrifice_result(&ctx, as_map(&deadly_brew), &[], &mut derivs).is_ok());

        // Reject missing target on damage follow-up.
        assert!(lower_any_number_sacrifice_result(&ctx, as_map(&landslide), &[], &mut derivs).is_err());

        // Reject unknown outer field.
        let mut bad = bontu;
        bad.as_object_mut().unwrap().insert("unexpected".into(), json!(true));
        assert!(lower_any_number_sacrifice_result(&ctx, as_map(&bad), &[], &mut derivs).is_err());
    }
}
