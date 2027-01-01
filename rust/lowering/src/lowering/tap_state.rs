//! Lower plain closed 4-key `set_public_tap_state` effect nodes into
//! `Operation::SetPublicTapState`.
//!
//! Admits only `{"op": "set_public_tap_state", "source": "$source", "set": {...}, "tapped": bool}`
//! under schema-v6+, where `set` has exact keys
//! `("controller_relation", "exclude_source", "query", "target_controller")`.
//! Extra-combat riders (`extra_combat_after_untap`) and versioned snapshot/duration/mana riders
//! fail closed.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::TokenDefinition;
use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::{
    ExtraCombatPhaseMode, ExtraCombatPlan, ExtraCombatRider, ExtraCombatUntapScope, Operation,
};
use _np_rules_native::game::artifacts::object_predicate::ControllerRelation;
use _np_rules_native::game::state::Zone;

use super::context::{LoweringContext, LoweringResult, err};
use super::predicates::lower_object_predicate_ext;

const EFFECT_KEYS: &[&str] = &["op", "source", "set", "tapped"];
const SET_KEYS: &[&str] = &[
    "controller_relation",
    "exclude_source",
    "query",
    "target_controller",
];

fn require_exact_keys(
    map: &Map<String, Value>,
    expected: &[&str],
    label: &str,
) -> LoweringResult<()> {
    for key in map.keys() {
        if !expected.contains(&key.as_str()) {
            return Err(err(format!("unexpected key {key:?} in {label}")));
        }
    }
    for key in expected {
        if !map.contains_key(*key) {
            return Err(err(format!("missing required key {key:?} in {label}")));
        }
    }
    Ok(())
}

fn req_bool(map: &Map<String, Value>, key: &str, label: &str) -> LoweringResult<bool> {
    map.get(key)
        .and_then(Value::as_bool)
        .ok_or_else(|| err(format!("{label}.{key} must be a boolean")))
}

fn req_str<'a>(map: &'a Map<String, Value>, key: &str, label: &str) -> LoweringResult<&'a str> {
    map.get(key)
        .and_then(Value::as_str)
        .ok_or_else(|| err(format!("{label}.{key} must be a string")))
}

fn lower_extra_combat_after_untap(
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    require_exact_keys(
        map,
        &["op", "tapped", "extra_combat_after_untap"],
        "set_public_tap_state(extra_combat_after_untap)",
    )?;
    if req_str(map, "op", "set_public_tap_state")? != "set_public_tap_state" {
        return Err(err("set_public_tap_state op mismatch"));
    }
    if req_bool(map, "tapped", "set_public_tap_state")? {
        return Err(err(
            "set_public_tap_state with extra_combat_after_untap requires tapped: false",
        ));
    }
    if !targets.is_empty() {
        return Err(err(
            "set_public_tap_state with extra_combat_after_untap requires empty targets",
        ));
    }
    let followup = map
        .get("extra_combat_after_untap")
        .and_then(Value::as_object)
        .ok_or_else(|| err("extra_combat_after_untap must be an object"))?;
    let schema_version = followup
        .get("schema_version")
        .and_then(Value::as_u64)
        .ok_or_else(|| err("extra_combat_after_untap.schema_version must be an integer"))?;

    let require_true_flag = |field: &str| -> LoweringResult<()> {
        require_exact_keys(
            followup,
            &["schema_version", field],
            "extra_combat_after_untap",
        )?;
        if !req_bool(followup, field, "extra_combat_after_untap")? {
            return Err(err(format!("extra_combat_after_untap.{field} must be true")));
        }
        Ok(())
    };

    let plan = match schema_version {
        1 => {
            require_true_flag("controlled_creatures")?;
            ExtraCombatPlan {
                untap: ExtraCombatUntapScope::ControlledCreatures,
                phase_mode: ExtraCombatPhaseMode::OneCombatAfterCurrent,
                rider: ExtraCombatRider::None,
            }
        }
        2 => {
            require_exact_keys(
                followup,
                &["schema_version", "exclude_source_card"],
                "extra_combat_after_untap",
            )?;
            if req_str(followup, "exclude_source_card", "extra_combat_after_untap")?
                != "$source.zone_object"
            {
                return Err(err(
                    "extra_combat_after_untap.exclude_source_card must be \"$source.zone_object\"",
                ));
            }
            ExtraCombatPlan {
                untap: ExtraCombatUntapScope::ControlledCreaturesExcludingSource,
                phase_mode: ExtraCombatPhaseMode::OneCombatAfterCurrent,
                rider: ExtraCombatRider::None,
            }
        }
        3 => {
            require_true_flag("own_combat_only")?;
            ExtraCombatPlan {
                untap: ExtraCombatUntapScope::ControlledCreatures,
                phase_mode: ExtraCombatPhaseMode::OneCombatAfterCurrentOwnTurn,
                rider: ExtraCombatRider::None,
            }
        }
        5 => {
            require_true_flag("controlled_creatures_main_pair")?;
            ExtraCombatPlan {
                untap: ExtraCombatUntapScope::ControlledCreatures,
                phase_mode: ExtraCombatPhaseMode::CombatAndMainAfterMain,
                rider: ExtraCombatRider::None,
            }
        }
        7 => {
            require_true_flag("attacking_creatures_with_keywords")?;
            ExtraCombatPlan {
                untap: ExtraCombatUntapScope::AttackingCreatures,
                phase_mode: ExtraCombatPhaseMode::OneCombatAfterCurrent,
                rider: ExtraCombatRider::GrantTrampleLifelinkHasteUntilEndOfTurn,
            }
        }
        9 => {
            require_true_flag("first_combat_attacking_creatures_first_strike")?;
            ExtraCombatPlan {
                untap: ExtraCombatUntapScope::AttackingCreatures,
                phase_mode: ExtraCombatPhaseMode::OneCombatAfterFirstOwnCombat,
                rider: ExtraCombatRider::GrantFirstStrikeUntilEndOfTurn,
            }
        }
        10 => {
            require_true_flag("power_damage_controlled_untap_and_first_own_combat")?;
            ExtraCombatPlan {
                untap: ExtraCombatUntapScope::ControlledCreatures,
                phase_mode: ExtraCombatPhaseMode::OneCombatAfterFirstOwnCombat,
                rider: ExtraCombatRider::None,
            }
        }
        11 => {
            require_exact_keys(
                followup,
                &["schema_version", "controlled_samurai", "source_card"],
                "extra_combat_after_untap",
            )?;
            if !req_bool(followup, "controlled_samurai", "extra_combat_after_untap")? {
                return Err(err(
                    "extra_combat_after_untap.controlled_samurai must be true",
                ));
            }
            if req_str(followup, "source_card", "extra_combat_after_untap")?
                != "$source.zone_object"
            {
                return Err(err(
                    "extra_combat_after_untap.source_card must be \"$source.zone_object\"",
                ));
            }
            ExtraCombatPlan {
                untap: ExtraCombatUntapScope::SourceAndControlledSamurai,
                phase_mode: ExtraCombatPhaseMode::OneCombatAfterCurrent,
                rider: ExtraCombatRider::None,
            }
        }
        12 => {
            require_true_flag("first_combat_equipped_all_attackers")?;
            ExtraCombatPlan {
                untap: ExtraCombatUntapScope::AttackingCreatures,
                phase_mode: ExtraCombatPhaseMode::OneCombatAfterFirstOwnCombat,
                rider: ExtraCombatRider::None,
            }
        }
        14 => {
            require_true_flag("goad_attackers")?;
            ExtraCombatPlan {
                untap: ExtraCombatUntapScope::AttackingCreatures,
                phase_mode: ExtraCombatPhaseMode::OneCombatAfterCurrent,
                rider: ExtraCombatRider::GoadAttackingCreatures,
            }
        }
        15 => {
            require_true_flag("controlled_keywords_main_pair")?;
            ExtraCombatPlan {
                untap: ExtraCombatUntapScope::None,
                phase_mode: ExtraCombatPhaseMode::CombatAndMainAfterOwnMain,
                rider: ExtraCombatRider::GrantFirstStrikeVigilanceUntilEndOfTurn,
            }
        }
        other => {
            return Err(err(format!(
                "set_public_tap_state extra_combat_after_untap schema_version {other} is not supported"
            )));
        }
    };
    Ok(Operation::ScheduleExtraCombat { plan })
}

/// Lower closed `untap` `extra_combat_after_untap` riders (schema-v8: Genji Glove)
/// into `Operation::ScheduleExtraCombat`.
pub(crate) fn lower_untap_extra_combat_after_untap(
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    use crate::lowering::attachments::source_source_attachment::{
        AttachmentRelation, AttachmentRequiredCardType, parse_source_attachment_ref,
    };

    require_exact_keys(
        map,
        &["op", "extra_combat_after_untap"],
        "untap(extra_combat_after_untap)",
    )?;
    if req_str(map, "op", "untap")? != "untap" {
        return Err(err("untap op mismatch"));
    }
    if !targets.is_empty() {
        return Err(err(
            "untap with extra_combat_after_untap requires empty targets",
        ));
    }
    let followup = map
        .get("extra_combat_after_untap")
        .and_then(Value::as_object)
        .ok_or_else(|| err("extra_combat_after_untap must be an object"))?;
    let schema_version = followup
        .get("schema_version")
        .and_then(Value::as_u64)
        .ok_or_else(|| err("extra_combat_after_untap.schema_version must be an integer"))?;

    match schema_version {
        8 => {
            require_exact_keys(
                followup,
                &["schema_version", "first_combat_equipped_attacker"],
                "extra_combat_after_untap",
            )?;
            let attached =
                parse_source_attachment_ref(&followup["first_combat_equipped_attacker"])?;
            if attached.envelope_version != 1
                || attached.relation != AttachmentRelation::EquippedObject
                || attached.required_card_type != AttachmentRequiredCardType::Creature
                || attached.required_color.is_some()
            {
                return Err(err(
                    "extra_combat_after_untap.first_combat_equipped_attacker must be a v1 equipped creature source_attachment",
                ));
            }
            Ok(Operation::ScheduleExtraCombat {
                plan: ExtraCombatPlan {
                    untap: ExtraCombatUntapScope::EquippedCreature,
                    phase_mode: ExtraCombatPhaseMode::OneCombatAfterFirstOwnCombat,
                    rider: ExtraCombatRider::None,
                },
            })
        }
        other => Err(err(format!(
            "untap extra_combat_after_untap schema_version {other} is not supported"
        ))),
    }
}

/// Lower a plain closed 4-key `set_public_tap_state` effect node into
/// `Operation::SetPublicTapState`.
pub(super) fn lower_set_public_tap_state(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("set_public_tap_state requires schema-v6"));
    }

    if map.contains_key("extra_combat_after_untap") {
        return lower_extra_combat_after_untap(map, targets);
    }
    for key in map.keys() {
        if key.ends_with("_version") || key == "while_source_remains_tapped" {
            return Err(err(format!(
                "set_public_tap_state rider {key:?} is not supported"
            )));
        }
    }
    require_exact_keys(map, EFFECT_KEYS, "set_public_tap_state")?;

    if req_str(map, "op", "set_public_tap_state")? != "set_public_tap_state" {
        return Err(err("set_public_tap_state op mismatch"));
    }
    if req_str(map, "source", "set_public_tap_state")? != "$source" {
        return Err(err("set_public_tap_state source must be \"$source\""));
    }
    let tapped = req_bool(map, "tapped", "set_public_tap_state")?;

    let set_map = map
        .get("set")
        .and_then(Value::as_object)
        .ok_or_else(|| err("set_public_tap_state.set must be an object"))?;
    require_exact_keys(set_map, SET_KEYS, "set_public_tap_state.set")?;

    let exclude_source = req_bool(set_map, "exclude_source", "set_public_tap_state.set")?;
    let relation = req_str(set_map, "controller_relation", "set_public_tap_state.set")?;
    let target_controller = set_map.get("target_controller").ok_or_else(|| {
        err("missing required key \"target_controller\" in set_public_tap_state.set")
    })?;

    let (controller, target_player) = match relation {
        "actor" => {
            if !target_controller.is_null() {
                return Err(err(
                    "set_public_tap_state controller_relation \"actor\" requires null target_controller",
                ));
            }
            if !targets.is_empty() {
                return Err(err(
                    "set_public_tap_state controller_relation \"actor\" requires empty targets",
                ));
            }
            (ControllerRelation::ContextController, None)
        }
        "opponents" => {
            if !target_controller.is_null() {
                return Err(err(
                    "set_public_tap_state controller_relation \"opponents\" requires null target_controller",
                ));
            }
            if !targets.is_empty() {
                return Err(err(
                    "set_public_tap_state controller_relation \"opponents\" requires empty targets",
                ));
            }
            (ControllerRelation::Opponent, None)
        }
        "any" => {
            if !target_controller.is_null() {
                return Err(err(
                    "set_public_tap_state controller_relation \"any\" requires null target_controller",
                ));
            }
            if !targets.is_empty() {
                return Err(err(
                    "set_public_tap_state controller_relation \"any\" requires empty targets",
                ));
            }
            (ControllerRelation::Any, None)
        }
        "target_player" => {
            if target_controller.as_str() != Some("$target.0") {
                return Err(err(
                    "set_public_tap_state controller_relation \"target_player\" requires target_controller \"$target.0\"",
                ));
            }
            if !matches!(
                targets,
                [TargetRequirement::Player | TargetRequirement::OpponentPlayer]
            ) {
                return Err(err(
                    "set_public_tap_state controller_relation \"target_player\" requires exactly one Player or OpponentPlayer target",
                ));
            }
            (ControllerRelation::Any, Some(0))
        }
        other => {
            return Err(err(format!(
                "unsupported set_public_tap_state controller_relation {other:?}"
            )));
        }
    };

    let query_val = set_map
        .get("query")
        .ok_or_else(|| err("missing required key \"query\" in set_public_tap_state.set"))?;
    let query_map = query_val
        .as_object()
        .ok_or_else(|| err("set_public_tap_state.set.query must be an object"))?;

    let is_battlefield_only = query_map
        .get("zones")
        .and_then(Value::as_array)
        .is_some_and(|zones| zones.len() == 1 && zones[0].as_str() == Some("battlefield"));
    if !is_battlefield_only {
        return Err(err(
            "set_public_tap_state.set.query.zones must be [\"battlefield\"]",
        ));
    }
    if let Some(flag) = query_map.get("include_phased_out") {
        if flag.as_bool() != Some(false) {
            return Err(err(
                "set_public_tap_state.set.query.include_phased_out must be false",
            ));
        }
    }

    let predicate = lower_object_predicate_ext(
        query_val,
        Some(&[Zone::Battlefield]),
        Some(controller),
        Some(exclude_source),
        ctx.schema_version,
        true,
        true,
        true,
    )?;
    if predicate.zones != [Zone::Battlefield] || predicate.include_phased_out {
        return Err(err(
            "set_public_tap_state query must target non-phased-out battlefield permanents",
        ));
    }

    Ok(Operation::SetPublicTapState {
        predicate,
        tapped,
        exclude_source,
        target_player,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::{CardProgram, CardRecord};
    use _np_rules_native::game::artifacts::CardType;
    use serde_json::json;

    fn make_record() -> (CardRecord, CardProgram) {
        (
            CardRecord {
                oracle_id: "oracle-1".into(),
                ..CardRecord::default()
            },
            CardProgram::default(),
        )
    }

    fn lower(
        schema_version: u16,
        value: Value,
        targets: &[TargetRequirement],
    ) -> LoweringResult<Operation> {
        let (record, program) = make_record();
        let ctx = LoweringContext::new(&record, &program, schema_version);
        let map = value.as_object().expect("effect must be an object");
        let mut derivatives = Vec::new();
        lower_set_public_tap_state(&ctx, map, targets, &mut derivatives)
    }

    fn plain_effect(
        relation: &str,
        exclude_source: bool,
        target_controller: Value,
        types_all: &[&str],
        tapped: bool,
    ) -> Value {
        json!({
            "op": "set_public_tap_state",
            "source": "$source",
            "tapped": tapped,
            "set": {
                "controller_relation": relation,
                "exclude_source": exclude_source,
                "target_controller": target_controller,
                "query": {
                    "zones": ["battlefield"],
                    "include_phased_out": false,
                    "types_all": types_all,
                }
            }
        })
    }

    #[test]
    fn lowers_actor_untap_lands() {
        let op = lower(
            6,
            plain_effect("actor", false, Value::Null, &["land"], false),
            &[],
        )
        .expect("actor untap lands should lower");
        match op {
            Operation::SetPublicTapState {
                predicate,
                tapped,
                exclude_source,
                target_player,
            } => {
                assert!(!tapped);
                assert!(!exclude_source);
                assert_eq!(target_player, None);
                assert_eq!(predicate.controller, ControllerRelation::ContextController);
                assert_eq!(predicate.zones, vec![Zone::Battlefield]);
                assert_eq!(predicate.types_all, vec![CardType::Land]);
                assert!(!predicate.exclude_source);
                assert!(!predicate.include_phased_out);
            }
            other => panic!("unexpected operation: {other:?}"),
        }
    }

    #[test]
    fn lowers_opponents_tap_creatures() {
        let op = lower(
            6,
            plain_effect("opponents", false, Value::Null, &["creature"], true),
            &[],
        )
        .expect("opponents tap creatures should lower");
        match op {
            Operation::SetPublicTapState {
                predicate,
                tapped,
                exclude_source,
                target_player,
            } => {
                assert!(tapped);
                assert!(!exclude_source);
                assert_eq!(target_player, None);
                assert_eq!(predicate.controller, ControllerRelation::Opponent);
                assert_eq!(predicate.types_all, vec![CardType::Creature]);
            }
            other => panic!("unexpected operation: {other:?}"),
        }
    }

    #[test]
    fn lowers_any_tap_creatures_exclude_source() {
        let op = lower(
            6,
            plain_effect("any", true, Value::Null, &["creature"], true),
            &[],
        )
        .expect("any tap creatures with exclude_source should lower");
        match op {
            Operation::SetPublicTapState {
                predicate,
                tapped,
                exclude_source,
                target_player,
            } => {
                assert!(tapped);
                assert!(exclude_source);
                assert_eq!(target_player, None);
                assert_eq!(predicate.controller, ControllerRelation::Any);
                assert!(predicate.exclude_source);
                assert_eq!(predicate.types_all, vec![CardType::Creature]);
            }
            other => panic!("unexpected operation: {other:?}"),
        }
    }

    #[test]
    fn lowers_target_player_tap_lands() {
        let op = lower(
            6,
            plain_effect("target_player", false, json!("$target.0"), &["land"], true),
            &[TargetRequirement::Player],
        )
        .expect("target_player tap lands should lower");
        match op {
            Operation::SetPublicTapState {
                predicate,
                tapped,
                exclude_source,
                target_player,
            } => {
                assert!(tapped);
                assert!(!exclude_source);
                assert_eq!(target_player, Some(0));
                assert_eq!(predicate.controller, ControllerRelation::Any);
                assert_eq!(predicate.types_all, vec![CardType::Land]);
            }
            other => panic!("unexpected operation: {other:?}"),
        }
    }

    #[test]
    fn lowers_target_opponent_tap_creatures() {
        let op = lower(
            6,
            plain_effect(
                "target_player",
                false,
                json!("$target.0"),
                &["creature"],
                true,
            ),
            &[TargetRequirement::OpponentPlayer],
        )
        .expect("target_player with OpponentPlayer target should lower");
        match op {
            Operation::SetPublicTapState {
                predicate,
                tapped,
                exclude_source,
                target_player,
            } => {
                assert!(tapped);
                assert!(!exclude_source);
                assert_eq!(target_player, Some(0));
                assert_eq!(predicate.controller, ControllerRelation::Any);
                assert_eq!(predicate.types_all, vec![CardType::Creature]);
            }
            other => panic!("unexpected operation: {other:?}"),
        }
    }

    #[test]
    fn rejects_schema_below_v6() {
        assert!(
            lower(
                5,
                plain_effect("actor", false, Value::Null, &["land"], false),
                &[]
            )
            .is_err()
        );
    }

    #[test]
    fn rejects_extra_combat_and_versioned_snapshot_riders() {
        let extra_combat = json!({
            "op": "set_public_tap_state",
            "tapped": false,
            "extra_combat_after_untap": true
        });
        assert!(lower(6, extra_combat, &[]).is_err());

        for rider in [
            "while_source_remains_tapped",
            "target_unspent_mana_version",
            "untargeted_controller_untap_snapshot_version",
            "target_opponent_nonland_untap_snapshot_version",
            "combat_player_land_tap_version",
            "target_player_creature_untap_snapshot_version",
            "defending_player_untap_set_version",
            "mana_tapped_player_land_tap_version",
            "enchanted_player_attack_untap_version",
        ] {
            let mut val = plain_effect("actor", false, Value::Null, &["land"], false);
            val.as_object_mut().unwrap().insert(rider.into(), json!(1));
            assert!(lower(6, val, &[]).is_err(), "should reject rider {rider}");
        }
    }


    #[test]
    fn lowers_closed_extra_combat_after_untap_variants() {
        let cases = [
            (
                1,
                "controlled_creatures",
                ExtraCombatUntapScope::ControlledCreatures,
                ExtraCombatPhaseMode::OneCombatAfterCurrent,
                ExtraCombatRider::None,
            ),
            (
                3,
                "own_combat_only",
                ExtraCombatUntapScope::ControlledCreatures,
                ExtraCombatPhaseMode::OneCombatAfterCurrentOwnTurn,
                ExtraCombatRider::None,
            ),
            (
                5,
                "controlled_creatures_main_pair",
                ExtraCombatUntapScope::ControlledCreatures,
                ExtraCombatPhaseMode::CombatAndMainAfterMain,
                ExtraCombatRider::None,
            ),
            (
                7,
                "attacking_creatures_with_keywords",
                ExtraCombatUntapScope::AttackingCreatures,
                ExtraCombatPhaseMode::OneCombatAfterCurrent,
                ExtraCombatRider::GrantTrampleLifelinkHasteUntilEndOfTurn,
            ),
            (
                10,
                "power_damage_controlled_untap_and_first_own_combat",
                ExtraCombatUntapScope::ControlledCreatures,
                ExtraCombatPhaseMode::OneCombatAfterFirstOwnCombat,
                ExtraCombatRider::None,
            ),
            (
                14,
                "goad_attackers",
                ExtraCombatUntapScope::AttackingCreatures,
                ExtraCombatPhaseMode::OneCombatAfterCurrent,
                ExtraCombatRider::GoadAttackingCreatures,
            ),
            (
                15,
                "controlled_keywords_main_pair",
                ExtraCombatUntapScope::None,
                ExtraCombatPhaseMode::CombatAndMainAfterOwnMain,
                ExtraCombatRider::GrantFirstStrikeVigilanceUntilEndOfTurn,
            ),
        ];
        for (version, field, untap, phase_mode, rider) in cases {
            let mut followup = serde_json::Map::new();
            followup.insert("schema_version".into(), json!(version));
            followup.insert(field.into(), json!(true));
            let val = json!({
                "op": "set_public_tap_state",
                "tapped": false,
                "extra_combat_after_untap": Value::Object(followup),
            });
            let op = lower(6, val, &[]).unwrap_or_else(|e| panic!("v{version}: {}", e.message));
            assert_eq!(
                op,
                Operation::ScheduleExtraCombat {
                    plan: ExtraCombatPlan {
                        untap,
                        phase_mode,
                        rider,
                    }
                }
            );
        }
        // Unknown version fails closed.
        let unknown = json!({
            "op": "set_public_tap_state",
            "tapped": false,
            "extra_combat_after_untap": { "schema_version": 99, "controlled_creatures": true }
        });
        assert!(lower(6, unknown, &[]).is_err());
    }

    #[test]
    fn lowers_w9_extra_combat_after_untap_variants_and_fails_closed() {
        // v2: Combat Celebrant
        let v2 = json!({
            "op": "set_public_tap_state",
            "tapped": false,
            "extra_combat_after_untap": {
                "schema_version": 2,
                "exclude_source_card": "$source.zone_object"
            }
        });
        assert_eq!(
            lower(6, v2, &[]).unwrap(),
            Operation::ScheduleExtraCombat {
                plan: ExtraCombatPlan {
                    untap: ExtraCombatUntapScope::ControlledCreaturesExcludingSource,
                    phase_mode: ExtraCombatPhaseMode::OneCombatAfterCurrent,
                    rider: ExtraCombatRider::None,
                }
            }
        );

        // v9: Karlach, Fury of Avernus
        let v9 = json!({
            "op": "set_public_tap_state",
            "tapped": false,
            "extra_combat_after_untap": {
                "schema_version": 9,
                "first_combat_attacking_creatures_first_strike": true
            }
        });
        assert_eq!(
            lower(6, v9, &[]).unwrap(),
            Operation::ScheduleExtraCombat {
                plan: ExtraCombatPlan {
                    untap: ExtraCombatUntapScope::AttackingCreatures,
                    phase_mode: ExtraCombatPhaseMode::OneCombatAfterFirstOwnCombat,
                    rider: ExtraCombatRider::GrantFirstStrikeUntilEndOfTurn,
                }
            }
        );

        // v11: Godo, Bandit Warlord
        let v11 = json!({
            "op": "set_public_tap_state",
            "tapped": false,
            "extra_combat_after_untap": {
                "schema_version": 11,
                "controlled_samurai": true,
                "source_card": "$source.zone_object"
            }
        });
        assert_eq!(
            lower(6, v11, &[]).unwrap(),
            Operation::ScheduleExtraCombat {
                plan: ExtraCombatPlan {
                    untap: ExtraCombatUntapScope::SourceAndControlledSamurai,
                    phase_mode: ExtraCombatPhaseMode::OneCombatAfterCurrent,
                    rider: ExtraCombatRider::None,
                }
            }
        );

        // v12: Hexplate Wallbreaker
        let v12 = json!({
            "op": "set_public_tap_state",
            "tapped": false,
            "extra_combat_after_untap": {
                "schema_version": 12,
                "first_combat_equipped_all_attackers": true
            }
        });
        assert_eq!(
            lower(6, v12, &[]).unwrap(),
            Operation::ScheduleExtraCombat {
                plan: ExtraCombatPlan {
                    untap: ExtraCombatUntapScope::AttackingCreatures,
                    phase_mode: ExtraCombatPhaseMode::OneCombatAfterFirstOwnCombat,
                    rider: ExtraCombatRider::None,
                }
            }
        );

        // v8: Genji Glove (op: "untap")
        let v8 = json!({
            "op": "untap",
            "extra_combat_after_untap": {
                "schema_version": 8,
                "first_combat_equipped_attacker": {
                    "kind": "source_attachment",
                    "relation": "equipped_object",
                    "required_card_type": "creature",
                    "schema_version": 1
                }
            }
        });
        assert_eq!(
            lower_untap_extra_combat_after_untap(v8.as_object().unwrap(), &[]).unwrap(),
            Operation::ScheduleExtraCombat {
                plan: ExtraCombatPlan {
                    untap: ExtraCombatUntapScope::EquippedCreature,
                    phase_mode: ExtraCombatPhaseMode::OneCombatAfterFirstOwnCombat,
                    rider: ExtraCombatRider::None,
                }
            }
        );

        // Fail-closed checks: v8 rejected under set_public_tap_state, bad refs/flags/targets rejected.
        assert!(lower(6, v8.clone(), &[]).is_err());
        assert!(
            lower_untap_extra_combat_after_untap(
                v8.as_object().unwrap(),
                &[TargetRequirement::Creature],
            )
            .is_err()
        );
        let mut v8_enchanted = v8.clone();
        v8_enchanted["extra_combat_after_untap"]["first_combat_equipped_attacker"]["relation"] =
            json!("enchanted_object");
        assert!(
            lower_untap_extra_combat_after_untap(v8_enchanted.as_object().unwrap(), &[]).is_err()
        );
        let mut v8_extra_key = v8;
        v8_extra_key
            .as_object_mut()
            .unwrap()
            .insert("tapped".into(), json!(false));
        assert!(
            lower_untap_extra_combat_after_untap(v8_extra_key.as_object().unwrap(), &[]).is_err()
        );
        let bad_v2_source = json!({
            "op": "set_public_tap_state",
            "tapped": false,
            "extra_combat_after_untap": {
                "schema_version": 2,
                "exclude_source_card": "$target.0"
            }
        });
        assert!(lower(6, bad_v2_source, &[]).is_err());
        let bad_v11_flag = json!({
            "op": "set_public_tap_state",
            "tapped": false,
            "extra_combat_after_untap": {
                "schema_version": 11,
                "controlled_samurai": false,
                "source_card": "$source.zone_object"
            }
        });
        assert!(lower(6, bad_v11_flag, &[]).is_err());
        let bad_v11_source = json!({
            "op": "set_public_tap_state",
            "tapped": false,
            "extra_combat_after_untap": {
                "schema_version": 11,
                "controlled_samurai": true,
                "source_card": "$source.ref"
            }
        });
        assert!(lower(6, bad_v11_source, &[]).is_err());
    }

    #[test]
    fn rejects_invalid_source_zones_phasing_and_targets() {
        let mut bad_source = plain_effect("actor", false, Value::Null, &["land"], false);
        bad_source
            .as_object_mut()
            .unwrap()
            .insert("source".into(), json!("$target.0"));
        assert!(lower(6, bad_source, &[]).is_err());

        let mut bad_zone = plain_effect("actor", false, Value::Null, &["land"], false);
        bad_zone["set"]["query"]["zones"] = json!(["graveyard"]);
        assert!(lower(6, bad_zone, &[]).is_err());

        let mut phased = plain_effect("actor", false, Value::Null, &["land"], false);
        phased["set"]["query"]["include_phased_out"] = json!(true);
        assert!(lower(6, phased, &[]).is_err());

        // Non-target_player with non-empty targets or non-null target_controller.
        assert!(
            lower(
                6,
                plain_effect("actor", false, Value::Null, &["land"], false),
                &[TargetRequirement::Player],
            )
            .is_err()
        );
        assert!(
            lower(
                6,
                plain_effect("opponents", false, json!("$target.0"), &["creature"], true),
                &[],
            )
            .is_err()
        );

        // target_player missing target or wrong target_controller.
        assert!(
            lower(
                6,
                plain_effect("target_player", false, json!("$target.0"), &["land"], true),
                &[],
            )
            .is_err()
        );
        assert!(
            lower(
                6,
                plain_effect("target_player", false, Value::Null, &["land"], true),
                &[TargetRequirement::Player],
            )
            .is_err()
        );
        assert!(
            lower(
                6,
                plain_effect(
                    "target_player",
                    false,
                    json!("$target.0"),
                    &["creature"],
                    true
                ),
                &[TargetRequirement::PermanentOrPlayer],
            )
            .is_err()
        );
    }

    #[test]
    fn rejects_unknown_controller_relation_and_extra_set_key() {
        assert!(
            lower(
                6,
                plain_effect("self", false, Value::Null, &["land"], false),
                &[],
            )
            .is_err()
        );

        let mut extra_set_key = plain_effect("actor", false, Value::Null, &["land"], false);
        extra_set_key["set"]
            .as_object_mut()
            .unwrap()
            .insert("extra".into(), json!(true));
        assert!(lower(6, extra_set_key, &[]).is_err());
    }
}
