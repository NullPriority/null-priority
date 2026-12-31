//! Static trigger-participation rules and shared Wave 8 static-rule dispatch helpers.
//!
//! Partitioned from `w8_static_rules.rs`.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use crate::lowering::context::{
    LoweringContext, LoweringError, LoweringResult, exact_str, exact_u64, has_exact_keys, require_version_one,
};
use crate::lowering::input::AbilityIR;

use super::characteristic_definition::{
    AllColorsCdaSpec, FixedCreatureSubtypesCdaSpec, HANDLER_ALL_COLORS_CDA_V1,
    HANDLER_FIXED_CREATURE_SUBTYPES_CDA_V1, HANDLER_WARD_MANA_AND_LIFE_V1, WardManaAndLifeSpec,
    lower_all_colors_cda_v1, lower_fixed_creature_subtypes_cda_v1, lower_ward_mana_and_life_v1,
};
use super::legend::{
    HANDLER_LEGEND_RULE_EXEMPTION_V1, LegendRuleExemptionSpec, lower_legend_rule_exemption_v1,
};
use super::prohibitions::{
    CounterProhibitionSpec, HANDLER_COUNTER_PROHIBITION_V1, HANDLER_TRIGGER_PROHIBITION_V2,
    TriggerProhibitionV2Spec, lower_counter_prohibition_v1, lower_trigger_prohibition_v2,
};

pub(crate) const EVENT_CONTINUOUS: &str = "continuous";

pub(crate) const HANDLER_TRIGGER_PARTICIPATION_V2: &str = "ability.static.trigger-participation.v2";

pub(crate) const CAP_TRIGGER_PARTICIPATION_V2: &str = "trigger.participation.typed_source_event";
pub(crate) const CAP_MARDU_ATTACK_MULTIPLIER: &str = "trigger.participation.mardu_attack_multiplier";
pub(crate) const CAP_MARDU_JESKAI_DESIGNATION: &str = "zone.entry.mardu_jeskai_designation";

pub(crate) const HANDLER_KEYS: &[&str] = &["event", "fragment", "handler_id", "schema_version"];
pub(crate) const FRAGMENT_KEYS: &[&str] = &["kind", "value"];
pub(super) const TRIGGER_V2_BASE_KEYS: &[&str] = &["predicate", "rule", "schema_version", "subtype"];
const TRIGGER_V2_FACTION_KEYS: &[&str] = &[
    "predicate",
    "required_faction",
    "rule",
    "schema_version",
    "subtype",
];

/// Top-level typed sum covering all Wave 8 Batch 2C static rule specs.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(
    tag = "kind",
    content = "spec",
    rename_all = "snake_case",
    deny_unknown_fields
)]
pub(crate) enum W8StaticRuleSpec {
    TriggerParticipationV2(TriggerParticipationV2Spec),
    CounterProhibition(CounterProhibitionSpec),
    TriggerProhibitionV2(TriggerProhibitionV2Spec),
    LegendRuleExemption(LegendRuleExemptionSpec),
    AllColorsCda(AllColorsCdaSpec),
    FixedCreatureSubtypesCda(FixedCreatureSubtypesCdaSpec),
    WardManaAndLife(WardManaAndLifeSpec),
}

impl W8StaticRuleSpec {
    pub(crate) const fn requires_v6(&self) -> bool {
        true
    }

    pub(crate) fn validate(&self) -> LoweringResult<()> {
        match self {
            Self::TriggerParticipationV2(spec) => spec.validate(),
            Self::CounterProhibition(spec) => spec.validate(),
            Self::TriggerProhibitionV2(spec) => spec.validate(),
            Self::LegendRuleExemption(spec) => spec.validate(),
            Self::AllColorsCda(spec) => spec.validate(),
            Self::FixedCreatureSubtypesCda(spec) => spec.validate(),
            Self::WardManaAndLife(spec) => spec.validate(),
        }
    }
}

/// Optional faction gate on `ability.static.trigger-participation.v2` (*Windcrag Siege*).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub(crate) enum TriggerParticipationFaction {
    #[serde(rename = "Mardu")]
    Mardu,
}

/// All 22 distinct `rule` values emitted for `ability.static.trigger-participation.v2`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum TriggerParticipationRuleV2 {
    AnotherSourceSubtype,
    BorrowedPermanentSource,
    CastOrCopyInstantSorcery,
    ColorlessSpellOrAnotherPermanent,
    ControlledCombatDamagePlayer,
    ControlledCreatureAttacks,
    ControlledEnteringLandOrSubtype,
    ControlledPermanentSource,
    CreatureAttacks,
    CreatureDies,
    EnteringSubtype,
    EquippedCreatureSource,
    EquippedSourceOrAttachedEquipment,
    LandEnters,
    LegendaryCreatureSource,
    LegendaryOrArtifactEntersLeaves,
    NinjaCreatureSource,
    PermanentEnters,
    PlayerDrawsCard,
    PowerAtMostTwoCreatureSource,
    ShamanOrAnotherWizard,
    SourceSubtype,
}

impl TriggerParticipationRuleV2 {
    pub(crate) const fn requires_subtype(self) -> bool {
        matches!(
            self,
            Self::AnotherSourceSubtype
                | Self::ControlledEnteringLandOrSubtype
                | Self::EnteringSubtype
                | Self::SourceSubtype
        )
    }

    pub(crate) fn parse(raw: &str) -> LoweringResult<Self> {
        match raw {
            "another_source_subtype" => Ok(Self::AnotherSourceSubtype),
            "borrowed_permanent_source" => Ok(Self::BorrowedPermanentSource),
            "cast_or_copy_instant_sorcery" => Ok(Self::CastOrCopyInstantSorcery),
            "colorless_spell_or_another_permanent" => Ok(Self::ColorlessSpellOrAnotherPermanent),
            "controlled_combat_damage_player" => Ok(Self::ControlledCombatDamagePlayer),
            "controlled_creature_attacks" => Ok(Self::ControlledCreatureAttacks),
            "controlled_entering_land_or_subtype" => Ok(Self::ControlledEnteringLandOrSubtype),
            "controlled_permanent_source" => Ok(Self::ControlledPermanentSource),
            "creature_attacks" => Ok(Self::CreatureAttacks),
            "creature_dies" => Ok(Self::CreatureDies),
            "entering_subtype" => Ok(Self::EnteringSubtype),
            "equipped_creature_source" => Ok(Self::EquippedCreatureSource),
            "equipped_source_or_attached_equipment" => Ok(Self::EquippedSourceOrAttachedEquipment),
            "land_enters" => Ok(Self::LandEnters),
            "legendary_creature_source" => Ok(Self::LegendaryCreatureSource),
            "legendary_or_artifact_enters_leaves" => Ok(Self::LegendaryOrArtifactEntersLeaves),
            "ninja_creature_source" => Ok(Self::NinjaCreatureSource),
            "permanent_enters" => Ok(Self::PermanentEnters),
            "player_draws_card" => Ok(Self::PlayerDrawsCard),
            "power_at_most_two_creature_source" => Ok(Self::PowerAtMostTwoCreatureSource),
            "shaman_or_another_wizard" => Ok(Self::ShamanOrAnotherWizard),
            "source_subtype" => Ok(Self::SourceSubtype),
            other => Err(LoweringError::native(format!(
                "unsupported trigger-participation.v2 rule {other:?}"
            ))),
        }
    }
}

/// Typed spec for `ability.static.trigger-participation.v2` (CR 603.2d).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct TriggerParticipationV2Spec {
    pub(crate) rule: TriggerParticipationRuleV2,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) subtype: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) required_faction: Option<TriggerParticipationFaction>,
}

impl TriggerParticipationV2Spec {
    pub(crate) const fn requires_v6(&self) -> bool {
        true
    }

    pub(crate) fn validate(&self) -> LoweringResult<()> {
        match (self.rule.requires_subtype(), self.subtype.as_deref()) {
            (true, Some(subtype)) => {
                validate_lowercase_token(subtype, "trigger_participation.subtype")?
            }
            (true, None) => {
                return Err(LoweringError::native(format!(
                    "trigger-participation.v2 rule {:?} requires a non-empty subtype",
                    self.rule
                )));
            }
            (false, Some(_)) => {
                return Err(LoweringError::native(format!(
                    "trigger-participation.v2 rule {:?} forbids a subtype qualifier",
                    self.rule
                )));
            }
            (false, None) => {}
        }
        if self.required_faction.is_some()
            && self.rule != TriggerParticipationRuleV2::CreatureAttacks
        {
            return Err(LoweringError::native(
                "trigger-participation.v2 required_faction is only valid with rule == \"creature_attacks\"",
            ));
        }
        Ok(())
    }
}

/// All 4 distinct `rule` values emitted for `ability.static.trigger-prohibition.v2`.

pub(crate) fn require_v6(ctx: &LoweringContext<'_>, label: &str) -> LoweringResult<()> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(format!(
            "{label} requires schema-v6 (got v{})",
            ctx.schema_version
        )));
    }
    Ok(())
}

pub(crate) fn require_static_shell_in(
    ability: &AbilityIR,
    expected_zone: &str,
    label: &str,
) -> LoweringResult<()> {
    if ability.event != EVENT_CONTINUOUS
        || ability.active_zone != expected_zone
        || !ability.effects.is_empty()
        || ability.destination.is_some()
        || ability.event_condition.is_some()
        || ability.target_schema.is_some()
        || ability.cost_schema.is_some()
        || ability.trigger_limit.is_some()
    {
        return Err(LoweringError::native(format!(
            "{label} requires static continuous shell in active_zone == {expected_zone:?} with no extra operands"
        )));
    }
    Ok(())
}

pub(crate) fn require_capabilities(ability: &AbilityIR, required: &[&str], label: &str) -> LoweringResult<()> {
    for cap in required {
        if !ability.has_capability(cap) {
            return Err(LoweringError::native(format!(
                "{label} lacks required capability {cap:?}"
            )));
        }
    }
    Ok(())
}

pub(crate) fn require_continuous_handler<'a>(
    ability: &'a AbilityIR,
    expected_handler_id: &str,
    expected_fragment_kind: &str,
) -> LoweringResult<&'a Value> {
    if ability.handlers.len() != 1 {
        return Err(LoweringError::native(format!(
            "{expected_handler_id} requires exactly one handler"
        )));
    }
    let handler = has_exact_keys(
        &ability.handlers[0],
        HANDLER_KEYS,
        &format!("{expected_handler_id} handler envelope"),
    )?;
    if exact_str(&handler["handler_id"], "handler.handler_id")? != expected_handler_id {
        return Err(LoweringError::native(format!(
            "expected handler_id == {expected_handler_id:?}"
        )));
    }
    require_version_one(&handler["schema_version"], "handler.schema_version")?;
    if exact_str(&handler["event"], "handler.event")? != EVENT_CONTINUOUS {
        return Err(LoweringError::native(format!(
            "{expected_handler_id} requires handler.event == \"continuous\""
        )));
    }
    let fragment = has_exact_keys(
        &handler["fragment"],
        FRAGMENT_KEYS,
        &format!("{expected_handler_id} fragment"),
    )?;
    if exact_str(&fragment["kind"], "fragment.kind")? != expected_fragment_kind {
        return Err(LoweringError::native(format!(
            "{expected_handler_id} requires fragment.kind == {expected_fragment_kind:?}"
        )));
    }
    Ok(&fragment["value"])
}

pub(crate) fn validate_lowercase_token(value: &str, label: &str) -> LoweringResult<()> {
    if value.is_empty() || value != value.trim() || value.chars().any(|ch| ch.is_ascii_uppercase())
    {
        return Err(LoweringError::native(format!(
            "{label} must be a non-empty trimmed lowercase string, got {value:?}"
        )));
    }
    Ok(())
}

/// Dispatch any Wave 8 Batch 2C handler on a single-handler `event == "continuous"` ability.
///
/// Returns `Ok(None)` when the ability is not one of the 7 target handler IDs.
pub(crate) fn try_lower_w8_static_rule(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<W8StaticRuleSpec>> {
    if ability.event != EVENT_CONTINUOUS || ability.handlers.len() != 1 {
        return Ok(None);
    }
    let Some(handler_id) = ability.handlers[0]
        .get("handler_id")
        .and_then(Value::as_str)
    else {
        return Ok(None);
    };
    match handler_id {
        HANDLER_TRIGGER_PARTICIPATION_V2 => lower_trigger_participation_v2(ctx, ability)
            .map(|s| Some(W8StaticRuleSpec::TriggerParticipationV2(s))),
        HANDLER_COUNTER_PROHIBITION_V1 => lower_counter_prohibition_v1(ctx, ability)
            .map(|s| Some(W8StaticRuleSpec::CounterProhibition(s))),
        HANDLER_TRIGGER_PROHIBITION_V2 => lower_trigger_prohibition_v2(ctx, ability)
            .map(|s| Some(W8StaticRuleSpec::TriggerProhibitionV2(s))),
        HANDLER_LEGEND_RULE_EXEMPTION_V1 => lower_legend_rule_exemption_v1(ctx, ability)
            .map(|s| Some(W8StaticRuleSpec::LegendRuleExemption(s))),
        HANDLER_ALL_COLORS_CDA_V1 => {
            lower_all_colors_cda_v1(ctx, ability).map(|s| Some(W8StaticRuleSpec::AllColorsCda(s)))
        }
        HANDLER_FIXED_CREATURE_SUBTYPES_CDA_V1 => {
            lower_fixed_creature_subtypes_cda_v1(ctx, ability)
                .map(|s| Some(W8StaticRuleSpec::FixedCreatureSubtypesCda(s)))
        }
        HANDLER_WARD_MANA_AND_LIFE_V1 => lower_ward_mana_and_life_v1(ctx, ability)
            .map(|s| Some(W8StaticRuleSpec::WardManaAndLife(s))),
        _ => Ok(None),
    }
}

pub(crate) fn lower_trigger_participation_v2(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<TriggerParticipationV2Spec> {
    require_v6(ctx, HANDLER_TRIGGER_PARTICIPATION_V2)?;
    require_static_shell_in(ability, "battlefield", HANDLER_TRIGGER_PARTICIPATION_V2)?;
    require_capabilities(
        ability,
        &[CAP_TRIGGER_PARTICIPATION_V2],
        HANDLER_TRIGGER_PARTICIPATION_V2,
    )?;
    let raw_value = require_continuous_handler(
        ability,
        HANDLER_TRIGGER_PARTICIPATION_V2,
        "trigger_multiplier",
    )?;
    let value: &Map<String, Value> = if raw_value
        .as_object()
        .is_some_and(|m| m.contains_key("required_faction"))
    {
        has_exact_keys(
            raw_value,
            TRIGGER_V2_FACTION_KEYS,
            "trigger-participation.v2 faction value",
        )?
    } else {
        has_exact_keys(
            raw_value,
            TRIGGER_V2_BASE_KEYS,
            "trigger-participation.v2 value",
        )?
    };
    if exact_u64(
        &value["schema_version"],
        "trigger_participation.schema_version",
    )? != 2
    {
        return Err(LoweringError::native(
            "trigger-participation.v2 requires value.schema_version == 2",
        ));
    }
    if exact_str(&value["predicate"], "trigger_participation.predicate")? != "typed_source_event" {
        return Err(LoweringError::native(
            "trigger-participation.v2 requires value.predicate == \"typed_source_event\"",
        ));
    }
    let rule = TriggerParticipationRuleV2::parse(exact_str(
        &value["rule"],
        "trigger_participation.rule",
    )?)?;
    let subtype = match &value["subtype"] {
        Value::Null => None,
        other => Some(exact_str(other, "trigger_participation.subtype")?.to_string()),
    };
    let required_faction = match value.get("required_faction") {
        None => None,
        Some(raw_faction) => {
            match exact_str(raw_faction, "trigger_participation.required_faction")? {
                "Mardu" => {
                    require_capabilities(
                        ability,
                        &[CAP_MARDU_ATTACK_MULTIPLIER, CAP_MARDU_JESKAI_DESIGNATION],
                        HANDLER_TRIGGER_PARTICIPATION_V2,
                    )?;
                    Some(TriggerParticipationFaction::Mardu)
                }
                other => {
                    return Err(LoweringError::native(format!(
                        "unsupported trigger-participation.v2 required_faction {other:?}"
                    )));
                }
            }
        }
    };
    let spec = TriggerParticipationV2Spec {
        rule,
        subtype,
        required_faction,
    };
    spec.validate()?;
    Ok(spec)
}

#[cfg(test)]
pub(crate) mod tests {
    use super::*;
    use crate::lowering::input::{CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    pub(crate) fn sample_program() -> CardProgram {
        CardProgram {
            faces: vec![FaceIR {
                face_id: "front".to_string(),
                ..FaceIR::default()
            }],
            ..CardProgram::default()
        }
    }

    pub(crate) fn make_ability(
        active_zone: &str,
        capabilities: &[&str],
        handler_id: &str,
        fragment_kind: &str,
        value: Value,
    ) -> AbilityIR {
        AbilityIR {
            event: EVENT_CONTINUOUS.to_string(),
            active_zone: active_zone.to_string(),
            capability_dependencies: capabilities.iter().map(|s| (*s).to_string()).collect(),
            handlers: vec![json!({
                "event": "continuous",
                "fragment": {
                    "kind": fragment_kind,
                    "value": value
                },
                "handler_id": handler_id,
                "schema_version": 1
            })],
            ..AbilityIR::default()
        }
    }

    #[test]
    fn trigger_participation_v2_accepts_corpus_shapes_and_gates_v6() {
        let record = CardRecord::default();
        let program = sample_program();
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);

        // Katara, the Fearless
        let katara = make_ability(
            "battlefield",
            &[CAP_TRIGGER_PARTICIPATION_V2],
            HANDLER_TRIGGER_PARTICIPATION_V2,
            "trigger_multiplier",
            json!({
                "predicate": "typed_source_event",
                "rule": "source_subtype",
                "schema_version": 2,
                "subtype": "ally"
            }),
        );
        let spec = try_lower_w8_static_rule(&ctx_v6, &katara)
            .expect("Katara lowers")
            .expect("matched");
        assert_eq!(
            spec,
            W8StaticRuleSpec::TriggerParticipationV2(TriggerParticipationV2Spec {
                rule: TriggerParticipationRuleV2::SourceSubtype,
                subtype: Some("ally".to_string()),
                required_faction: None,
            })
        );
        let roundtrip: W8StaticRuleSpec =
            serde_json::from_str(&serde_json::to_string(&spec).expect("serialize"))
                .expect("deserialize");
        assert_eq!(roundtrip, spec);
        assert!(lower_trigger_participation_v2(&ctx_v5, &katara).is_err());

        // Echoes of Eternity / Ancient Greenwarden / Cloud, Midgar Mercenary / Twinflame Travelers
        for (rule, subtype) in [
            ("colorless_spell_or_another_permanent", Value::Null),
            ("shaman_or_another_wizard", Value::Null),
            ("land_enters", Value::Null),
            ("equipped_source_or_attached_equipment", Value::Null),
            ("another_source_subtype", json!("elemental")),
        ] {
            let ab = make_ability(
                "battlefield",
                &[CAP_TRIGGER_PARTICIPATION_V2],
                HANDLER_TRIGGER_PARTICIPATION_V2,
                "trigger_multiplier",
                json!({
                    "predicate": "typed_source_event",
                    "rule": rule,
                    "schema_version": 2,
                    "subtype": subtype
                }),
            );
            assert!(
                try_lower_w8_static_rule(&ctx_v6, &ab)
                    .expect("ok")
                    .is_some()
            );
        }

        // Windcrag Siege (required_faction: "Mardu")
        let windcrag = make_ability(
            "battlefield",
            &[
                CAP_TRIGGER_PARTICIPATION_V2,
                CAP_MARDU_ATTACK_MULTIPLIER,
                CAP_MARDU_JESKAI_DESIGNATION,
            ],
            HANDLER_TRIGGER_PARTICIPATION_V2,
            "trigger_multiplier",
            json!({
                "predicate": "typed_source_event",
                "required_faction": "Mardu",
                "rule": "creature_attacks",
                "schema_version": 2,
                "subtype": null
            }),
        );
        assert!(matches!(
            lower_trigger_participation_v2(&ctx_v6, &windcrag).expect("Windcrag lowers"),
            TriggerParticipationV2Spec {
                rule: TriggerParticipationRuleV2::CreatureAttacks,
                subtype: None,
                required_faction: Some(TriggerParticipationFaction::Mardu),
            }
        ));

        // Adjacent rejects: missing subtype, unexpected subtype, wrong schema_version, unknown rule
        let missing_sub = make_ability(
            "battlefield",
            &[CAP_TRIGGER_PARTICIPATION_V2],
            HANDLER_TRIGGER_PARTICIPATION_V2,
            "trigger_multiplier",
            json!({"predicate": "typed_source_event", "rule": "source_subtype", "schema_version": 2, "subtype": null}),
        );
        assert!(lower_trigger_participation_v2(&ctx_v6, &missing_sub).is_err());

        let extra_sub = make_ability(
            "battlefield",
            &[CAP_TRIGGER_PARTICIPATION_V2],
            HANDLER_TRIGGER_PARTICIPATION_V2,
            "trigger_multiplier",
            json!({"predicate": "typed_source_event", "rule": "land_enters", "schema_version": 2, "subtype": "forest"}),
        );
        assert!(lower_trigger_participation_v2(&ctx_v6, &extra_sub).is_err());

        let bad_faction_rule = make_ability(
            "battlefield",
            &[
                CAP_TRIGGER_PARTICIPATION_V2,
                CAP_MARDU_ATTACK_MULTIPLIER,
                CAP_MARDU_JESKAI_DESIGNATION,
            ],
            HANDLER_TRIGGER_PARTICIPATION_V2,
            "trigger_multiplier",
            json!({"predicate": "typed_source_event", "required_faction": "Mardu", "rule": "land_enters", "schema_version": 2, "subtype": null}),
        );
        assert!(lower_trigger_participation_v2(&ctx_v6, &bad_faction_rule).is_err());

        let bad_json = r#"{"rule":"land_enters","bogus":true}"#;
        assert!(serde_json::from_str::<TriggerParticipationV2Spec>(bad_json).is_err());
    }

}
