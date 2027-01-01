use super::common::{build_subscription, condition_opt, non_null_opt};
use crate::lowering::{context::{LoweringError, LoweringResult}, input::AbilityIR};
use np_card_program::artifacts::AbilityKind;
use np_card_program::artifacts::TriggerEvent;
use np_card_program::event_spec::Cardinality;
use np_card_program::event_spec::SourceRoster;
use np_card_program::event_spec::Subscription;
use np_card_program::event_spec::Timing;
use serde_json::json;

pub(super) fn lower(version: u16, ability: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    if ability.template_id() == Some("fixed-origin-cast-or-land-entry-trigger-v1") {
        return lower_cast_or_land_entry(version, ability).map(Some);
    }
    if let Some(kind) = lower_optional_artifact_creature_death(version, ability) {
        return Ok(Some(kind));
    }
    let (timing, condition, cap) = match ability.event.as_str() {
        "random.dice.rolled" => (
            Timing::ControllerRolledDice, json!({"field":"player","op":"eq","value":"$source.controller"}),
            "trigger.event.controller_retained_dice",
        ),
        "creature.attacks" if ability.has_capability("trigger.event.declared_source_or_own_commander") =>
            return lower_source_or_commander(version, ability).map(Some),
        "ability.loyalty.activated" => (
            Timing::ControllerActivatedLoyalty, json!({"field":"player","op":"eq","value":"$source.controller"}),
            "trigger.event.loyalty_ability_activation",
        ),
        _ => return Ok(None),
    };
    let effect_ok = matches!(ability.effects.as_slice(), [effect]
        if effect["op"] == "create_token" && effect["controller"] == "$controller"
            && effect["quantity"] == 1
            && effect.get("characteristics").is_some() && effect.get("copy_spec").is_none());
    if version != 6 || ability.active_zone != "battlefield" || condition_opt(ability) != Some(&condition)
        || non_null_opt(&ability.target_schema).is_some() || non_null_opt(&ability.cost_schema).is_some()
        || non_null_opt(&ability.trigger_limit).is_some() || ability.destination.is_some()
        || !ability.handlers.is_empty() || !ability.modes.is_empty() || !effect_ok
        || !ability.has_capability(cap) || !ability.has_capability("trigger.placement.apnap")
        || !ability.has_capability("token.creation.fixed_definition")
        || (timing == Timing::ControllerActivatedLoyalty
            && !ability.has_capability("trigger.event.normalized_public_action"))
    {
        return Err(LoweringError::native("result token requires its exact committed event and body"));
    }
    build_subscription(SourceRoster::Battlefield, timing, false, None, None).map(Some)
}

fn lower_cast_or_land_entry(version: u16, ability: &AbilityIR) -> LoweringResult<AbilityKind> {
    let condition = json!({"all":[
        {"field":"controller","op":"eq","value":"$source.controller"},
        {"all":[{"field":"from","op":"truthy","value":true},{"any":[
            {"field":"from","op":"ne","value":"hand"},
            {"all":[{"field":"owner","op":"truthy","value":true},
                {"field":"owner","op":"ne","value":"$source.controller"}]}
        ]}]}
    ]});
    let paired = |condition: serde_json::Value| json!({"event_subscriptions":[
        {"event":"spell.cast","condition":condition},
        {"event":"land.enter","condition":condition}
    ]});
    let expected = paired(condition);
    let exile = paired(json!({"all":[
        {"field":"controller","op":"eq","value":"$source.controller"},
        {"field":"from","op":"eq","value":"exile"}
    ]}));
    let from_exile = condition_opt(ability) == Some(&exile);
    if version != 6 || ability.active_zone != "battlefield" || ability.event != "spell.cast"
        || (!from_exile && condition_opt(ability) != Some(&expected))
        || non_null_opt(&ability.target_schema).is_some() || non_null_opt(&ability.cost_schema).is_some()
        || non_null_opt(&ability.trigger_limit).is_some() || ability.destination.is_some()
        || !ability.handlers.is_empty() || !ability.modes.is_empty()
        || !["token.creation.fixed_definition","trigger.effect.fixed_event",
            "trigger.event.normalized_spell_cast","trigger.event.normalized_zone_change",
            "trigger.placement.apnap","trigger.subscription.fixed_multi_event"]
            .into_iter().all(|cap| ability.has_capability(cap))
        || !matches!(ability.effects.as_slice(), [effect] if effect["op"] == "create_token"
            && effect["controller"] == "$controller" && effect["quantity"] == 1
            && effect.get("copy_spec").is_none() && effect.get("characteristics").is_some())
    {
        return Err(LoweringError::native("controlled cast or land entry requires their exact authored origin"));
    }
    let subscription = |timing| Subscription {
        source: SourceRoster::Battlefield, timing, cardinality: Cardinality::EachMember,
        limit: None, intervening: None,
    };
    let timings = if from_exile {
        use np_card_program::artifacts::{CardType, ControllerRelation, ObjectPredicate};
        use np_card_program::event_spec::{SubjectRelation, ZoneTiming};
        use np_game_types::object::Zone;
        [
            Timing::CastFromExile,
            Timing::ZoneFiltered {
                transition: ZoneTiming::Enter, subject: SubjectRelation::Any,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_all: vec![CardType::Land],
                    controller: ControllerRelation::ContextController, ..Default::default()
                },
                token: None, mana_value_at_most: None, equipped: None,
                from_zone: Some(Zone::Exile), exclude_from_zone: None,
                to_zones: vec![], active_player_only: false,
            },
        ]
    } else {
        [Timing::CastOutsideOwnHand, Timing::LandEnteredOutsideOwnHand]
    };
    let event = TriggerEvent::Subscriptions(timings.into_iter().map(subscription).collect());
    if !event.is_closed() {
        return Err(LoweringError::native("cast and land entry origin subscriptions failed validation"));
    }
    Ok(AbilityKind::Triggered { event })
}

pub(in crate::lowering) fn lower_optional_artifact_creature_death(version: u16, ability: &AbilityIR) -> Option<AbilityKind> {
    use np_card_program::artifacts::CardType;
    use np_card_program::event_spec::death_observers::{
        DiesControllerRelation, DiesObserverFilter, DiesSubjectFilter,
    };
    let expected = json!({"any":[
        {"field":"card","op":"eq","value":"$source.ref"},
        {"all":[
            {"field":"types","op":"contains_any","value":["artifact"]},
            {"field":"types","op":"contains_any","value":["creature"]},
            {"field":"controller","op":"eq","value":"$source.controller"},
            {"field":"card","op":"ne","value":"$source.ref"}
        ]}
    ]});
    if version != 6 || ability.event != "creature.dies" || ability.active_zone != "battlefield"
        || condition_opt(ability) != Some(&expected)
        || non_null_opt(&ability.target_schema).is_some() || non_null_opt(&ability.cost_schema).is_some()
        || non_null_opt(&ability.trigger_limit).is_some() || ability.destination.is_some()
        || !ability.handlers.is_empty() || !ability.modes.is_empty()
        || !ability.has_capability("effect.choice.optional_fixed")
        || !ability.has_capability("keyword_action.investigate.fixed")
        || !ability.has_capability("trigger.event.qualified_zone_change")
        || !matches!(ability.effects.as_slice(), [effect] if effect["op"] == "offer_optional_effect"
            && effect["player"] == "$controller"
            && matches!(effect["effects"].as_array().map(Vec::as_slice), Some([child])
                if child["op"] == "create_token" && child["quantity"] == 1
                    && child["controller"] == "$controller"
                    && child["characteristics"]["activated_ability_profile"] == "two_sac_draw_card_v1"))
    {
        return None;
    }
    let event = TriggerEvent::DiesObserverFiltered {
        source: SourceRoster::Battlefield,
        filter: DiesObserverFilter {
            subject: DiesSubjectFilter::SelfOrMatching,
            controller: DiesControllerRelation::SourceController,
            types_any: vec![CardType::Artifact],
            ..Default::default()
        },
        intervening: None,
    };
    event.is_closed().then_some(AbilityKind::Triggered { event })
}

fn lower_source_or_commander(version: u16, ability: &AbilityIR) -> LoweringResult<AbilityKind> {
    use np_card_program::event_spec::AttackSubject;
    let expected = json!({"all":[
        {"field":"controller","op":"eq","value":"$source.controller"},
        {"field":"declared_source_or_own_commander","op":"truthy","value":true}
    ]});
    if version != 6 || ability.active_zone != "battlefield" || condition_opt(ability) != Some(&expected)
        || non_null_opt(&ability.target_schema).is_some() || non_null_opt(&ability.cost_schema).is_some()
        || non_null_opt(&ability.trigger_limit).is_some() || ability.destination.is_some()
        || !ability.handlers.is_empty() || !ability.modes.is_empty()
        || !["state_query.commander.designation", "trigger.event.normalized_public_action",
            "trigger.placement.apnap", "token.creation.fixed_per_opponent_attacking_definition",
            "token.creation.fixed_attacking_definition", "token.creation.fixed_definition"]
            .into_iter().all(|cap| ability.has_capability(cap))
        || !matches!(ability.effects.as_slice(), [effect]
            if effect["op"] == "choose_fixed_attacking_token_destinations" && effect["player"] == "$controller"
                && effect["quantity"] == 1 && effect["tapped"] == true && effect["token_entry_version"] == 3
                && effect["opponent_scope"] == json!({"destination":"opponent_player","schema_version":1})
                && effect.get("characteristics").is_some() && effect.get("copy_of").is_none())
    {
        return Err(LoweringError::native("source-or-commander attack requires the exact once-per-declaration token effect"));
    }
    build_subscription(SourceRoster::Battlefield, Timing::Attack {
        subject: AttackSubject::SourceOrControlledCommander,
    }, true, None, None)
}
