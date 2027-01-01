//! Lowering for `combat.player_attacked` triggered abilities (CR 508.2 / CR 508.3b).
//!
//! Covers the 5 corpus condition shapes used across the 13 Commander-legal
//! `solo_native` `combat.player_attacked` cards:
//! - Enchanted player attacked (`source_attached_player == $context.defender`) —
//!   Curse of Bounty, Curse of Chaos, Curse of Disturbance, Curse of Inertia,
//!   Curse of Opulence, Curse of Shallow Graves, Curse of Verbosity.
//! - Source opponent attacked (`defender_is_source_opponent == true`) —
//!   Ellie, Brick Master (`per_player: true`), Jolene, the Plunder Queen
//!   (`one_or_more_event_batch` => `per_player: false`).
//! - Source controller attacked (`defender == $source.controller`) —
//!   Lulu, Stern Guardian.
//! - Source controller attacked with >= N creatures
//!   (`all: [defender == $source.controller, attacker_count >= N]`) —
//!   Everett K. Ross, Hapless Attaché.
//! - Source controller attacks a player (`player == $source.controller`) —
//!   Horizon Explorer, Soaring Lightbringer.
//!
//! All existing-file edits (subscriptions, re-export, occurrences, combat mod
//! declaration, and events dispatch) are emitted as exact-context `.patch`
//! fragments under `wave_patches/W6B-PlayerAttacked/`.

use _np_rules_native::game::artifacts::AbilityKind;
use _np_rules_native::game::events::{
    AttackSubject, PlayerAttackedAttacker, PlayerAttackedDefender, SourceRoster, Timing,
};
use serde_json::Value;

use crate::lowering::context::{
    LoweringError, LoweringResult, exact_bool, exact_keys, exact_str, exact_u32,
};
use crate::lowering::input::AbilityIR;

use super::super::COVERAGE_BATCH;
use super::super::common::{build_subscription, condition_opt, non_null_opt};

/// Typed parsed representation of a `combat.player_attacked` trigger condition.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct PlayerAttackedSpec {
    pub attacker: PlayerAttackedAttacker,
    pub defender: PlayerAttackedDefender,
    pub min_attackers: u32,
    /// When `true` (CR 508.3b default), fires once per distinct defending player
    /// attacked per combat declaration. When `false` (`one_or_more_event_batch`),
    /// fires once per combat declaration if any matching player is attacked.
    pub per_player: bool,
}

impl PlayerAttackedSpec {
    /// Convert this spec into the native `AbilityKind::Triggered` subscription.
    pub(crate) fn into_ability_kind(self) -> LoweringResult<AbilityKind> {
        let timing = Timing::Attack {
            subject: AttackSubject::PlayerAttacked {
                attacker: self.attacker,
                defender: self.defender,
                min_attackers: self.min_attackers,
                per_player: self.per_player,
            },
        };
        build_subscription(
            SourceRoster::Battlefield,
            timing,
            !self.per_player,
            None,
            None,
        )
    }
}

/// Strictly parse the `event_condition` JSON for a `combat.player_attacked` trigger.
pub(crate) fn parse_player_attacked_spec(
    condition: &Value,
    has_batch_coverage: bool,
) -> LoweringResult<PlayerAttackedSpec> {
    let obj = condition.as_object().ok_or_else(|| {
        LoweringError::native("combat.player_attacked event_condition must be an object")
    })?;

    if exact_keys(obj, &["all"]) {
        return parse_conjunct_condition(&obj["all"], has_batch_coverage);
    }

    if !exact_keys(obj, &["field", "op", "value"]) {
        return Err(LoweringError::native(
            "combat.player_attacked event_condition has unexpected keys",
        ));
    }

    let field = exact_str(&obj["field"], "combat.player_attacked.event_condition.field")?;
    let op = exact_str(&obj["op"], "combat.player_attacked.event_condition.op")?;
    let value = &obj["value"];

    if op != "eq" {
        return Err(LoweringError::native(format!(
            "combat.player_attacked unsupported comparison op `{op}` for field `{field}`"
        )));
    }

    match field {
        "source_attached_player" => {
            let target = exact_str(value, "combat.player_attacked.source_attached_player")?;
            if target != "$context.defender" {
                return Err(LoweringError::native(format!(
                    "combat.player_attacked source_attached_player expected `$context.defender`, got `{target}`"
                )));
            }
            if has_batch_coverage {
                return Err(LoweringError::native(
                    "combat.player_attacked source_attached_player does not accept batch coverage",
                ));
            }
            Ok(PlayerAttackedSpec {
                attacker: PlayerAttackedAttacker::Any,
                defender: PlayerAttackedDefender::AttachedPlayer,
                min_attackers: 1,
                per_player: true,
            })
        }
        "defender_is_source_opponent" => {
            let expected = exact_bool(value, "combat.player_attacked.defender_is_source_opponent")?;
            if !expected {
                return Err(LoweringError::native(
                    "combat.player_attacked defender_is_source_opponent must be strictly `true`",
                ));
            }
            Ok(PlayerAttackedSpec {
                attacker: PlayerAttackedAttacker::Any,
                defender: PlayerAttackedDefender::Opponent,
                min_attackers: 1,
                per_player: !has_batch_coverage,
            })
        }
        "defender" => {
            let target = exact_str(value, "combat.player_attacked.defender")?;
            if target != "$source.controller" {
                return Err(LoweringError::native(format!(
                    "combat.player_attacked defender expected `$source.controller`, got `{target}`"
                )));
            }
            if has_batch_coverage {
                return Err(LoweringError::native(
                    "combat.player_attacked defender does not accept batch coverage",
                ));
            }
            Ok(PlayerAttackedSpec {
                attacker: PlayerAttackedAttacker::Opponent,
                defender: PlayerAttackedDefender::Controller,
                min_attackers: 1,
                per_player: true,
            })
        }
        "player" => {
            let target = exact_str(value, "combat.player_attacked.player")?;
            if target != "$source.controller" {
                return Err(LoweringError::native(format!(
                    "combat.player_attacked player expected `$source.controller`, got `{target}`"
                )));
            }
            if has_batch_coverage {
                return Err(LoweringError::native(
                    "combat.player_attacked player does not accept batch coverage",
                ));
            }
            Ok(PlayerAttackedSpec {
                attacker: PlayerAttackedAttacker::Controller,
                defender: PlayerAttackedDefender::AnyPlayer,
                min_attackers: 1,
                per_player: true,
            })
        }
        other => Err(LoweringError::native(format!(
            "combat.player_attacked unsupported event_condition field `{other}`"
        ))),
    }
}

fn parse_conjunct_condition(
    all_val: &Value,
    has_batch_coverage: bool,
) -> LoweringResult<PlayerAttackedSpec> {
    if has_batch_coverage {
        return Err(LoweringError::native(
            "combat.player_attacked conjunct condition does not accept batch coverage",
        ));
    }
    let items = all_val.as_array().ok_or_else(|| {
        LoweringError::native("combat.player_attacked event_condition.all must be an array")
    })?;
    if items.len() != 2 {
        return Err(LoweringError::native(format!(
            "combat.player_attacked event_condition.all expects 2 clauses, got {}",
            items.len()
        )));
    }

    let player = serde_json::json!({"field":"player","op":"eq","value":"$source.controller"});
    let initiative = serde_json::json!({"field":"defender_has_initiative","op":"eq","value":true});
    if items.contains(&player) && items.contains(&initiative) {
        return Ok(PlayerAttackedSpec {
            attacker: PlayerAttackedAttacker::Controller,
            defender: PlayerAttackedDefender::InitiativeHolder,
            min_attackers: 1, per_player: true,
        });
    }

    let mut defender_seen = false;
    let mut min_attackers: Option<u32> = None;

    for clause in items {
        let obj = clause.as_object().ok_or_else(|| {
            LoweringError::native("combat.player_attacked conjunct clause must be an object")
        })?;
        if !exact_keys(obj, &["field", "op", "value"]) {
            return Err(LoweringError::native(
                "combat.player_attacked conjunct clause has unexpected keys",
            ));
        }
        let field = exact_str(&obj["field"], "combat.player_attacked.all.field")?;
        let op = exact_str(&obj["op"], "combat.player_attacked.all.op")?;
        let value = &obj["value"];

        match field {
            "defender" if op == "eq" => {
                if defender_seen {
                    return Err(LoweringError::native(
                        "combat.player_attacked duplicate defender clause in `all`",
                    ));
                }
                let target = exact_str(value, "combat.player_attacked.all.defender")?;
                if target != "$source.controller" {
                    return Err(LoweringError::native(format!(
                        "combat.player_attacked all.defender expected `$source.controller`, got `{target}`"
                    )));
                }
                defender_seen = true;
            }
            "attacker_count" if op == "gte" => {
                if min_attackers.is_some() {
                    return Err(LoweringError::native(
                        "combat.player_attacked duplicate attacker_count clause in `all`",
                    ));
                }
                let count = exact_u32(value, "combat.player_attacked.all.attacker_count")?;
                if count == 0 {
                    return Err(LoweringError::native(
                        "combat.player_attacked attacker_count minimum must be >= 1",
                    ));
                }
                min_attackers = Some(count);
            }
            other => {
                return Err(LoweringError::native(format!(
                    "combat.player_attacked unsupported conjunct clause `{other}` with op `{op}`"
                )));
            }
        }
    }

    if !defender_seen {
        return Err(LoweringError::native(
            "combat.player_attacked conjunct condition missing defender clause",
        ));
    }
    let min_attackers = min_attackers.ok_or_else(|| {
        LoweringError::native(
            "combat.player_attacked conjunct condition missing attacker_count clause",
        )
    })?;

    Ok(PlayerAttackedSpec {
        attacker: PlayerAttackedAttacker::Opponent,
        defender: PlayerAttackedDefender::Controller,
        min_attackers,
        per_player: true,
    })
}

pub(crate) fn grouped_opponent_life_trigger(version: u16, ability: &AbilityIR) -> bool {
    use serde_json::json;
    version >= 6 && ability.event == "combat.player_or_planeswalker_attacked"
        && super::super::common::eligible_shell(ability, &["battlefield"], true, false, false, false, true, true)
        && ability.modes.is_empty()
        && ["intervening_condition", "grouped-attacked-opponent-life-intervening",
            "trigger-event-normalized-public-action"].iter().all(|tag| ability.has_coverage(tag))
        && ["trigger.condition.grouped_attacked_opponent_more_life", "resolution.effect_sequence.fixed_clauses",
            "trigger.event.normalized_public_action", "trigger.effect.fixed_event", "trigger.placement.apnap",
            "zone.draw.library_to_hand", "counter.producer.fixed_effect"].iter().all(|cap| ability.has_capability(cap))
        && condition_opt(ability) == Some(&json!({
            "field":"grouped_attacked_opponent_has_more_life","op":"truthy","value":true
        }))
        && matches!(ability.effects.as_slice(), [draw, counters]
            if draw == &json!({"op":"draw","count":1,"private":true,"player":"$context.player"})
                && counters["op"] == "choose_objects" && counters["controlled_creature_counter_choice"] == 5)
}

pub(crate) fn attacking_opponent_exile(version: u16, ability: &AbilityIR) -> bool {
    use serde_json::json;
    version >= 6 && ability.event == "combat.player_or_planeswalker_attacked"
        && super::super::common::eligible_shell(ability, &["battlefield"], true, false, false, false, false, true)
        && ability.modes.is_empty()
        && ability.has_coverage("trigger-event-normalized-public-action")
        && ability.has_coverage("fixed-each-opponent-library-top-exile")
        && ["library.exile.attacking_opponent_top_play","library.exile.each_opponent_top",
            "mana.spending.as_though","permission.exile.opponent_library_incarnation",
            "trigger.effect.fixed_event","trigger.event.normalized_public_action",
            "trigger.placement.apnap","zone.change.destination_replacement"]
            .iter().all(|cap| ability.has_capability(cap))
        && condition_opt(ability) == Some(&json!({"field":"defender","op":"eq","value":"$source.controller"}))
        && ability.effects == [json!({"op":"exile_each_opponent_library_top",
            "controller":"$controller","library_owner":"$context.player","schema_version":4})]
}

/// Group opponents' attacks on a player and their planeswalkers. Battles
/// are not part of this group even when protected by the same player.
pub(crate) fn lower_defended_attack_draw(
    version: u16,
    ability: &AbilityIR,
) -> LoweringResult<AbilityKind> {
    use serde_json::json;
    let invalid = || LoweringError::native("unsupported defended attack trigger");
    if attacking_opponent_exile(version, ability) {
        return PlayerAttackedSpec {
            attacker: PlayerAttackedAttacker::Opponent,
            defender: PlayerAttackedDefender::ControllerOrPlaneswalker,
            min_attackers: 1,
            per_player: false,
        }.into_ability_kind();
    }
    if grouped_opponent_life_trigger(version, ability) {
        return PlayerAttackedSpec {
            attacker: PlayerAttackedAttacker::Any,
            defender: PlayerAttackedDefender::OpponentWithMoreLife,
            min_attackers: 1,
            per_player: true,
        }.into_ability_kind();
    }
    if version < 6 || ability.event != "combat.player_or_planeswalker_attacked"
        || !super::super::common::eligible_shell(ability, &["battlefield"], true, false, false, false, true, true)
        || !ability.modes.is_empty()
        || !ability.has_coverage("trigger-event-normalized-public-action")
        || !["trigger.effect.fixed_event","trigger.event.normalized_public_action",
            "trigger.placement.apnap","zone.draw.library_to_hand"].iter().all(|cap| ability.has_capability(cap))
        || ability.effects != [json!({"op":"draw","player":"$controller","count":1,"private":true})]
    {
        return Err(invalid());
    }
    let condition = condition_opt(ability).ok_or_else(invalid)?;
    let defender = json!({"field":"defender","op":"eq","value":"$source.controller"});
    let recheck = ability.has_coverage("intervening_condition");
    let min_attackers = if !recheck && condition == &defender {
        1
    } else if recheck && ability.has_coverage("defended-attack-draw-intervening")
        && ability.has_capability("trigger.condition.defended_attack_recipient_continuity")
        && condition == &json!({"all":[defender,
            {"field":"defended_declared_attack_count","op":"gte","value":2}
        ]})
    {
        2
    } else {
        return Err(invalid());
    };
    PlayerAttackedSpec {
        attacker: PlayerAttackedAttacker::Opponent,
        defender: PlayerAttackedDefender::ControllerOrPlaneswalker,
        min_attackers,
        per_player: false,
    }.into_ability_kind()
}

/// Lower a `combat.player_attacked` trigger ability envelope into a native
/// `AbilityKind::Triggered` subscription.
///
/// Returns `Ok(None)` when the ability is not a `combat.player_attacked`
/// battlefield trigger or when `schema_version < 6`.
fn lower_opponent_attack_draw_or_cast(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    use _np_rules_native::game::artifacts::{ControllerRelation, ObjectPredicate};
    use _np_rules_native::game::artifacts::trigger::{PlayerRelation, TriggerEvent};
    use _np_rules_native::game::events::{Cardinality, Subscription};
    use _np_rules_native::game::state::Zone;
    use serde_json::json;

    if ability.template_id() != Some("fixed-typed-effect-opponent-attack-draw-cast-v1") {
        return Ok(None);
    }
    let expected = json!({"event_subscriptions":[
        {"event":"combat.player_attacked","condition":{"all":[
            {"field":"defender","op":"eq","value":"$source.controller"},
            {"field":"attacker_count","op":"gte","value":2}
        ]}},
        {"event":"card.second_draw","condition":{"field":"player","op":"ne","value":"$source.controller"}},
        {"event":"spell.cast","condition":{"all":[
            {"field":"controller","op":"ne","value":"$source.controller"},
            {"field":"caster_spell_number","op":"eq","value":2}
        ]}}
    ]});
    if schema_version < 6 || ability.has_coverage(COVERAGE_BATCH) || !ability.modes.is_empty()
        || non_null_opt(&ability.target_schema).is_some()
        || non_null_opt(&ability.cost_schema).is_some()
        || condition_opt(ability) != Some(&expected)
        || ability.effects.as_slice() != [json!({"op":"draw","player":"$controller","count":1,"private":true})]
        || !["trigger.effect.fixed_event", "trigger.event.direct_player_attack",
            "trigger.event.normalized_card_draw", "trigger.event.normalized_spell_cast",
            "trigger.subscription.fixed_multi_event", "zone.draw.library_to_hand"]
            .into_iter().all(|capability| ability.has_capability(capability))
    {
        return Err(LoweringError::native("opponent attack, second draw and second cast require their exact subscriptions"));
    }
    let mut cast = Timing::case_controller_nonlegendary_creature_cast();
    let Timing::SpellCast { predicate, qualified_spell_cast_number, .. } = &mut cast else {
        unreachable!();
    };
    *predicate = ObjectPredicate {
        zones: vec![Zone::Stack],
        controller: ControllerRelation::Opponent,
        ..ObjectPredicate::default()
    };
    *qualified_spell_cast_number = Some(2);
    let timing = [
        Timing::Attack { subject: AttackSubject::PlayerAttacked {
            attacker: PlayerAttackedAttacker::Opponent, defender: PlayerAttackedDefender::Controller,
            min_attackers: 2, per_player: true,
        }},
        Timing::Draw { player: PlayerRelation::Opponent, ordinal: Some(2) },
        cast,
    ];
    let event = TriggerEvent::Subscriptions(timing.into_iter().map(|timing| Subscription {
        source: SourceRoster::Battlefield, timing, cardinality: Cardinality::EachMember,
        limit: None, intervening: None,
    }).collect());
    if !event.is_closed() {
        return Err(LoweringError::native("opponent attack, draw and cast subscriptions are not closed"));
    }
    Ok(Some(AbilityKind::Triggered { event }))
}

pub(crate) fn lower_player_attacked_subscription(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ability.event != "combat.player_attacked" {
        return Ok(None);
    }
    if schema_version < 6 || ability.active_zone != "battlefield" {
        return Ok(None);
    }
    if non_null_opt(&ability.trigger_limit).is_some() {
        return Err(LoweringError::native(
            "combat.player_attacked trigger_limit is not yet supported",
        ));
    }
    if let Some(multi) = lower_opponent_attack_draw_or_cast(schema_version, ability)? {
        return Ok(Some(multi));
    }
    let condition = condition_opt(ability).ok_or_else(|| {
        LoweringError::native("combat.player_attacked requires an explicit event_condition")
    })?;
    let spec = parse_player_attacked_spec(condition, ability.has_coverage(COVERAGE_BATCH))?;
    if spec.defender == PlayerAttackedDefender::InitiativeHolder
        && !["variant.initiative.take", "trigger.event.direct_player_attack",
            "trigger.event.normalized_public_action", "trigger.placement.apnap"]
            .into_iter().all(|cap| ability.has_capability(cap))
    {
        return Err(LoweringError::native("initiative-holder attack requires its direct-attack authority"));
    }
    spec.into_ability_kind().map(Some)
}

/// Match the precise ordered effect nodes of an attached-player attack reward.
pub(crate) fn attached_player_attack_reward(
    ctx: &crate::lowering::context::LoweringContext<'_>,
    node: &serde_json::Map<String, Value>,
    targets: &[_np_rules_native::game::artifacts::TargetRequirement],
) -> Option<_np_rules_native::game::artifacts::Operation> {
    use _np_rules_native::game::artifacts::{Operation, RecipientRef};
    use serde_json::json;

    if ctx.schema_version < 6 || !targets.is_empty() || ctx.has_instruction_children()
        || ctx.current_mode.is_some()
    {
        return None;
    }
    let ability = ctx.current_ability?;
    let index = ctx.current_instruction_index?;
    if ability.event != "combat.player_attacked" || ability.active_zone != "battlefield"
        || condition_opt(ability) != Some(&json!({
            "field": "source_attached_player", "op": "eq", "value": "$context.defender",
        }))
        || non_null_opt(&ability.trigger_limit).is_some() || !ability.modes.is_empty()
        || non_null_opt(&ability.target_schema).is_some() || ability.has_coverage(COVERAGE_BATCH)
        || !ability.has_capability("trigger.event.direct_player_attack")
        || !ability.has_capability("trigger.effect.fixed_event")
        || ability.effects.get(index).and_then(Value::as_object) != Some(node)
    {
        return None;
    }
    if index == 1
        && ability.has_capability("trigger.effect.enchanted_player_attack_draw")
        && ability.has_capability("zone.draw.library_to_hand")
        && ability.effects == [
            json!({"op":"draw", "player":"$controller", "count":1, "private":true}),
            json!({"op":"draw", "enchanted_player_attack_draw_version":1}),
        ]
    {
        return Some(Operation::DrawFor { amount: 1, recipient: RecipientRef::ContextPlayer });
    }
    let owner_untap = json!({"op":"set_public_tap_state", "source":"$source", "tapped":false,
                "set":{"controller_relation":"actor", "exclude_source":false, "target_controller":null,
                    "query":{"zones":["battlefield"], "controller":null, "owner":null, "exclude_ref":null,
                        "excluded_types":["land"], "include_phased_out":false, "known_to_actor":null,
                        "colors_all":[], "colors_any":[], "subtypes_all":[], "supertypes_all":[],
                        "tapped":null, "token":null, "types_all":[], "types_any":[]}}});
    let attackers_untap = json!({"op":"set_public_tap_state", "enchanted_player_attack_untap_version":1});
    if !ability.has_capability("trigger.effect.enchanted_player_attack_untap")
        || !ability.has_capability("permanent.tap_state.fixed_set")
    {
        return None;
    }
    let [controller, attacker] = ability.effects.as_slice() else { return None };
    let mut controller = controller.clone();
    let query = controller.get_mut("set")?.get_mut("query")?.as_object_mut()?;
    // The two empty filters are equivalent to their absent form. Retain
    // every nonempty or malformed value for the exact cohort comparison.
    for key in ["keywords_all", "subtypes_any"] {
        if query.get(key).and_then(Value::as_array).is_some_and(Vec::is_empty) {
            query.remove(key);
        }
    }
    if controller != owner_untap || *attacker != attackers_untap {
        return None;
    }
    Operation::attached_player_attack_untap_body().get(index).cloned()
}

/// Typed parsed representation of a `player.attacks` trigger condition
/// (CR 508.3c / CR 508.3d).
#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) struct PlayerAttacksSpec {
    pub attacker: PlayerAttackedAttacker,
    pub min_attackers: u32,
}

impl PlayerAttacksSpec {
    pub(crate) fn into_ability_kind(self) -> LoweringResult<AbilityKind> {
        let timing = Timing::Attack {
            subject: AttackSubject::PlayerAttacks {
                attacker: self.attacker,
                min_attackers: self.min_attackers,
            },
        };
        build_subscription(SourceRoster::Battlefield, timing, true, None, None)
    }
}

/// Strictly parse the `event_condition` JSON for a `player.attacks` trigger.
pub(crate) fn parse_player_attacks_spec(
    condition: Option<&Value>,
    has_fixed_event_coverage: bool,
    has_fixed_event_capability: bool,
) -> LoweringResult<PlayerAttacksSpec> {
    let Some(condition) = condition else {
        if has_fixed_event_coverage && has_fixed_event_capability {
            return Ok(PlayerAttacksSpec {
                attacker: PlayerAttackedAttacker::Any,
                min_attackers: 1,
            });
        }
        return Err(LoweringError::native(
            "player.attacks without event_condition requires fixed-typed-event-effect-trigger coverage and trigger.effect.fixed_event capability",
        ));
    };
    let obj = condition.as_object().ok_or_else(|| {
        LoweringError::native("player.attacks event_condition must be an object")
    })?;
    if exact_keys(obj, &["all"]) {
        return Err(LoweringError::native(
            "player.attacks conjunct event_condition (e.g. source_is_tapped intervening-if) is not yet supported",
        ));
    }
    if !exact_keys(obj, &["field", "op", "value"]) {
        return Err(LoweringError::native(
            "player.attacks event_condition has unexpected keys",
        ));
    }
    let field = exact_str(&obj["field"], "player.attacks.event_condition.field")?;
    let op = exact_str(&obj["op"], "player.attacks.event_condition.op")?;
    let value = &obj["value"];
    match (field, op) {
        ("player", "eq") => {
            let target = exact_str(value, "player.attacks.player")?;
            if target != "$source.controller" {
                return Err(LoweringError::native(format!(
                    "player.attacks player expected `$source.controller`, got `{target}`"
                )));
            }
            Ok(PlayerAttacksSpec {
                attacker: PlayerAttackedAttacker::Controller,
                min_attackers: 1,
            })
        }
        ("attacker_count", "gte") => {
            let min_attackers = exact_u32(value, "player.attacks.attacker_count")?;
            if min_attackers == 0 {
                return Err(LoweringError::native(
                    "player.attacks attacker_count minimum must be >= 1",
                ));
            }
            Ok(PlayerAttacksSpec {
                attacker: PlayerAttackedAttacker::Any,
                min_attackers,
            })
        }
        _ => Err(LoweringError::native(format!(
            "player.attacks unsupported event_condition field `{field}` with op `{op}`"
        ))),
    }
}

/// Lower a `player.attacks` trigger ability envelope into a native
/// `AbilityKind::Triggered` subscription (CR 508.3c / CR 508.3d).
///
/// Returns `Ok(None)` when the ability is not a `player.attacks` battlefield
/// trigger or when `schema_version < 6`.
pub(crate) fn lower_player_attacks_subscription(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKind>> {
    if ability.event != "player.attacks" {
        return Ok(None);
    }
    if schema_version < 6 || ability.active_zone != "battlefield" {
        return Ok(None);
    }
    if non_null_opt(&ability.trigger_limit).is_some() {
        return Err(LoweringError::native(
            "player.attacks trigger_limit is not yet supported",
        ));
    }
    if ability.has_coverage(COVERAGE_BATCH) {
        return Err(LoweringError::native(
            "player.attacks does not accept batch coverage",
        ));
    }
    if ability.has_coverage(super::super::COVERAGE_INTERVENING) {
        return Err(LoweringError::native(
            "player.attacks does not support intervening conditions",
        ));
    }
    let has_fixed_event_coverage = ability.has_coverage("fixed-typed-event-effect-trigger");
    let has_fixed_event_capability = ability
        .capability_dependencies
        .iter()
        .any(|cap| cap == "trigger.effect.fixed_event");
    let spec = parse_player_attacks_spec(
        condition_opt(ability),
        has_fixed_event_coverage,
        has_fixed_event_capability,
    )?;
    spec.into_ability_kind().map(Some)
}

#[cfg(test)]
mod tests {
    use super::*;
    use _np_rules_native::game::artifacts::trigger::TriggerEvent;
    use _np_rules_native::game::events::Cardinality;
    use serde_json::json;

    fn make_ability(condition: Option<Value>, coverage: &[&str]) -> AbilityIR {
        AbilityIR {
            event: "combat.player_attacked".to_owned(),
            active_zone: "battlefield".to_owned(),
            event_condition: condition,
            coverage: coverage.iter().map(|s| (*s).to_owned()).collect(),
            ..AbilityIR::default()
        }
    }

    #[test]
    fn opponent_attack_and_second_actions_keep_distinct_receipts() {
        use _np_rules_native::game::artifacts::trigger::PlayerRelation;
        let mut ability = make_ability(Some(json!({"event_subscriptions":[
            {"event":"combat.player_attacked","condition":{"all":[
                {"field":"defender","op":"eq","value":"$source.controller"},
                {"field":"attacker_count","op":"gte","value":2}
            ]}},
            {"event":"card.second_draw","condition":{"field":"player","op":"ne","value":"$source.controller"}},
            {"event":"spell.cast","condition":{"all":[
                {"field":"controller","op":"ne","value":"$source.controller"},
                {"field":"caster_spell_number","op":"eq","value":2}
            ]}}
        ]})), &[]);
        ability.provenance = json!({"template_id":"fixed-typed-effect-opponent-attack-draw-cast-v1"});
        ability.effects = vec![json!({"op":"draw","player":"$controller","count":1,"private":true})];
        ability.capability_dependencies = ["trigger.effect.fixed_event", "trigger.event.direct_player_attack",
            "trigger.event.normalized_card_draw", "trigger.event.normalized_spell_cast",
            "trigger.subscription.fixed_multi_event", "zone.draw.library_to_hand"].map(str::to_owned).to_vec();
        let Some(AbilityKind::Triggered { event: TriggerEvent::Subscriptions(subscriptions) }) =
            lower_player_attacked_subscription(6, &ability).unwrap() else { panic!("missing opponent witnesses"); };
        assert!(matches!(subscriptions[0].timing, Timing::Attack { subject: AttackSubject::PlayerAttacked {
            attacker: PlayerAttackedAttacker::Opponent, defender: PlayerAttackedDefender::Controller,
            min_attackers: 2, per_player: true,
        }}));
        assert!(matches!(subscriptions[1].timing, Timing::Draw { player: PlayerRelation::Opponent, ordinal: Some(2) }));
        assert!(matches!(subscriptions[2].timing, Timing::SpellCast { qualified_spell_cast_number: Some(2), .. }));
        ability.event_condition.as_mut().unwrap()["event_subscriptions"][0]["condition"]["all"][0]["field"] = json!("player");
        assert!(lower_player_attacked_subscription(6, &ability).is_err());
    }

    #[test]
    fn attacker_library_requires_exact_permission_and_owner() {
        let mut ab = make_ability(Some(json!({"field":"defender","op":"eq","value":"$source.controller"})),
            &["current_ability_fragment_required","trigger-event-normalized-public-action",
                "fixed-each-opponent-library-top-exile"]);
        ab.event = "combat.player_or_planeswalker_attacked".into();
        ab.effects = vec![json!({"op":"exile_each_opponent_library_top",
            "controller":"$controller","library_owner":"$context.player","schema_version":4})];
        ab.capability_dependencies = ["library.exile.attacking_opponent_top_play",
            "library.exile.each_opponent_top","mana.spending.as_though",
            "permission.exile.opponent_library_incarnation","trigger.effect.fixed_event",
            "trigger.event.normalized_public_action","trigger.placement.apnap",
            "zone.change.destination_replacement"].into_iter().map(str::to_owned).collect();
        assert!(lower_defended_attack_draw(6, &ab).is_ok());
        assert!(lower_defended_attack_draw(5, &ab).is_err());
        ab.effects[0]["library_owner"] = json!("$controller");
        assert!(lower_defended_attack_draw(6, &ab).is_err());
        ab.effects[0]["library_owner"] = json!("$context.player");
        ab.capability_dependencies.retain(|cap| cap != "mana.spending.as_though");
        assert!(lower_defended_attack_draw(6, &ab).is_err());
    }

    #[test]
    fn defended_attack_draw_distinguishes_group_and_recheck() {
        let defender = json!({"field":"defender","op":"eq","value":"$source.controller"});
        let mut ab = make_ability(Some(defender.clone()), &[
            "trigger-event-normalized-public-action", "current_ability_fragment_required"
        ]);
        ab.event = "combat.player_or_planeswalker_attacked".into();
        ab.effects = vec![json!({"op":"draw","player":"$controller","count":1,"private":true})];
        ab.capability_dependencies = ["trigger.effect.fixed_event","trigger.event.normalized_public_action",
            "trigger.placement.apnap","zone.draw.library_to_hand"].into_iter().map(str::to_owned).collect();
        assert!(lower_defended_attack_draw(6, &ab).is_ok());
        assert!(lower_defended_attack_draw(5, &ab).is_err());
        ab.event_condition = Some(json!({"all":[defender,
            {"field":"defended_declared_attack_count","op":"gte","value":2}]}));
        assert!(lower_defended_attack_draw(6, &ab).is_err());
        ab.coverage.extend(["intervening_condition".into(),"defended-attack-draw-intervening".into()]);
        ab.capability_dependencies.push("trigger.condition.defended_attack_recipient_continuity".into());
        assert!(lower_defended_attack_draw(6, &ab).is_ok());
        ab.event_condition.as_mut().unwrap()["all"][1]["value"] = json!(3);
        assert!(lower_defended_attack_draw(6, &ab).is_err());
    }

    #[test]
    fn lowers_curse_attached_player_condition() {
        let ab = make_ability(
            Some(json!({
                "field": "source_attached_player",
                "op": "eq",
                "value": "$context.defender"
            })),
            &[],
        );
        let kind = lower_player_attacked_subscription(6, &ab)
            .expect("curse condition should lower")
            .expect("should match");
        match kind {
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } => {
                assert_eq!(sub.source, SourceRoster::Battlefield);
                assert_eq!(sub.cardinality, Cardinality::EachMember);
                assert_eq!(
                    sub.timing,
                    Timing::Attack {
                        subject: AttackSubject::PlayerAttacked {
                            attacker: PlayerAttackedAttacker::Any,
                            defender: PlayerAttackedDefender::AttachedPlayer,
                            min_attackers: 1,
                            per_player: true,
                        },
                    }
                );
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }
    }

    #[test]
    fn lowers_opponent_attacked_per_player_and_batch() {
        let ellie = make_ability(
            Some(json!({
                "field": "defender_is_source_opponent",
                "op": "eq",
                "value": true
            })),
            &[],
        );
        let ellie_kind = lower_player_attacked_subscription(6, &ellie)
            .expect("ellie condition should lower")
            .expect("should match");
        match ellie_kind {
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } => {
                assert_eq!(sub.cardinality, Cardinality::EachMember);
                assert_eq!(
                    sub.timing,
                    Timing::Attack {
                        subject: AttackSubject::PlayerAttacked {
                            attacker: PlayerAttackedAttacker::Any,
                            defender: PlayerAttackedDefender::Opponent,
                            min_attackers: 1,
                            per_player: true,
                        },
                    }
                );
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }

        let jolene = make_ability(
            Some(json!({
                "field": "defender_is_source_opponent",
                "op": "eq",
                "value": true
            })),
            &[COVERAGE_BATCH],
        );
        let jolene_kind = lower_player_attacked_subscription(6, &jolene)
            .expect("jolene condition should lower")
            .expect("should match");
        match jolene_kind {
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } => {
                assert_eq!(sub.cardinality, Cardinality::OneOrMore);
                assert_eq!(
                    sub.timing,
                    Timing::Attack {
                        subject: AttackSubject::PlayerAttacked {
                            attacker: PlayerAttackedAttacker::Any,
                            defender: PlayerAttackedDefender::Opponent,
                            min_attackers: 1,
                            per_player: false,
                        },
                    }
                );
            }
            other => panic!("unexpected ability kind: {other:?}"),
        }
    }

    #[test]
    fn lowers_controller_attacked_and_min_attackers() {
        let lulu = make_ability(
            Some(json!({
                "field": "defender",
                "op": "eq",
                "value": "$source.controller"
            })),
            &[],
        );
        assert!(matches!(
            lower_player_attacked_subscription(6, &lulu).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } if sub.timing == Timing::Attack {
                subject: AttackSubject::PlayerAttacked {
                    attacker: PlayerAttackedAttacker::Opponent,
                    defender: PlayerAttackedDefender::Controller,
                    min_attackers: 1,
                    per_player: true,
                }
            }
        ));

        let everett = make_ability(
            Some(json!({
                "all": [
                    { "field": "defender", "op": "eq", "value": "$source.controller" },
                    { "field": "attacker_count", "op": "gte", "value": 2 }
                ]
            })),
            &[],
        );
        assert!(matches!(
            lower_player_attacked_subscription(6, &everett).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } if sub.timing == Timing::Attack {
                subject: AttackSubject::PlayerAttacked {
                    attacker: PlayerAttackedAttacker::Opponent,
                    defender: PlayerAttackedDefender::Controller,
                    min_attackers: 2,
                    per_player: true,
                }
            }
        ));
    }

    #[test]
    fn lowers_you_attack_a_player() {
        let ab = make_ability(
            Some(json!({
                "field": "player",
                "op": "eq",
                "value": "$source.controller"
            })),
            &[],
        );
        assert!(matches!(
            lower_player_attacked_subscription(6, &ab).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } if sub.timing == Timing::Attack {
                subject: AttackSubject::PlayerAttacked {
                    attacker: PlayerAttackedAttacker::Controller,
                    defender: PlayerAttackedDefender::AnyPlayer,
                    min_attackers: 1,
                    per_player: true,
                }
            }
        ));
    }

    #[test]
    fn rejects_invalid_envelopes_fail_closed() {
        // schema_version < 6 returns Ok(None)
        let valid = make_ability(
            Some(json!({
                "field": "player",
                "op": "eq",
                "value": "$source.controller"
            })),
            &[],
        );
        assert!(lower_player_attacked_subscription(5, &valid).unwrap().is_none());

        // Missing event_condition
        assert!(lower_player_attacked_subscription(6, &make_ability(None, &[])).is_err());

        // Int 1 is NOT bool true
        let int_bool = make_ability(
            Some(json!({
                "field": "defender_is_source_opponent",
                "op": "eq",
                "value": 1
            })),
            &[],
        );
        assert!(lower_player_attacked_subscription(6, &int_bool).is_err());

        // attacker_count >= 0 rejected
        let zero_count = make_ability(
            Some(json!({
                "all": [
                    { "field": "defender", "op": "eq", "value": "$source.controller" },
                    { "field": "attacker_count", "op": "gte", "value": 0 }
                ]
            })),
            &[],
        );
        assert!(lower_player_attacked_subscription(6, &zero_count).is_err());

        // Unknown field rejected
        let unknown_field = make_ability(
            Some(json!({
                "field": "defender_is_planeswalker",
                "op": "eq",
                "value": true
            })),
            &[],
        );
        assert!(lower_player_attacked_subscription(6, &unknown_field).is_err());

        // Wrong op rejected
        let wrong_op = make_ability(
            Some(json!({
                "field": "defender",
                "op": "ne",
                "value": "$source.controller"
            })),
            &[],
        );
        assert!(lower_player_attacked_subscription(6, &wrong_op).is_err());
    }

    fn make_attacks_ability(
        condition: Option<Value>,
        coverage: &[&str],
        caps: &[&str],
    ) -> AbilityIR {
        AbilityIR {
            event: "player.attacks".to_owned(),
            active_zone: "battlefield".to_owned(),
            event_condition: condition,
            coverage: coverage.iter().map(|s| (*s).to_owned()).collect(),
            capability_dependencies: caps.iter().map(|s| (*s).to_owned()).collect(),
            ..AbilityIR::default()
        }
    }

    #[test]
    fn lowers_player_attacks_controller_count_and_unconditional() {
        // Rite of Ascension / Shaun / etc.: Whenever you attack
        let you = make_attacks_ability(
            Some(json!({ "field": "player", "op": "eq", "value": "$source.controller" })),
            &[],
            &[],
        );
        assert!(matches!(
            lower_player_attacks_subscription(6, &you).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } if sub.cardinality == Cardinality::OneOrMore
                && sub.timing == Timing::Attack {
                    subject: AttackSubject::PlayerAttacks {
                        attacker: PlayerAttackedAttacker::Controller,
                        min_attackers: 1,
                    }
                }
        ));

        // Aurelia, the Law Above: Whenever a player attacks with N or more creatures
        for min_attackers in [3u32, 5u32] {
            let aurelia = make_attacks_ability(
                Some(json!({ "field": "attacker_count", "op": "gte", "value": min_attackers })),
                &["fixed-typed-event-effect-trigger"],
                &["trigger.effect.fixed_event"],
            );
            assert!(matches!(
                lower_player_attacks_subscription(6, &aurelia).unwrap().unwrap(),
                AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(sub),
                } if sub.cardinality == Cardinality::OneOrMore
                    && sub.timing == Timing::Attack {
                        subject: AttackSubject::PlayerAttacks {
                            attacker: PlayerAttackedAttacker::Any,
                            min_attackers,
                        }
                    }
            ));
        }

        // Avatar Roku, Firebender: Whenever a player attacks (unconditional)
        let roku = make_attacks_ability(
            None,
            &["fixed-typed-event-effect-trigger"],
            &["trigger.effect.fixed_event"],
        );
        assert!(matches!(
            lower_player_attacks_subscription(6, &roku).unwrap().unwrap(),
            AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } if sub.cardinality == Cardinality::OneOrMore
                && sub.timing == Timing::Attack {
                    subject: AttackSubject::PlayerAttacks {
                        attacker: PlayerAttackedAttacker::Any,
                        min_attackers: 1,
                    }
                }
        ));
    }

    #[test]
    fn rejects_invalid_player_attacks_fail_closed() {
        // Tactical Officer shape: null condition without fixed-typed-event-effect-trigger
        let tactical = make_attacks_ability(None, &["p2-b5-10"], &[]);
        assert!(lower_player_attacks_subscription(6, &tactical).is_err());

        // Tahngarth shape: conjunct with source_is_tapped intervening-if
        let tahngarth = make_attacks_ability(
            Some(json!({
                "all": [
                    { "field": "player_is_source_opponent", "op": "eq", "value": true },
                    { "field": "source_is_tapped", "op": "eq", "value": true }
                ]
            })),
            &["intervening_condition"],
            &[],
        );
        assert!(lower_player_attacks_subscription(6, &tahngarth).is_err());

        // Zero attacker count rejected
        let zero = make_attacks_ability(
            Some(json!({ "field": "attacker_count", "op": "gte", "value": 0 })),
            &[],
            &[],
        );
        assert!(lower_player_attacks_subscription(6, &zero).is_err());

        // Batch coverage rejected (already OneOrMore)
        let batch = make_attacks_ability(
            Some(json!({ "field": "player", "op": "eq", "value": "$source.controller" })),
            &[COVERAGE_BATCH],
            &[],
        );
        assert!(lower_player_attacks_subscription(6, &batch).is_err());

        // Pre-v6 returns Ok(None)
        let you = make_attacks_ability(
            Some(json!({ "field": "player", "op": "eq", "value": "$source.controller" })),
            &[],
            &[],
        );
        assert!(lower_player_attacks_subscription(5, &you).unwrap().is_none());
    }
}
