//! Graveyard return strict specs, validators, and shared graveyard-hand helpers.
//!
//! Extracted verbatim from `w8_graveyard_hand_ext.rs`.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::CardType;

use crate::lowering::context::{
    LoweringError, LoweringResult, card_type_from_name, exact_bool, exact_nonempty_str, exact_str,
    exact_str_list, exact_u16, exact_u32,
};

// ---------------------------------------------------------------------------
// Opcode constants
// ---------------------------------------------------------------------------

pub(crate) const OP_RETURN_GY_TO_HAND: &str = "return_graveyard_card_to_owner_hand";
pub(crate) const OP_CHOOSE_OWN_GY_RETURN: &str = "choose_own_graveyard_return";
pub(crate) const OP_RETURN_RANDOM_GY_CARDS: &str = "return_random_graveyard_cards";

// ---------------------------------------------------------------------------
// Local strict map key helper (exact-match, sorted error reporting)
// ---------------------------------------------------------------------------

pub(crate) fn require_exact_map_keys(
    map: &Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<()> {
    let exact = map.len() == expected.len() && expected.iter().all(|key| map.contains_key(*key));
    if !exact {
        let mut got: Vec<&str> = map.keys().map(String::as_str).collect();
        got.sort_unstable();
        return Err(LoweringError::native(format!(
            "{label} has unexpected keys: got {got:?}, expected {expected:?}"
        )));
    }
    Ok(())
}

pub(crate) fn require_exact_op(map: &Map<String, Value>, expected_op: &str) -> LoweringResult<()> {
    let raw = map
        .get("op")
        .ok_or_else(|| LoweringError::native(format!("`{expected_op}` missing field `op`")))?;
    let op = exact_str(raw, &format!("`{expected_op}`.op"))?;
    if op != expected_op {
        return Err(LoweringError::native(format!(
            "expected op `{expected_op}`, got `{op}`"
        )));
    }
    Ok(())
}

pub(crate) fn require_true(value: &Value, label: &str) -> LoweringResult<()> {
    if !exact_bool(value, label)? {
        return Err(LoweringError::native(format!("{label} must be `true`")));
    }
    Ok(())
}

pub(crate) fn require_version_u16(value: &Value, expected: u16, label: &str) -> LoweringResult<u16> {
    let got = exact_u16(value, label)?;
    if got != expected {
        return Err(LoweringError::native(format!(
            "{label} must be {expected}, got {got}"
        )));
    }
    Ok(got)
}

pub(crate) fn require_positive_u32(value: &Value, label: &str) -> LoweringResult<u32> {
    let got = exact_u32(value, label)?;
    if got == 0 {
        return Err(LoweringError::native(format!("{label} must be positive")));
    }
    Ok(got)
}

pub(crate) fn require_object<'a>(value: &'a Value, label: &str) -> LoweringResult<&'a Map<String, Value>> {
    value
        .as_object()
        .ok_or_else(|| LoweringError::native(format!("{label} must be a JSON object")))
}

fn parse_card_type_list(value: &Value, label: &str) -> LoweringResult<Vec<CardType>> {
    let raw = exact_str_list(value, label)?;
    let mut out = Vec::with_capacity(raw.len());
    for (idx, item) in raw.iter().enumerate() {
        let ct = card_type_from_name(item).ok_or_else(|| {
            LoweringError::native(format!("{label}[{idx}] has unsupported card type {item:?}"))
        })?;
        if !out.contains(&ct) {
            out.push(ct);
        }
    }
    Ok(out)
}

fn parse_target_group_ref(raw: &str) -> Option<(String, u8)> {
    let rest = raw.strip_prefix("$target_group.")?;
    let (group, slot_str) = rest.rsplit_once('.')?;
    if group.is_empty() {
        return None;
    }
    let slot = slot_str.parse::<u8>().ok()?;
    Some((group.to_string(), slot))
}


// ===========================================================================
// 1. return_graveyard_card_to_owner_hand
// ===========================================================================

const RET_PLAIN_KEYS: &[&str] = &["card", "op"];
const RET_LKI_KEYS: &[&str] = &[
    "card",
    "expected_zone_change_counter",
    "op",
    "schema_version",
];
const RET_V3_KEYS: &[&str] = &["card", "op", "schema_version"];
const RET_SUBTYPE_DRAW_KEYS: &[&str] = &["card", "graveyard_return_subtype_draw", "op"];
const RET_POWER_LIFE_KEYS: &[&str] = &["card", "op", "subtype_gy_return_power_life"];
const RET_FOLLOWUP_KEYS: &[&str] = &["schema_version", "subtype"];

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub(crate) enum ReturnGraveyardCardRef {
    Target0,
    TargetGroup {
        group: String,
        slot: u8,
    },
    ContextCardLki {
        expected_zone_change_counter: String,
    },
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub(crate) enum ReturnGraveyardFollowup {
    None,
    SubtypeDraw {
        schema_version: u32,
        subtype: String,
    },
    SubtypePowerLife {
        schema_version: u32,
        subtype: String,
    },
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub(crate) struct ReturnGraveyardCardToOwnerHandSpec {
    pub(crate) card: ReturnGraveyardCardRef,
    pub(crate) schema_version: Option<u16>,
    pub(crate) followup: ReturnGraveyardFollowup,
}

fn parse_return_followup(
    value: &Value,
    label: &str,
    is_power_life: bool,
) -> LoweringResult<ReturnGraveyardFollowup> {
    let obj = require_object(value, label)?;
    require_exact_map_keys(obj, RET_FOLLOWUP_KEYS, label)?;
    let schema_version =
        require_positive_u32(&obj["schema_version"], &format!("{label}.schema_version"))?;
    let subtype = exact_nonempty_str(&obj["subtype"], &format!("{label}.subtype"))?.to_string();
    if is_power_life {
        Ok(ReturnGraveyardFollowup::SubtypePowerLife {
            schema_version,
            subtype,
        })
    } else {
        Ok(ReturnGraveyardFollowup::SubtypeDraw {
            schema_version,
            subtype,
        })
    }
}

pub(crate) fn parse_return_graveyard_card_to_owner_hand(
    map: &Map<String, Value>,
) -> LoweringResult<ReturnGraveyardCardToOwnerHandSpec> {
    require_exact_op(map, OP_RETURN_GY_TO_HAND)?;

    if map.contains_key("expected_zone_change_counter") {
        require_exact_map_keys(map, RET_LKI_KEYS, OP_RETURN_GY_TO_HAND)?;
        let card = exact_str(&map["card"], "`return_graveyard_card_to_owner_hand`.card")?;
        if card != "$context.card" {
            return Err(LoweringError::native(format!(
                "`{OP_RETURN_GY_TO_HAND}` LKI shape requires card=\"$context.card\", got {card:?}"
            )));
        }
        let zcc = exact_str(
            &map["expected_zone_change_counter"],
            "`return_graveyard_card_to_owner_hand`.expected_zone_change_counter",
        )?;
        if zcc != "$context.card_zone_change_counter" {
            return Err(LoweringError::native(format!(
                "`{OP_RETURN_GY_TO_HAND}` LKI shape requires expected_zone_change_counter=\"$context.card_zone_change_counter\", got {zcc:?}"
            )));
        }
        let sv = require_version_u16(
            &map["schema_version"],
            2,
            "`return_graveyard_card_to_owner_hand`.schema_version",
        )?;
        return Ok(ReturnGraveyardCardToOwnerHandSpec {
            card: ReturnGraveyardCardRef::ContextCardLki {
                expected_zone_change_counter: zcc.to_string(),
            },
            schema_version: Some(sv),
            followup: ReturnGraveyardFollowup::None,
        });
    }

    if map.contains_key("graveyard_return_subtype_draw") {
        require_exact_map_keys(map, RET_SUBTYPE_DRAW_KEYS, OP_RETURN_GY_TO_HAND)?;
        let card = exact_str(&map["card"], "`return_graveyard_card_to_owner_hand`.card")?;
        if card != "$target.0" {
            return Err(LoweringError::native(format!(
                "`{OP_RETURN_GY_TO_HAND}` subtype_draw shape requires card=\"$target.0\", got {card:?}"
            )));
        }
        let followup = parse_return_followup(
            &map["graveyard_return_subtype_draw"],
            "`return_graveyard_card_to_owner_hand`.graveyard_return_subtype_draw",
            false,
        )?;
        return Ok(ReturnGraveyardCardToOwnerHandSpec {
            card: ReturnGraveyardCardRef::Target0,
            schema_version: None,
            followup,
        });
    }

    if map.contains_key("subtype_gy_return_power_life") {
        require_exact_map_keys(map, RET_POWER_LIFE_KEYS, OP_RETURN_GY_TO_HAND)?;
        let card = exact_str(&map["card"], "`return_graveyard_card_to_owner_hand`.card")?;
        if card != "$target.0" {
            return Err(LoweringError::native(format!(
                "`{OP_RETURN_GY_TO_HAND}` power_life shape requires card=\"$target.0\", got {card:?}"
            )));
        }
        let followup = parse_return_followup(
            &map["subtype_gy_return_power_life"],
            "`return_graveyard_card_to_owner_hand`.subtype_gy_return_power_life",
            true,
        )?;
        return Ok(ReturnGraveyardCardToOwnerHandSpec {
            card: ReturnGraveyardCardRef::Target0,
            schema_version: None,
            followup,
        });
    }

    if map.contains_key("schema_version") {
        require_exact_map_keys(map, RET_V3_KEYS, OP_RETURN_GY_TO_HAND)?;
        let card = exact_str(&map["card"], "`return_graveyard_card_to_owner_hand`.card")?;
        if card != "$target.0" {
            return Err(LoweringError::native(format!(
                "`{OP_RETURN_GY_TO_HAND}` schema_version=3 shape requires card=\"$target.0\", got {card:?}"
            )));
        }
        let sv = require_version_u16(
            &map["schema_version"],
            3,
            "`return_graveyard_card_to_owner_hand`.schema_version",
        )?;
        return Ok(ReturnGraveyardCardToOwnerHandSpec {
            card: ReturnGraveyardCardRef::Target0,
            schema_version: Some(sv),
            followup: ReturnGraveyardFollowup::None,
        });
    }

    require_exact_map_keys(map, RET_PLAIN_KEYS, OP_RETURN_GY_TO_HAND)?;
    let card = exact_str(&map["card"], "`return_graveyard_card_to_owner_hand`.card")?;
    let card_ref = if card == "$target.0" {
        ReturnGraveyardCardRef::Target0
    } else if let Some((group, slot)) = parse_target_group_ref(card) {
        ReturnGraveyardCardRef::TargetGroup { group, slot }
    } else {
        return Err(LoweringError::native(format!(
            "`{OP_RETURN_GY_TO_HAND}` has unsupported card reference {card:?}"
        )));
    };

    Ok(ReturnGraveyardCardToOwnerHandSpec {
        card: card_ref,
        schema_version: None,
        followup: ReturnGraveyardFollowup::None,
    })
}


// ===========================================================================
// 3. choose_own_graveyard_return
// ===========================================================================

const CHOOSE_GY_STD_KEYS: &[&str] = &["op", "player", "selection"];
const CHOOSE_GY_OPPONENT_KEYS: &[&str] = &["op", "opponent_hand_return", "player"];
const CHOOSE_GY_DEFENDER_KEYS: &[&str] = &[
    "defender",
    "defender_chosen",
    "graveyard_owner",
    "op",
    "player",
    "selection",
];

const CHOOSE_SEL_BASE_KEYS: &[&str] = &["schema_version", "types_any"];
const CHOOSE_SEL_EXCLUDED_SUBTYPE_KEYS: &[&str] =
    &["excluded_creature_subtype", "schema_version", "types_any"];
const CHOOSE_SEL_MV_MAX_KEYS: &[&str] = &["mana_value_max", "schema_version", "types_any"];
const CHOOSE_SEL_TOTAL_MV_MAX_KEYS: &[&str] =
    &["schema_version", "total_mana_value_max", "types_any"];
const CHOOSE_SEL_EXCLUDED_IDS_KEYS: &[&str] =
    &["excluded_object_ids", "schema_version", "types_any"];
const CHOOSE_SEL_ALT_SUBTYPE_KEYS: &[&str] = &["alternate_subtype", "schema_version", "types_any"];
const CHOOSE_SEL_COMMITTED_KEYS: &[&str] = &["committed_count", "schema_version", "types_any"];
const COMMITTED_COUNT_KEYS: &[&str] = &["kind", "schema_version"];

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub(crate) enum ChooseGraveyardModifier {
    None,
    ExcludedCreatureSubtype(String),
    ManaValueMax(u32),
    TotalManaValueMax(u32),
    ExcludedObjectIds(Vec<String>),
    AlternateSubtype(String),
    CommittedSacrificeCount,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub(crate) struct ChooseGraveyardSelection {
    pub(crate) schema_version: u16,
    pub(crate) types_any: Vec<CardType>,
    pub(crate) modifier: ChooseGraveyardModifier,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub(crate) enum OpponentHandReturnKind {
    TargetCreatureCard,
    Opponent,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub(crate) enum ChooseOwnGraveyardReturnSpec {
    OwnSelection(ChooseGraveyardSelection),
    OpponentHandReturn {
        player: String,
        kind: OpponentHandReturnKind,
    },
    DefenderScopedSelection {
        defender: String,
        defender_chosen: bool,
        graveyard_owner: String,
        selection: ChooseGraveyardSelection,
    },
}

fn parse_choose_gy_selection(
    value: &Value,
    label: &str,
) -> LoweringResult<ChooseGraveyardSelection> {
    let sel = require_object(value, label)?;
    let sv = exact_u16(
        sel.get("schema_version")
            .ok_or_else(|| LoweringError::native(format!("{label} missing schema_version")))?,
        &format!("{label}.schema_version"),
    )?;
    if !(1..=13).contains(&sv) {
        return Err(LoweringError::native(format!(
            "{label}.schema_version={sv} is outside observed range 1..=13"
        )));
    }
    let types_any = parse_card_type_list(
        sel.get("types_any")
            .ok_or_else(|| LoweringError::native(format!("{label} missing types_any")))?,
        &format!("{label}.types_any"),
    )?;

    let modifier = if sel.contains_key("excluded_creature_subtype") {
        require_exact_map_keys(sel, CHOOSE_SEL_EXCLUDED_SUBTYPE_KEYS, label)?;
        if sv != 3 {
            return Err(LoweringError::native(format!(
                "{label}.excluded_creature_subtype requires schema_version=3, got {sv}"
            )));
        }
        ChooseGraveyardModifier::ExcludedCreatureSubtype(
            exact_nonempty_str(
                &sel["excluded_creature_subtype"],
                &format!("{label}.excluded_creature_subtype"),
            )?
            .to_string(),
        )
    } else if sel.contains_key("mana_value_max") {
        require_exact_map_keys(sel, CHOOSE_SEL_MV_MAX_KEYS, label)?;
        if sv != 4 {
            return Err(LoweringError::native(format!(
                "{label}.mana_value_max requires schema_version=4, got {sv}"
            )));
        }
        ChooseGraveyardModifier::ManaValueMax(exact_u32(
            &sel["mana_value_max"],
            &format!("{label}.mana_value_max"),
        )?)
    } else if sel.contains_key("total_mana_value_max") {
        require_exact_map_keys(sel, CHOOSE_SEL_TOTAL_MV_MAX_KEYS, label)?;
        if !matches!(sv, 8 | 13) {
            return Err(LoweringError::native(format!(
                "{label}.total_mana_value_max requires schema_version 8 or 13, got {sv}"
            )));
        }
        ChooseGraveyardModifier::TotalManaValueMax(exact_u32(
            &sel["total_mana_value_max"],
            &format!("{label}.total_mana_value_max"),
        )?)
    } else if sel.contains_key("excluded_object_ids") {
        require_exact_map_keys(sel, CHOOSE_SEL_EXCLUDED_IDS_KEYS, label)?;
        if !matches!(sv, 9 | 10) {
            return Err(LoweringError::native(format!(
                "{label}.excluded_object_ids requires schema_version 9 or 10, got {sv}"
            )));
        }
        let ids = exact_str_list(
            &sel["excluded_object_ids"],
            &format!("{label}.excluded_object_ids"),
        )?
        .into_iter()
        .map(str::to_string)
        .collect();
        ChooseGraveyardModifier::ExcludedObjectIds(ids)
    } else if sel.contains_key("alternate_subtype") {
        require_exact_map_keys(sel, CHOOSE_SEL_ALT_SUBTYPE_KEYS, label)?;
        if sv != 12 {
            return Err(LoweringError::native(format!(
                "{label}.alternate_subtype requires schema_version=12, got {sv}"
            )));
        }
        ChooseGraveyardModifier::AlternateSubtype(
            exact_nonempty_str(
                &sel["alternate_subtype"],
                &format!("{label}.alternate_subtype"),
            )?
            .to_string(),
        )
    } else if sel.contains_key("committed_count") {
        require_exact_map_keys(sel, CHOOSE_SEL_COMMITTED_KEYS, label)?;
        if sv != 7 {
            return Err(LoweringError::native(format!(
                "{label}.committed_count requires schema_version=7, got {sv}"
            )));
        }
        let cc_label = format!("{label}.committed_count");
        let cc = require_object(&sel["committed_count"], &cc_label)?;
        require_exact_map_keys(cc, COMMITTED_COUNT_KEYS, &cc_label)?;
        if exact_str(&cc["kind"], &format!("{cc_label}.kind"))? != "committed_sacrifice_count" {
            return Err(LoweringError::native(format!(
                "{cc_label}.kind must be \"committed_sacrifice_count\""
            )));
        }
        require_version_u16(
            &cc["schema_version"],
            1,
            &format!("{cc_label}.schema_version"),
        )?;
        ChooseGraveyardModifier::CommittedSacrificeCount
    } else {
        require_exact_map_keys(sel, CHOOSE_SEL_BASE_KEYS, label)?;
        ChooseGraveyardModifier::None
    };

    Ok(ChooseGraveyardSelection {
        schema_version: sv,
        types_any,
        modifier,
    })
}

pub(crate) fn parse_choose_own_graveyard_return(
    map: &Map<String, Value>,
) -> LoweringResult<ChooseOwnGraveyardReturnSpec> {
    require_exact_op(map, OP_CHOOSE_OWN_GY_RETURN)?;

    if map.contains_key("opponent_hand_return") {
        require_exact_map_keys(map, CHOOSE_GY_OPPONENT_KEYS, OP_CHOOSE_OWN_GY_RETURN)?;
        let player = exact_str(&map["player"], "`choose_own_graveyard_return`.player")?;
        let raw_kind = exact_str(
            &map["opponent_hand_return"],
            "`choose_own_graveyard_return`.opponent_hand_return",
        )?;
        let kind = match (raw_kind, player) {
            ("target_creature_card", "$target.0") => OpponentHandReturnKind::TargetCreatureCard,
            ("opponent", "$controller") => OpponentHandReturnKind::Opponent,
            _ => {
                return Err(LoweringError::native(format!(
                    "`{OP_CHOOSE_OWN_GY_RETURN}` invalid opponent_hand_return={raw_kind:?} for player={player:?}"
                )));
            }
        };
        return Ok(ChooseOwnGraveyardReturnSpec::OpponentHandReturn {
            player: player.to_string(),
            kind,
        });
    }

    if map.contains_key("defender") || map.contains_key("graveyard_owner") {
        require_exact_map_keys(map, CHOOSE_GY_DEFENDER_KEYS, OP_CHOOSE_OWN_GY_RETURN)?;
        let player = exact_str(&map["player"], "`choose_own_graveyard_return`.player")?;
        let defender = exact_str(&map["defender"], "`choose_own_graveyard_return`.defender")?;
        let gy_owner = exact_str(
            &map["graveyard_owner"],
            "`choose_own_graveyard_return`.graveyard_owner",
        )?;
        let defender_chosen = exact_bool(
            &map["defender_chosen"],
            "`choose_own_graveyard_return`.defender_chosen",
        )?;
        if player != "$controller"
            || gy_owner != "$controller"
            || defender != "$context.defending_player"
        {
            return Err(LoweringError::native(format!(
                "`{OP_CHOOSE_OWN_GY_RETURN}` defender shape requires player/graveyard_owner=\"$controller\" and defender=\"$context.defending_player\""
            )));
        }
        let selection = parse_choose_gy_selection(
            &map["selection"],
            "`choose_own_graveyard_return`.selection",
        )?;
        return Ok(ChooseOwnGraveyardReturnSpec::DefenderScopedSelection {
            defender: defender.to_string(),
            defender_chosen,
            graveyard_owner: gy_owner.to_string(),
            selection,
        });
    }

    require_exact_map_keys(map, CHOOSE_GY_STD_KEYS, OP_CHOOSE_OWN_GY_RETURN)?;
    let player = exact_str(&map["player"], "`choose_own_graveyard_return`.player")?;
    if player != "$controller" {
        return Err(LoweringError::native(format!(
            "`{OP_CHOOSE_OWN_GY_RETURN}` requires player=\"$controller\", got {player:?}"
        )));
    }
    let selection =
        parse_choose_gy_selection(&map["selection"], "`choose_own_graveyard_return`.selection")?;
    Ok(ChooseOwnGraveyardReturnSpec::OwnSelection(selection))
}


// ===========================================================================
// 5. return_random_graveyard_cards
// ===========================================================================

const RANDOM_GY_KEYS: &[&str] = &["actor", "count", "op", "selection"];
const RANDOM_GY_SEL_KEYS: &[&str] = &["schema_version", "subject", "subtype"];
const RANDOM_GY_CAST_X_KEYS: &[&str] = &["coefficient", "kind", "schema_version"];

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub(crate) enum RandomGraveyardCount {
    Fixed(u32),
    CastXEffectAmount { coefficient: u32 },
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub(crate) enum RandomGraveyardSubject {
    Card,
    CreatureCard,
    InstantCard,
    InstantOrSorceryCard,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
pub(crate) struct ReturnRandomGraveyardCardsSpec {
    pub(crate) count: RandomGraveyardCount,
    pub(crate) schema_version: u16,
    pub(crate) subject: RandomGraveyardSubject,
    pub(crate) subtype: Option<String>,
}

pub(crate) fn parse_return_random_graveyard_cards(
    map: &Map<String, Value>,
) -> LoweringResult<ReturnRandomGraveyardCardsSpec> {
    require_exact_op(map, OP_RETURN_RANDOM_GY_CARDS)?;
    require_exact_map_keys(map, RANDOM_GY_KEYS, OP_RETURN_RANDOM_GY_CARDS)?;

    let actor = exact_str(&map["actor"], "`return_random_graveyard_cards`.actor")?;
    if actor != "$controller" {
        return Err(LoweringError::native(format!(
            "`{OP_RETURN_RANDOM_GY_CARDS}` requires actor=\"$controller\", got {actor:?}"
        )));
    }

    let count = match &map["count"] {
        Value::Number(_) => RandomGraveyardCount::Fixed(require_positive_u32(
            &map["count"],
            "`return_random_graveyard_cards`.count",
        )?),
        Value::Object(obj) => {
            require_exact_map_keys(
                obj,
                RANDOM_GY_CAST_X_KEYS,
                "`return_random_graveyard_cards`.count",
            )?;
            let kind = exact_str(&obj["kind"], "`return_random_graveyard_cards`.count.kind")?;
            if kind != "cast_x_effect_amount" {
                return Err(LoweringError::native(format!(
                    "`{OP_RETURN_RANDOM_GY_CARDS}` count.kind must be \"cast_x_effect_amount\", got {kind:?}"
                )));
            }
            require_version_u16(
                &obj["schema_version"],
                1,
                "`return_random_graveyard_cards`.count.schema_version",
            )?;
            let coefficient = require_positive_u32(
                &obj["coefficient"],
                "`return_random_graveyard_cards`.count.coefficient",
            )?;
            RandomGraveyardCount::CastXEffectAmount { coefficient }
        }
        _ => {
            return Err(LoweringError::native(format!(
                "`{OP_RETURN_RANDOM_GY_CARDS}` count must be a positive integer or cast_x_effect_amount object"
            )));
        }
    };

    let sel_label = "`return_random_graveyard_cards`.selection";
    let sel = require_object(&map["selection"], sel_label)?;
    require_exact_map_keys(sel, RANDOM_GY_SEL_KEYS, sel_label)?;
    let schema_version = exact_u16(
        &sel["schema_version"],
        &format!("{sel_label}.schema_version"),
    )?;
    if !matches!(schema_version, 1 | 3) {
        return Err(LoweringError::native(format!(
            "{sel_label}.schema_version must be 1 or 3, got {schema_version}"
        )));
    }

    let subject = match exact_str(&sel["subject"], &format!("{sel_label}.subject"))? {
        "card" => RandomGraveyardSubject::Card,
        "creature card" => RandomGraveyardSubject::CreatureCard,
        "instant card" => RandomGraveyardSubject::InstantCard,
        "instant or sorcery card" => RandomGraveyardSubject::InstantOrSorceryCard,
        other => {
            return Err(LoweringError::native(format!(
                "{sel_label}.subject has unsupported value {other:?}"
            )));
        }
    };

    let subtype = match &sel["subtype"] {
        Value::Null => None,
        Value::String(_) => {
            Some(exact_nonempty_str(&sel["subtype"], &format!("{sel_label}.subtype"))?.to_string())
        }
        _ => {
            return Err(LoweringError::native(format!(
                "{sel_label}.subtype must be null or a non-empty string"
            )));
        }
    };

    Ok(ReturnRandomGraveyardCardsSpec {
        count,
        schema_version,
        subject,
        subtype,
    })
}


// ===========================================================================
// Focused unit tests
// ===========================================================================

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::cast_permissions::graveyard_graveyard_hand_ext::{
        GrantOwnedGraveyardTurnPlaySpec, parse_grant_owned_graveyard_turn_play,
    };
    use serde_json::json;

    fn as_map(value: &Value) -> &Map<String, Value> {
        value.as_object().expect("test JSON must be an object")
    }

    #[test]
    fn return_gy_to_hand_parses_plain_lki_v3_and_followups_and_rejects_bad_lki() {
        let plain = json!({"op": "return_graveyard_card_to_owner_hand", "card": "$target.0"});
        assert_eq!(
            parse_return_graveyard_card_to_owner_hand(as_map(&plain)).unwrap(),
            ReturnGraveyardCardToOwnerHandSpec {
                card: ReturnGraveyardCardRef::Target0,
                schema_version: None,
                followup: ReturnGraveyardFollowup::None,
            }
        );

        let lki = json!({
            "op": "return_graveyard_card_to_owner_hand",
            "card": "$context.card",
            "expected_zone_change_counter": "$context.card_zone_change_counter",
            "schema_version": 2
        });
        assert!(matches!(
            parse_return_graveyard_card_to_owner_hand(as_map(&lki))
                .unwrap()
                .card,
            ReturnGraveyardCardRef::ContextCardLki { .. }
        ));

        let draw = json!({
            "op": "return_graveyard_card_to_owner_hand",
            "card": "$target.0",
            "graveyard_return_subtype_draw": {"schema_version": 115, "subtype": "zombie"}
        });
        assert_eq!(
            parse_return_graveyard_card_to_owner_hand(as_map(&draw))
                .unwrap()
                .followup,
            ReturnGraveyardFollowup::SubtypeDraw {
                schema_version: 115,
                subtype: "zombie".to_string(),
            }
        );

        let bad_lki = json!({
            "op": "return_graveyard_card_to_owner_hand",
            "card": "$context.card",
            "expected_zone_change_counter": "$context.card_zone_change_counter",
            "schema_version": 3
        });
        assert!(parse_return_graveyard_card_to_owner_hand(as_map(&bad_lki)).is_err());
    }

    #[test]
    fn choose_own_gy_return_parses_selection_opponent_and_defender_shapes() {
        let lively = json!({
            "op": "choose_own_graveyard_return",
            "player": "$controller",
            "selection": {"schema_version": 8, "total_mana_value_max": 4, "types_any": ["creature"]}
        });
        assert_eq!(
            parse_choose_own_graveyard_return(as_map(&lively)).unwrap(),
            ChooseOwnGraveyardReturnSpec::OwnSelection(ChooseGraveyardSelection {
                schema_version: 8,
                types_any: vec![CardType::Creature],
                modifier: ChooseGraveyardModifier::TotalManaValueMax(4),
            })
        );

        let skullwinder = json!({
            "op": "choose_own_graveyard_return",
            "opponent_hand_return": "opponent",
            "player": "$controller"
        });
        assert_eq!(
            parse_choose_own_graveyard_return(as_map(&skullwinder)).unwrap(),
            ChooseOwnGraveyardReturnSpec::OpponentHandReturn {
                player: "$controller".to_string(),
                kind: OpponentHandReturnKind::Opponent,
            }
        );

        let kami = json!({
            "defender": "$context.defending_player",
            "defender_chosen": false,
            "graveyard_owner": "$controller",
            "op": "choose_own_graveyard_return",
            "player": "$controller",
            "selection": {"schema_version": 6, "types_any": []}
        });
        assert!(matches!(
            parse_choose_own_graveyard_return(as_map(&kami)).unwrap(),
            ChooseOwnGraveyardReturnSpec::DefenderScopedSelection {
                defender_chosen: false,
                ..
            }
        ));
    }

    #[test]
    fn random_return_and_turn_play_enforce_closed_schemas() {
        let reap = json!({
            "actor": "$controller",
            "count": {"coefficient": 1, "kind": "cast_x_effect_amount", "schema_version": 1},
            "op": "return_random_graveyard_cards",
            "selection": {"schema_version": 1, "subject": "card", "subtype": null}
        });
        assert_eq!(
            parse_return_random_graveyard_cards(as_map(&reap)).unwrap(),
            ReturnRandomGraveyardCardsSpec {
                count: RandomGraveyardCount::CastXEffectAmount { coefficient: 1 },
                schema_version: 1,
                subject: RandomGraveyardSubject::Card,
                subtype: None,
            }
        );

        let ghoul = json!({
            "actor": "$controller",
            "count": 1,
            "op": "return_random_graveyard_cards",
            "selection": {"schema_version": 1, "subject": "creature card", "subtype": "zombie"}
        });
        assert_eq!(
            parse_return_random_graveyard_cards(as_map(&ghoul))
                .unwrap()
                .subtype
                .as_deref(),
            Some("zombie")
        );

        let kethis = json!({
            "op": "grant_owned_graveyard_turn_play",
            "player": "$controller",
            "schema_version": 4
        });
        assert_eq!(
            parse_grant_owned_graveyard_turn_play(as_map(&kethis)).unwrap(),
            GrantOwnedGraveyardTurnPlaySpec { schema_version: 4 }
        );

        let bad_sv = json!({
            "op": "grant_owned_graveyard_turn_play",
            "player": "$controller",
            "schema_version": 5
        });
        assert!(parse_grant_owned_graveyard_turn_play(as_map(&bad_sv)).is_err());
    }
}
