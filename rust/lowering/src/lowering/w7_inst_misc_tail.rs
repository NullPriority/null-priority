//! Wave 7M standalone lowering handlers for `w7_inst_misc_tail` (90-item packet, dist=3,162).
//!
//! Zero-compile standalone submodule. Do NOT edit `lowering/mod.rs` or
//! `lowering/instructions.rs` directly — wire using the hooklist below.
//!
// W7_HOOKLIST:
// In `lowering/mod.rs` (alphabetical pub mod list):
//     pub mod w7_inst_misc_tail;
//
// In `lowering/instructions.rs` (`OPCODE_TABLE`):
//     ("fabricate", super::w7_inst_misc_tail::lower_fabricate),
//     ("move_if_in_zone", super::w7_inst_misc_tail::lower_move_if_in_zone),
//
// Optional fail-closed diagnostic hook (not required if unknown opcodes already
// fail closed in `instructions.rs`):
//     // ("connive", super::w7_inst_misc_tail::lower_inst_misc_tail_fail_closed),
//     // ("discover", super::w7_inst_misc_tail::lower_inst_misc_tail_fail_closed),
//     // ("extort", super::w7_inst_misc_tail::lower_inst_misc_tail_fail_closed),
//     // ("encode_cipher", super::w7_inst_misc_tail::lower_inst_misc_tail_fail_closed),
//     // ("investigate_sequential", super::w7_inst_misc_tail::lower_inst_misc_tail_fail_closed),
//     // ("recruit", super::w7_inst_misc_tail::lower_inst_misc_tail_fail_closed),
//     // ("ascend", super::w7_inst_misc_tail::lower_inst_misc_tail_fail_closed),
//     // ("grant_ability_fragment", super::w7_inst_misc_tail::lower_inst_misc_tail_fail_closed),
//     // ("order_battlefield_creatures_to_owner_bottom", super::w7_inst_misc_tail::lower_inst_misc_tail_fail_closed),
//     // ("end_turn", super::w7_inst_misc_tail::lower_inst_misc_tail_fail_closed),
//     // ("harness", super::w7_inst_misc_tail::lower_inst_misc_tail_fail_closed),
//     // ("resolve_fixed_object_action", super::w7_inst_misc_tail::lower_inst_misc_tail_fail_closed),
//
//! ## Closed handlers provided here
//! - [`lower_fabricate`]: CR 701.39a `fabricate` (17/17 corpus occurrences; packet item [27], dist=16, solo=12)
//!   -> [`Operation::ChooseOption`] offering `AddSourceCounters(+1/+1, N)` or
//!   `CreateToken(N x 1/1 colorless Servo artifact creature)` with exact
//!   `InstructionBranch::OptionBranch { index: 1 }` derivative addressing.
//! - [`lower_move_if_in_zone`]: strict source-bound `move_if_in_zone` (8/72 corpus occurrences;
//!   packet item [18], dist=30, solo=13):
//!   - Shape A (5 cards: Minion Reflector, Electroduplicate, Chandra Flameshaper,
//!     Nalfeshnee, Kindle the Inner Flame): `$source.zone_object` from `battlefield`
//!     to `graveyard` with `required_controller: "$controller"` and
//!     `transition_kind: "sacrifice"` -> [`Operation::SacrificeSource`] (exact match
//!     with `effects.rs::Operation::SacrificeSource` controller + battlefield guard).
//!   - Shape B (3 cards: Heat Shimmer, Delina Wild Mage, Body Snatcher):
//!     `$source.zone_object` from `battlefield` to `exile` ->
//!     [`Operation::MoveSourceToOwnerZone { destination: Zone::Exile, position: None }`]
//!     (exact match with `effects/move_library.rs::execute_move_source_to_owner_zone`).
//!   - All other `move_if_in_zone` shapes (`$context.card` library/hand moves,
//!     haunt, death-exile, card-specific version flags) fail closed explicitly.
//! - [`lower_inst_misc_tail_fail_closed`]: structured diagnostics for the 12
//!   remaining explicit unsupported opcodes in `w7_inst_misc_tail.json`.

use ring::digest::{SHA256, digest};
use serde_json::{Map, Value};
use std::collections::BTreeMap;
use std::fmt::Write as _;

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{CounterKind, Operation, RecipientRef};
use _np_rules_native::game::artifacts::instruction_path::InstructionBranch;
use _np_rules_native::game::artifacts::{CardType, ImpulseDuration, TokenDefinition};
use _np_rules_native::game::state::{LibraryPosition, Zone};

use super::context::{LoweringContext, LoweringResult, err, str_field};

/// One ranked fail-closed gap row for explicit unsupported opcodes in
/// `w7_inst_misc_tail.json` that lack an existing `Operation` variant.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) struct W7MiscTailGap {
    pub opcode: &'static str,
    pub packet_index: u8,
    pub dist: u32,
    pub solo: u32,
    pub example: &'static str,
    pub blocker: &'static str,
}

/// Explicit unsupported opcodes from `w7_inst_misc_tail.json` verified to have
/// no exact existing `Operation` variant in `artifacts/instruction.rs`.
pub(super) const W7_MISC_TAIL_GAP_REPORT: &[W7MiscTailGap] = &[
    W7MiscTailGap {
        opcode: "connive",
        packet_index: 21,
        dist: 25,
        solo: 17,
        example: "Tiger Shark, Abyssal Hunter",
        blocker: "missing Operation::Connive (draw N, discard N, conditional +1/+1 counter per nonland discarded; CR 701.47)",
    },
    W7MiscTailGap {
        opcode: "discover",
        packet_index: 26,
        dist: 17,
        solo: 10,
        example: "Chimil, the Inner Sun",
        blocker: "missing Operation::Discover (exile until nonland MV<=N, free cast or put to hand, bottom rest random; CR 701.57)",
    },
    W7MiscTailGap {
        opcode: "extort",
        packet_index: 29,
        dist: 14,
        solo: 11,
        example: "Syndicate Heavy",
        blocker: "missing Operation::Extort (optional {W/B} pay, each opponent loses 1 life, controller gains total lost; CR 702.101)",
    },
    W7MiscTailGap {
        opcode: "encode_cipher",
        packet_index: 39,
        dist: 10,
        solo: 0,
        example: "Paranoid Delusions",
        blocker: "missing Operation::EncodeCipher (exile encoded onto creature + combat-damage free-cast trigger; CR 702.99)",
    },
    W7MiscTailGap {
        opcode: "investigate_sequential",
        packet_index: 40,
        dist: 10,
        solo: 8,
        example: "Piper Wright, Publick Reporter",
        blocker: "missing Operation::Investigate / Operation::InvestigateSequential (sequential Clue creation with dynamic scalar_effect_amount; CR 701.35)",
    },
    W7MiscTailGap {
        opcode: "recruit",
        packet_index: 69,
        dist: 4,
        solo: 3,
        example: "Esgaroth Garrison",
        blocker: "missing Operation::Recruit (custom/universes-beyond keyword action without Operation variant)",
    },
    W7MiscTailGap {
        opcode: "ascend",
        packet_index: 71,
        dist: 4,
        solo: 4,
        example: "Secrets of the Golden City",
        blocker: "missing Operation::Ascend (city's blessing designation at >=10 permanents; CR 702.131)",
    },
    W7MiscTailGap {
        opcode: "grant_ability_fragment",
        packet_index: 77,
        dist: 2,
        solo: 0,
        example: "Summon: Primal Odin",
        blocker: "missing Operation::GrantAbilityFragment (runtime granted_triggered ability attachment)",
    },
    W7MiscTailGap {
        opcode: "order_battlefield_creatures_to_owner_bottom",
        packet_index: 80,
        dist: 2,
        solo: 1,
        example: "Terminus",
        blocker: "missing Operation::OrderBattlefieldCreaturesToOwnerBottom (simultaneous owner-ordered tuck of all creatures)",
    },
    W7MiscTailGap {
        opcode: "end_turn",
        packet_index: 85,
        dist: 2,
        solo: 2,
        example: "Time Stop",
        blocker: "missing Operation::EndTurn (exile stack/combat, skip straight to cleanup; CR 722)",
    },
    W7MiscTailGap {
        opcode: "harness",
        packet_index: 86,
        dist: 2,
        solo: 0,
        example: "The Soul Stone",
        blocker: "missing Operation::Harness (harness designation on $source.zone_object)",
    },
    W7MiscTailGap {
        opcode: "resolve_fixed_object_action",
        packet_index: 88,
        dist: 2,
        solo: 0,
        example: "Curtain of Light",
        blocker: "missing Operation::ResolveFixedObjectAction (e.g. become_blocked on $target.0)",
    },
];

fn require_exact_keys(
    map: &Map<String, Value>,
    expected: &[&str],
    op_name: &str,
) -> LoweringResult<()> {
    for key in map.keys() {
        if !expected.contains(&key.as_str()) {
            return Err(err(format!("{op_name} has unexpected field `{key}`")));
        }
    }
    for &key in expected {
        if !map.contains_key(key) {
            return Err(err(format!("{op_name} missing required field `{key}`")));
        }
    }
    Ok(())
}

fn canonical_write(value: &Value, bytes: &mut Vec<u8>) -> serde_json::Result<()> {
    match value {
        Value::Object(map) => {
            let sorted: BTreeMap<&String, &Value> = map.iter().collect();
            bytes.push(b'{');
            for (index, (key, val)) in sorted.iter().enumerate() {
                if index != 0 {
                    bytes.push(b',');
                }
                serde_json::to_writer(&mut *bytes, key)?;
                bytes.push(b':');
                canonical_write(val, bytes)?;
            }
            bytes.push(b'}');
            Ok(())
        }
        Value::Array(values) => {
            bytes.push(b'[');
            for (index, val) in values.iter().enumerate() {
                if index != 0 {
                    bytes.push(b',');
                }
                canonical_write(val, bytes)?;
            }
            bytes.push(b']');
            Ok(())
        }
        _ => serde_json::to_writer(bytes, value),
    }
}

fn compute_sha256_canonical(payload: &Value) -> LoweringResult<String> {
    let mut canonical = Vec::new();
    canonical_write(payload, &mut canonical)
        .map_err(|e| err(format!("cannot canonicalize token payload: {e}")))?;
    let hash = digest(&SHA256, &canonical);
    let mut hex = String::with_capacity(64);
    for byte in hash.as_ref() {
        write!(hex, "{byte:02x}").expect("writing to String succeeds");
    }
    Ok(hex)
}

/// Lower CR 701.39a `fabricate` (17/17 corpus occurrences; all share exact shape
/// `{"op": "fabricate", "amount": <positive int>}`) into [`Operation::ChooseOption`]:
/// - Option 0: put `N` +1/+1 counters on this permanent (`Operation::AddSourceCounters`).
/// - Option 1: create `N` 1/1 colorless Servo artifact creature tokens
///   (`Operation::CreateToken`) addressed at `InstructionBranch::OptionBranch { index: 1 }`.
pub(super) fn lower_fabricate(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("fabricate requires schema version 6+"));
    }
    if str_field(map, "op") != Some("fabricate") {
        return Err(err("expected opcode `fabricate`"));
    }
    if !targets.is_empty() {
        return Err(err("fabricate does not accept announced targets"));
    }
    require_exact_keys(map, &["op", "amount"], "fabricate")?;

    let amount_u64 = map
        .get("amount")
        .and_then(Value::as_u64)
        .ok_or_else(|| err("fabricate `amount` must be a positive integer"))?;
    if amount_u64 == 0 || amount_u64 > u32::MAX as u64 {
        return Err(err("fabricate `amount` must be in 1..=u32::MAX"));
    }
    let amount = amount_u64 as u32;

    let ability = ctx
        .current_ability
        .ok_or_else(|| err("fabricate requires an active parent ability"))?;
    let parent_ability = ability.key.clone();
    let parent_path = ctx
        .instruction_path()
        .ok_or_else(|| err("fabricate instruction path exceeds supported bounds"))?;
    let token_path = parent_path
        .child(InstructionBranch::OptionBranch { index: 1 }, 0)
        .ok_or_else(|| err("fabricate nested Servo token path exceeds supported bounds"))?;

    // Matches `artifacts::derivative_address::derivative_id` byte-for-byte.
    let address = serde_json::json!({
        "kind": "native-nested-token-v4",
        "ability": parent_ability.as_str(),
        "path": &token_path,
    });
    let digest = compute_sha256_canonical(&address)?;
    let token_id = format!("token:v4:{digest}");

    let mut token = TokenDefinition {
        id: token_id.clone(),
        parent_card: ctx.record.oracle_id.clone(),
        parent_ability,
        instruction_path: Some(token_path),
        definition_sha256: String::new(),
        name: "Servo".to_string(),
        card_types: vec![CardType::Artifact, CardType::Creature],
        legendary: false,
        subtypes: vec!["Servo".to_string()],
        colors: Vec::new(),
        power: Some(1),
        toughness: Some(1),
        keywords: Vec::new(),
        abilities: Vec::new(),
    };
    if !token.validate_for_pack(ctx.schema_version) {
        return Err(err(
            "fabricate Servo token failed artifacts::token::validate_for_pack",
        ));
    }
    let mut payload = serde_json::to_value(&token)
        .map_err(|e| err(format!("cannot serialize fabricate Servo token: {e}")))?;
    if let Some(obj) = payload.as_object_mut() {
        obj.remove("definition_sha256");
    }
    token.definition_sha256 = compute_sha256_canonical(&payload)?;
    derivatives.push(token);

    Ok(Operation::ChooseOption {
        player: RecipientRef::Controller,
        options: vec![
            vec![Operation::AddSourceCounters {
                kind: CounterKind::PlusOnePlusOne,
                count: amount,
            }],
            vec![Operation::CreateToken {
                token: token_id,
                count: amount,
                recipient: None,
                tapped: false,
                attacking: false,
                cleanup: None,
            }],
        ],
        target: None,
    })
}

/// Lower strict source-bound `move_if_in_zone` shapes onto existing native
/// `Operation` variants (8/72 corpus occurrences):
/// - Sacrifice shape (5 cards): exact keys
///   `["op", "card", "from", "destination", "required_controller", "transition_kind"]`
///   with `card: "$source.zone_object"`, `from: "battlefield"`,
///   `destination: "graveyard"`, `required_controller: "$controller"`,
///   `transition_kind: "sacrifice"` -> [`Operation::SacrificeSource`].
/// - Exile shape (3 cards): exact keys
///   `["op", "card", "from", "destination"]`
///   with `card: "$source.zone_object"`, `from: "battlefield"`,
///   `destination: "exile"` -> [`Operation::MoveSourceToOwnerZone`].
///
/// All other shapes (event `$context.card` moves, haunt, death-exile,
/// card-specific version flags) fail closed explicitly.
pub(super) fn lower_move_if_in_zone(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("move_if_in_zone requires schema version 6+"));
    }
    if str_field(map, "op") != Some("move_if_in_zone") {
        return Err(err("expected opcode `move_if_in_zone`"));
    }
    if !targets.is_empty() {
        return Err(err(
            "source-bound move_if_in_zone does not accept announced targets",
        ));
    }

    // Shape A: controlled self-sacrifice from battlefield to graveyard (5 cards).
    if map.len() == 6 {
        require_exact_keys(
            map,
            &[
                "op",
                "card",
                "from",
                "destination",
                "required_controller",
                "transition_kind",
            ],
            "move_if_in_zone",
        )?;
        if str_field(map, "card") != Some("$source.zone_object")
            || str_field(map, "from") != Some("battlefield")
            || str_field(map, "destination") != Some("graveyard")
            || str_field(map, "required_controller") != Some("$controller")
            || str_field(map, "transition_kind") != Some("sacrifice")
        {
            return Err(err(
                "move_if_in_zone 6-key sacrifice shape requires $source.zone_object battlefield->graveyard, required_controller=$controller, transition_kind=sacrifice",
            ));
        }
        return Ok(Operation::SacrificeSource);
    }

    // Shape B: self-exile from battlefield to owner's exile (3 cards).
    if map.len() == 4 {
        require_exact_keys(
            map,
            &["op", "card", "from", "destination"],
            "move_if_in_zone",
        )?;
        if str_field(map, "card") != Some("$source.zone_object")
            || str_field(map, "from") != Some("battlefield")
            || str_field(map, "destination") != Some("exile")
        {
            return Err(err(
                "move_if_in_zone 4-key shape only admits $source.zone_object battlefield->exile (Operation::MoveSourceToOwnerZone)",
            ));
        }
        return Ok(Operation::MoveSourceToOwnerZone {
            destination: Zone::Exile,
            position: None,
        });
    }

    // Shape C: event-carried library move v1/v2 -> Operation::MoveEventCardToOwnerZone (library).
    if map.contains_key("event_library_move_version") {
        let ver = map
            .get("event_library_move_version")
            .and_then(Value::as_u64)
            .ok_or_else(|| {
                err("move_if_in_zone `event_library_move_version` must be an integer (1 or 2)")
            })?;
        match ver {
            1 => require_exact_keys(
                map,
                &[
                    "op",
                    "event_library_move_version",
                    "card",
                    "from",
                    "expected_zone_change_counter",
                    "owner",
                    "destination",
                    "position",
                    "shuffle",
                ],
                "move_if_in_zone",
            )?,
            2 => require_exact_keys(
                map,
                &[
                    "op",
                    "event_library_move_version",
                    "card",
                    "from",
                    "expected_zone_change_counter",
                    "owner",
                    "destination",
                    "position",
                    "shuffle",
                    "composition",
                    "components",
                ],
                "move_if_in_zone",
            )?,
            other => {
                return Err(err(format!(
                    "move_if_in_zone unsupported `event_library_move_version`: {other}"
                )));
            }
        }
        if str_field(map, "card") != Some("$context.card")
            || str_field(map, "from") != Some("$context.to")
            || str_field(map, "expected_zone_change_counter")
                != Some("$context.card_zone_change_counter")
            || str_field(map, "owner") != Some("$context.owner")
            || str_field(map, "destination") != Some("library")
        {
            return Err(err(
                "move_if_in_zone event_library_move requires the original departure role bindings",
            ));
        }
        if ver == 2
            && (str_field(map, "composition") != Some("$context.composition")
                || str_field(map, "components") != Some("$context.event_library_components"))
        {
            return Err(err(
                "move_if_in_zone event_library_move v2 requires composition=`$context.composition` and components=`$context.event_library_components`",
            ));
        }
        let shuffle = map
            .get("shuffle")
            .and_then(Value::as_bool)
            .ok_or_else(|| err("move_if_in_zone `shuffle` must be a boolean"))?;
        let position = match (shuffle, map.get("position")) {
            (true, Some(Value::String(s))) if s == "top" => LibraryPosition::Shuffle,
            (false, Some(Value::String(s))) if s == "top" => LibraryPosition::Top,
            (false, Some(Value::String(s))) if s == "bottom" => LibraryPosition::Bottom,
            (false, Some(Value::Number(n))) => match n.as_u64() {
                Some(ord @ 2..=5) => LibraryPosition::FromTop(ord as usize),
                _ => {
                    return Err(err(
                        "move_if_in_zone event_library_move ordinal `position` must be integer 2..=5",
                    ));
                }
            },
            _ => {
                return Err(err(
                    "move_if_in_zone event_library_move requires valid (position, shuffle) combination",
                ));
            }
        };
        let op = Operation::MoveEventCardToOwnerZone {
            destination: Zone::Library,
            position: Some(position),
            require_zone_change_counter: true,
        };
        op.validate().map_err(|e| err(e.to_string()))?;
        return Ok(op);
    }

    // Shape D: event-carried hand return v1 -> Operation::MoveEventCardToOwnerZone (hand).
    if map.contains_key("event_hand_return_version") {
        require_exact_keys(
            map,
            &[
                "op",
                "event_hand_return_version",
                "card",
                "from",
                "owner",
                "expected_zone_change_counter",
                "destination",
                "composition",
                "components",
            ],
            "move_if_in_zone",
        )?;
        if map
            .get("event_hand_return_version")
            .and_then(Value::as_u64)
            != Some(1)
        {
            return Err(err(
                "move_if_in_zone `event_hand_return_version` must be integer 1",
            ));
        }
        if str_field(map, "card") != Some("$context.card")
            || str_field(map, "from") != Some("$context.to")
            || str_field(map, "owner") != Some("$context.owner")
            || str_field(map, "expected_zone_change_counter")
                != Some("$context.card_zone_change_counter")
            || str_field(map, "destination") != Some("hand")
            || str_field(map, "composition") != Some("$context.composition")
            || str_field(map, "components") != Some("$context.event_library_components")
        {
            return Err(err(
                "move_if_in_zone event_hand_return requires the original departure role bindings",
            ));
        }
        let op = Operation::MoveEventCardToOwnerZone {
            destination: Zone::Hand,
            position: None,
            require_zone_change_counter: true,
        };
        op.validate().map_err(|e| err(e.to_string()))?;
        return Ok(op);
    }

    // Shape E: death arrival exile v1 -> Operation::ExileDeathArrivals.
    if map.contains_key("death_exile_version") {
        require_exact_keys(
            map,
            &["op", "death_exile_version", "death_exile_arrivals"],
            "move_if_in_zone",
        )?;
        if map.get("death_exile_version").and_then(Value::as_u64) != Some(1) {
            return Err(err(
                "move_if_in_zone `death_exile_version` must be integer 1",
            ));
        }
        if str_field(map, "death_exile_arrivals") != Some("$context.death_exile_arrivals") {
            return Err(err(
                "move_if_in_zone `death_exile_arrivals` must be `$context.death_exile_arrivals`",
            ));
        }
        let op = Operation::ExileDeathArrivals;
        op.validate().map_err(|e| err(e.to_string()))?;
        return Ok(op);
    }

    // Shape F: discarded card exile for play v1/v2 -> Operation::ExileDiscardedCardForPlay.
    if map.contains_key("discarded_card_play_version") {
        require_exact_keys(
            map,
            &[
                "op",
                "discarded_card_play_version",
                "card",
                "discard_destination",
                "discard_zone_change_counter",
                "discard_owner",
                "discarded_card_madness_arrival",
                "from",
                "destination",
            ],
            "move_if_in_zone",
        )?;
        let duration = match map
            .get("discarded_card_play_version")
            .and_then(Value::as_u64)
        {
            Some(1) => ImpulseDuration::ThisTurn,
            Some(2) => ImpulseDuration::UntilEndOfNextTurn,
            other => {
                return Err(err(format!(
                    "move_if_in_zone unsupported `discarded_card_play_version`: {other:?}"
                )));
            }
        };
        if str_field(map, "card") != Some("$context.card")
            || str_field(map, "discard_destination") != Some("$context.to")
            || str_field(map, "discard_zone_change_counter")
                != Some("$context.card_zone_change_counter")
            || str_field(map, "discard_owner") != Some("$context.owner")
            || str_field(map, "discarded_card_madness_arrival")
                != Some("$context.discarded_card_madness_arrival")
            || str_field(map, "from") != Some("graveyard")
            || str_field(map, "destination") != Some("exile")
        {
            return Err(err(
                "move_if_in_zone discarded_card_play requires the exact committed discard role bindings",
            ));
        }
        let op = Operation::ExileDiscardedCardForPlay { duration };
        op.validate().map_err(|e| err(e.to_string()))?;
        return Ok(op);
    }

    Err(err(
        "move_if_in_zone shape requires an unrepresented context/zone-change Operation variant",
    ))
}

/// Validate CR 702.99a `encode_cipher` (`schema_version >= 6`, exact key `["op"]`,
/// no announced targets) matching `w8_inst_control_ext::parse_encode_cipher_v6`,
/// then fail closed until `Operation::EncodeCipher` exists in `artifacts/instruction.rs`.
pub(super) fn lower_encode_cipher(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("encode_cipher requires schema version 6+"));
    }
    if str_field(map, "op") != Some("encode_cipher") {
        return Err(err("expected opcode `encode_cipher`"));
    }
    if !targets.is_empty() {
        return Err(err("encode_cipher does not accept announced targets"));
    }
    require_exact_keys(map, &["op"], "encode_cipher")?;
    let gap = W7_MISC_TAIL_GAP_REPORT
        .iter()
        .find(|g| g.opcode == "encode_cipher")
        .expect("encode_cipher gap entry present");
    Err(err(format!(
        "unsupported w7_inst_misc_tail opcode `encode_cipher` (packet[{}], dist={}, solo={}, ex={}): {}",
        gap.packet_index, gap.dist, gap.solo, gap.example, gap.blocker
    )))
}

/// Fail closed with an explicit ranked-gap diagnostic for the remaining 12
/// unrepresented opcodes in `w7_inst_misc_tail.json`.
pub(super) fn lower_inst_misc_tail_fail_closed(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let op = str_field(map, "op").unwrap_or("<missing>");
    if op == "encode_cipher" {
        return lower_encode_cipher(ctx, map, targets, derivatives);
    }
    if let Some(gap) = W7_MISC_TAIL_GAP_REPORT.iter().find(|g| g.opcode == op) {
        return Err(err(format!(
            "unsupported w7_inst_misc_tail opcode `{op}` (packet[{}], dist={}, solo={}, ex={}): {}",
            gap.packet_index, gap.dist, gap.solo, gap.example, gap.blocker
        )));
    }
    Err(err(format!("unsupported w7_inst_misc_tail opcode `{op}`")))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    fn make_ctx_data(effects: Vec<Value>) -> (CardRecord, CardProgram) {
        let ability = AbilityIR {
            key: "card-w7:resolve:front:n1".to_string(),
            ability_id: "card-w7:resolve:front:n1".to_string(),
            face_id: Some("front".to_string()),
            event: "resolve".to_string(),
            active_zone: "stack".to_string(),
            destination: Some("graveyard".to_string()),
            trust_level: "trusted".to_string(),
            coverage: vec!["generated_oracle_ir".to_string()],
            effects,
            provenance: json!({ "face_id": "front" }),
            ..Default::default()
        };
        let record = CardRecord {
            oracle_id: "card-w7".to_string(),
            name: "Test W7 Card".to_string(),
            layout: "normal".to_string(),
            type_line: "Creature — Artificer".to_string(),
            mana_cost: Some("{2}{W}{W}".to_string()),
            commander_legal: true,
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "card-w7".to_string(),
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

    fn as_map(val: &Value) -> &Map<String, Value> {
        val.as_object().expect("test payload must be object")
    }

    #[test]
    fn fabricate_lowers_choose_option_and_servo_token_and_rejects_adjacent() {
        let payload = json!({ "op": "fabricate", "amount": 2 });
        let (rec, prog) = make_ctx_data(vec![payload.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        let op = lower_fabricate(&ctx, as_map(&payload), &[], &mut derivs).unwrap();
        assert_eq!(derivs.len(), 1);
        let token = &derivs[0];
        assert_eq!(token.name, "Servo");
        assert_eq!(
            token.card_types,
            vec![CardType::Artifact, CardType::Creature]
        );
        assert_eq!(token.subtypes, vec!["Servo".to_string()]);
        assert!(token.colors.is_empty());
        assert_eq!(token.power, Some(1));
        assert_eq!(token.toughness, Some(1));
        assert!(token.id.starts_with("token:v4:"));
        assert_eq!(token.definition_sha256.len(), 64);

        assert_eq!(
            op,
            Operation::ChooseOption {
                player: RecipientRef::Controller,
                options: vec![
                    vec![Operation::AddSourceCounters {
                        kind: CounterKind::PlusOnePlusOne,
                        count: 2,
                    }],
                    vec![Operation::CreateToken {
                        token: token.id.clone(),
                        count: 2,
                        recipient: None,
                        tapped: false,
                        attacking: false,
                        cleanup: None,
                    }],
                ],
                target: None,
            }
        );

        // Zero amount rejected.
        let zero = json!({ "op": "fabricate", "amount": 0 });
        assert!(lower_fabricate(&ctx, as_map(&zero), &[], &mut derivs).is_err());

        // Negative / non-integer amount rejected.
        let neg = json!({ "op": "fabricate", "amount": -1 });
        assert!(lower_fabricate(&ctx, as_map(&neg), &[], &mut derivs).is_err());
        let dyn_amt = json!({ "op": "fabricate", "amount": { "kind": "scalar" } });
        assert!(lower_fabricate(&ctx, as_map(&dyn_amt), &[], &mut derivs).is_err());

        // Extra field rejected.
        let extra = json!({ "op": "fabricate", "amount": 1, "extra": true });
        assert!(lower_fabricate(&ctx, as_map(&extra), &[], &mut derivs).is_err());

        // Targets rejected.
        assert!(
            lower_fabricate(
                &ctx,
                as_map(&payload),
                &[TargetRequirement::Player],
                &mut derivs
            )
            .is_err()
        );

        // Schema < 6 rejected.
        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        assert!(lower_fabricate(&ctx_v5, as_map(&payload), &[], &mut derivs).is_err());
    }

    #[test]
    fn move_if_in_zone_lowers_sacrifice_and_exile_and_rejects_adjacent() {
        let sac_payload = json!({
            "op": "move_if_in_zone",
            "card": "$source.zone_object",
            "from": "battlefield",
            "destination": "graveyard",
            "required_controller": "$controller",
            "transition_kind": "sacrifice"
        });
        let exile_payload = json!({
            "op": "move_if_in_zone",
            "card": "$source.zone_object",
            "from": "battlefield",
            "destination": "exile"
        });
        let (rec, prog) = make_ctx_data(vec![sac_payload.clone(), exile_payload.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        assert_eq!(
            lower_move_if_in_zone(&ctx, as_map(&sac_payload), &[], &mut derivs).unwrap(),
            Operation::SacrificeSource
        );
        assert_eq!(
            lower_move_if_in_zone(&ctx, as_map(&exile_payload), &[], &mut derivs).unwrap(),
            Operation::MoveSourceToOwnerZone {
                destination: Zone::Exile,
                position: None,
            }
        );

        // Reject wrong transition_kind.
        let bad_kind = json!({
            "op": "move_if_in_zone",
            "card": "$source.zone_object",
            "from": "battlefield",
            "destination": "graveyard",
            "required_controller": "$controller",
            "transition_kind": "destroy"
        });
        assert!(lower_move_if_in_zone(&ctx, as_map(&bad_kind), &[], &mut derivs).is_err());

        // Reject non-source 4-key exile.
        let bad_card = json!({
            "op": "move_if_in_zone",
            "card": "$target.0",
            "from": "battlefield",
            "destination": "exile"
        });
        assert!(lower_move_if_in_zone(&ctx, as_map(&bad_card), &[], &mut derivs).is_err());

        // Reject 4-key graveyard (not exile).
        let bad_dest = json!({
            "op": "move_if_in_zone",
            "card": "$source.zone_object",
            "from": "battlefield",
            "destination": "graveyard"
        });
        assert!(lower_move_if_in_zone(&ctx, as_map(&bad_dest), &[], &mut derivs).is_err());

        // Reject context-card library move with incomplete fields.
        let ctx_move = json!({
            "op": "move_if_in_zone",
            "card": "$context.card",
            "from": "$context.to",
            "destination": "library",
            "event_library_move_version": 1
        });
        assert!(lower_move_if_in_zone(&ctx, as_map(&ctx_move), &[], &mut derivs).is_err());

        // Event library move v1 (shuffle) and v2 (bottom / ordinal).
        let lib_shuffle = json!({
            "op": "move_if_in_zone",
            "event_library_move_version": 1,
            "card": "$context.card",
            "from": "$context.to",
            "expected_zone_change_counter": "$context.card_zone_change_counter",
            "owner": "$context.owner",
            "destination": "library",
            "position": "top",
            "shuffle": true
        });
        assert_eq!(
            lower_move_if_in_zone(&ctx, as_map(&lib_shuffle), &[], &mut derivs).unwrap(),
            Operation::MoveEventCardToOwnerZone {
                destination: Zone::Library,
                position: Some(LibraryPosition::Shuffle),
                require_zone_change_counter: true,
            }
        );

        let lib_v2_ord = json!({
            "op": "move_if_in_zone",
            "event_library_move_version": 2,
            "card": "$context.card",
            "from": "$context.to",
            "expected_zone_change_counter": "$context.card_zone_change_counter",
            "owner": "$context.owner",
            "destination": "library",
            "position": 3,
            "shuffle": false,
            "composition": "$context.composition",
            "components": "$context.event_library_components"
        });
        assert_eq!(
            lower_move_if_in_zone(&ctx, as_map(&lib_v2_ord), &[], &mut derivs).unwrap(),
            Operation::MoveEventCardToOwnerZone {
                destination: Zone::Library,
                position: Some(LibraryPosition::FromTop(3)),
                require_zone_change_counter: true,
            }
        );

        let bad_shuffle = json!({
            "op": "move_if_in_zone",
            "event_library_move_version": 1,
            "card": "$context.card",
            "from": "$context.to",
            "expected_zone_change_counter": "$context.card_zone_change_counter",
            "owner": "$context.owner",
            "destination": "library",
            "position": "bottom",
            "shuffle": true
        });
        assert!(lower_move_if_in_zone(&ctx, as_map(&bad_shuffle), &[], &mut derivs).is_err());

        // Event hand return v1.
        let hand_ret = json!({
            "op": "move_if_in_zone",
            "event_hand_return_version": 1,
            "card": "$context.card",
            "from": "$context.to",
            "owner": "$context.owner",
            "expected_zone_change_counter": "$context.card_zone_change_counter",
            "destination": "hand",
            "composition": "$context.composition",
            "components": "$context.event_library_components"
        });
        assert_eq!(
            lower_move_if_in_zone(&ctx, as_map(&hand_ret), &[], &mut derivs).unwrap(),
            Operation::MoveEventCardToOwnerZone {
                destination: Zone::Hand,
                position: None,
                require_zone_change_counter: true,
            }
        );

        // Death exile arrivals v1.
        let death_exile = json!({
            "op": "move_if_in_zone",
            "death_exile_version": 1,
            "death_exile_arrivals": "$context.death_exile_arrivals"
        });
        assert_eq!(
            lower_move_if_in_zone(&ctx, as_map(&death_exile), &[], &mut derivs).unwrap(),
            Operation::ExileDeathArrivals
        );

        // Discarded card play v1 (ThisTurn) and v2 (UntilEndOfNextTurn).
        let discard_v1 = json!({
            "op": "move_if_in_zone",
            "discarded_card_play_version": 1,
            "card": "$context.card",
            "discard_destination": "$context.to",
            "discard_zone_change_counter": "$context.card_zone_change_counter",
            "discard_owner": "$context.owner",
            "discarded_card_madness_arrival": "$context.discarded_card_madness_arrival",
            "from": "graveyard",
            "destination": "exile"
        });
        assert_eq!(
            lower_move_if_in_zone(&ctx, as_map(&discard_v1), &[], &mut derivs).unwrap(),
            Operation::ExileDiscardedCardForPlay {
                duration: ImpulseDuration::ThisTurn,
            }
        );

        let discard_v2 = json!({
            "op": "move_if_in_zone",
            "discarded_card_play_version": 2,
            "card": "$context.card",
            "discard_destination": "$context.to",
            "discard_zone_change_counter": "$context.card_zone_change_counter",
            "discard_owner": "$context.owner",
            "discarded_card_madness_arrival": "$context.discarded_card_madness_arrival",
            "from": "graveyard",
            "destination": "exile"
        });
        assert_eq!(
            lower_move_if_in_zone(&ctx, as_map(&discard_v2), &[], &mut derivs).unwrap(),
            Operation::ExileDiscardedCardForPlay {
                duration: ImpulseDuration::UntilEndOfNextTurn,
            }
        );

        // Reject unsupported discarded_card_play_version.
        let bad_discard_v3 = json!({
            "op": "move_if_in_zone",
            "discarded_card_play_version": 3,
            "card": "$context.card",
            "discard_destination": "$context.to",
            "discard_zone_change_counter": "$context.card_zone_change_counter",
            "discard_owner": "$context.owner",
            "discarded_card_madness_arrival": "$context.discarded_card_madness_arrival",
            "from": "graveyard",
            "destination": "exile"
        });
        assert!(lower_move_if_in_zone(&ctx, as_map(&bad_discard_v3), &[], &mut derivs).is_err());

        // Reject targets.
        assert!(
            lower_move_if_in_zone(
                &ctx,
                as_map(&sac_payload),
                &[TargetRequirement::Player],
                &mut derivs
            )
            .is_err()
        );
    }

    #[test]
    fn fail_closed_reports_known_missing_opcodes() {
        let payload = json!({ "op": "connive" });
        let (rec, prog) = make_ctx_data(vec![payload.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        let error =
            lower_inst_misc_tail_fail_closed(&ctx, as_map(&payload), &[], &mut derivs).unwrap_err();
        assert!(error.message.contains("connive"));
        assert!(error.message.contains("Operation::Connive"));
    }

    #[test]
    fn encode_cipher_validates_v6_exact_keys_and_fails_closed() {
        let payload = json!({ "op": "encode_cipher" });
        let (rec, prog) = make_ctx_data(vec![payload.clone()]);
        let base = LoweringContext::new(&rec, &prog, 6);
        let ctx = base
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let mut derivs = Vec::new();

        let err_v6 =
            lower_inst_misc_tail_fail_closed(&ctx, as_map(&payload), &[], &mut derivs).unwrap_err();
        assert!(err_v6.message.contains("encode_cipher"));
        assert!(err_v6.message.contains("Operation::EncodeCipher"));

        let extra = json!({ "op": "encode_cipher", "extra": 1 });
        let err_extra = lower_encode_cipher(&ctx, as_map(&extra), &[], &mut derivs).unwrap_err();
        assert!(err_extra.message.contains("extra"));

        let err_targets = lower_encode_cipher(
            &ctx,
            as_map(&payload),
            &[TargetRequirement::Player],
            &mut derivs,
        )
        .unwrap_err();
        assert!(err_targets.message.contains("targets"));

        let base_v5 = LoweringContext::new(&rec, &prog, 5);
        let ctx_v5 = base_v5
            .for_ability(&prog.abilities[0])
            .unwrap()
            .for_instruction(0);
        let err_v5 = lower_encode_cipher(&ctx_v5, as_map(&payload), &[], &mut derivs).unwrap_err();
        assert!(err_v5.message.contains("schema version 6+"));
    }
}
