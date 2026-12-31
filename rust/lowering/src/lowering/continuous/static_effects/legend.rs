//! Static legend-rule exemption lowering.
//!
//! Partitioned from `w8_static_rules.rs`.

#![allow(dead_code)]

use serde::{Deserialize, Serialize};

use crate::lowering::context::{
    LoweringContext, LoweringError, LoweringResult, exact_str, has_exact_keys, require_version_one,
};
use crate::lowering::input::AbilityIR;
use crate::lowering::predicates::lower_object_predicate_ext;
use _np_rules_native::game::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
use _np_rules_native::game::state::Zone;

use super::trigger_participation::{
    require_capabilities, require_continuous_handler, require_static_shell_in, require_v6,
};

pub(crate) const HANDLER_LEGEND_RULE_EXEMPTION_V1: &str = "ability.static.legend-rule-exemption.v1";

pub(crate) const CAP_LEGEND_RULE_EXEMPTION: &str = "state_based.legend_rule.fixed_exemption";

const LEGEND_EXEMPTION_KEYS: &[&str] = &["predicate", "schema_version", "scope"];
const LEGEND_PREDICATE_KEYS: &[&str] = &[
    "colors_all",
    "colors_any",
    "controller",
    "exclude_ref",
    "excluded_types",
    "include_phased_out",
    "keywords_all",
    "known_to_actor",
    "owner",
    "subtypes_all",
    "supertypes_all",
    "tapped",
    "token",
    "types_all",
    "types_any",
    "zones",
];

/// Seat scope for `ability.static.legend-rule-exemption.v1` (CR 704.5j).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum LegendRuleExemptionScope {
    Controller,
    Global,
}

impl LegendRuleExemptionScope {
    pub(crate) fn parse(raw: &str) -> LoweringResult<Self> {
        match raw {
            "controller" => Ok(Self::Controller),
            "global" => Ok(Self::Global),
            other => Err(LoweringError::native(format!(
                "unsupported legend-rule-exemption scope {other:?}"
            ))),
        }
    }
}

/// Typed spec for `ability.static.legend-rule-exemption.v1` (*Mirror Box*, *Mirror Gallery*, etc.).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct LegendRuleExemptionSpec {
    pub(crate) scope: LegendRuleExemptionScope,
    pub(crate) predicate: ObjectPredicate,
}

impl LegendRuleExemptionSpec {
    pub(crate) const fn requires_v6(&self) -> bool {
        true
    }

    pub(crate) fn validate(&self) -> LoweringResult<()> {
        self.predicate
            .validate()
            .map_err(|err| LoweringError::native(err.to_string()))?;
        if self.predicate.zones.as_slice() != [Zone::Battlefield] {
            return Err(LoweringError::native(
                "legend-rule-exemption predicate must have exact zones == [\"battlefield\"]",
            ));
        }
        if self.predicate.controller != ControllerRelation::Any {
            return Err(LoweringError::native(
                "legend-rule-exemption predicate must leave controller unconstrained (scope carries seat relation)",
            ));
        }
        if self.predicate.is_source {
            return Err(LoweringError::native(
                "legend-rule-exemption predicate cannot exclude source",
            ));
        }
        Ok(())
    }
}

pub(crate) fn lower_legend_rule_exemption_v1(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<LegendRuleExemptionSpec> {
    require_v6(ctx, HANDLER_LEGEND_RULE_EXEMPTION_V1)?;
    require_static_shell_in(ability, "battlefield", HANDLER_LEGEND_RULE_EXEMPTION_V1)?;
    require_capabilities(
        ability,
        &[CAP_LEGEND_RULE_EXEMPTION],
        HANDLER_LEGEND_RULE_EXEMPTION_V1,
    )?;
    let raw_value = require_continuous_handler(
        ability,
        HANDLER_LEGEND_RULE_EXEMPTION_V1,
        "legend_rule_exemption",
    )?;
    let value = has_exact_keys(
        raw_value,
        LEGEND_EXEMPTION_KEYS,
        "legend-rule-exemption.v1 value",
    )?;
    require_version_one(
        &value["schema_version"],
        "legend_rule_exemption.schema_version",
    )?;
    let scope = LegendRuleExemptionScope::parse(exact_str(
        &value["scope"],
        "legend_rule_exemption.scope",
    )?)?;
    // Verify exact 16-key corpus predicate envelope before delegating to the shared lowerer.
    let _ = has_exact_keys(
        &value["predicate"],
        LEGEND_PREDICATE_KEYS,
        "legend-rule-exemption.v1 predicate",
    )?;
    let predicate = lower_object_predicate_ext(
        &value["predicate"],
        Some(&[Zone::Battlefield]),
        Some(ControllerRelation::Any),
        Some(false),
        ctx.schema_version,
        true,
        true,
        false,
    )?;
    let spec = LegendRuleExemptionSpec { scope, predicate };
    spec.validate()?;
    Ok(spec)
}

#[cfg(test)]
mod tests {
    use crate::lowering::input::CardRecord;
    use _np_rules_native::game::artifacts::CardType;
    use serde_json::Value;
    use super::*;
    use super::super::trigger_participation::tests::{make_ability, sample_program};
    use serde_json::json;

    fn legend_predicate(types_all: Value, subtypes_all: Value, token: Value) -> Value {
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
            "token": token,
            "types_all": types_all,
            "types_any": [],
            "zones": ["battlefield"]
        })
    }

    #[test]
    fn legend_rule_exemption_v1_accepts_corpus_shapes_and_rejects_adjacent() {
        let record = CardRecord::default();
        let program = sample_program();
        let ctx_v6 = LoweringContext::new(&record, &program, 6);
        let ctx_v5 = LoweringContext::new(&record, &program, 5);

        // Mirror Gallery (global) & The Master, Multiplied (controller, token creature)
        let mirror_gallery = make_ability(
            "battlefield",
            &[CAP_LEGEND_RULE_EXEMPTION],
            HANDLER_LEGEND_RULE_EXEMPTION_V1,
            "legend_rule_exemption",
            json!({
                "predicate": legend_predicate(json!([]), json!([]), Value::Null),
                "schema_version": 1,
                "scope": "global"
            }),
        );
        let mg = lower_legend_rule_exemption_v1(&ctx_v6, &mirror_gallery).expect("Mirror Gallery");
        assert_eq!(mg.scope, LegendRuleExemptionScope::Global);
        assert!(lower_legend_rule_exemption_v1(&ctx_v5, &mirror_gallery).is_err());

        let master = make_ability(
            "battlefield",
            &[CAP_LEGEND_RULE_EXEMPTION],
            HANDLER_LEGEND_RULE_EXEMPTION_V1,
            "legend_rule_exemption",
            json!({
                "predicate": legend_predicate(json!(["creature"]), json!([]), json!(true)),
                "schema_version": 1,
                "scope": "controller"
            }),
        );
        let mm = lower_legend_rule_exemption_v1(&ctx_v6, &master).expect("The Master, Multiplied");
        assert_eq!(mm.predicate.token, Some(true));
        assert_eq!(mm.predicate.types_all, vec![CardType::Creature]);

        // Adjacent rejects: unknown scope, extra key, non-battlefield zone
        let bad_scope = make_ability(
            "battlefield",
            &[CAP_LEGEND_RULE_EXEMPTION],
            HANDLER_LEGEND_RULE_EXEMPTION_V1,
            "legend_rule_exemption",
            json!({"predicate": legend_predicate(json!([]), json!([]), Value::Null), "schema_version": 1, "scope": "opponents"}),
        );
        assert!(lower_legend_rule_exemption_v1(&ctx_v6, &bad_scope).is_err());

        let mut bad_pred = legend_predicate(json!([]), json!([]), Value::Null);
        bad_pred["zones"] = json!(["graveyard"]);
        let bad_zone = make_ability(
            "battlefield",
            &[CAP_LEGEND_RULE_EXEMPTION],
            HANDLER_LEGEND_RULE_EXEMPTION_V1,
            "legend_rule_exemption",
            json!({"predicate": bad_pred, "schema_version": 1, "scope": "controller"}),
        );
        assert!(lower_legend_rule_exemption_v1(&ctx_v6, &bad_zone).is_err());
    }

}
