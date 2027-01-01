//! Closed source-bound read ahead grant for controlled Sagas.

use serde_json::json;

use _np_rules_native::game::artifacts::{
    AbilityKind, ControllerRelation, QualifiedContinuousModifier, RecipientBinding,
    continuous::GrantedAbility,
};
use _np_rules_native::game::state::Zone;

use crate::lowering::context::{LoweringContext, LoweringResult, err};
use crate::lowering::input::AbilityIR;
use crate::lowering::predicates::lower_object_predicate_ext;

use super::common::{ContinuousQualifiers, build_envelope, empty_modifier, require_handler, require_static_shell};

pub(super) fn lower(ctx: &LoweringContext<'_>, source: &AbilityIR) -> LoweringResult<Option<AbilityKind>> {
    if !source.has_capability("counter.producer.granted_saga_read_ahead") { return Ok(None); }
    let invalid = || err("read ahead grant requires its exact controlled Saga receiver");
    let [rule] = source.handlers.as_slice() else { return Err(invalid()); };
    if ctx.schema_version != 6 || source.template_id() != Some("continuous-controlled-saga-read-ahead-v1")
        || source.requires_arbiter || source.trust_level != "trusted" || !source.modes.is_empty()
        || !source.has_capability("continuous.ability.fixed_query_keyword_grant")
    { return Err(invalid()); }
    require_static_shell(source, "characteristics.evaluate")?;
    let rule = require_handler(rule, "continuous.ability.fixed-query-keyword-grant.v1", 1,
        "characteristics.evaluate", &["event","handler_id","schema_version","condition","modifier"])?;
    let condition = &rule["condition"];
    let Some(predicate) = condition.get("predicate") else { return Err(invalid()); };
    if *condition != json!({"exclude_source":false,"target_controller":"source_controller","predicate":predicate})
        || rule["modifier"] != json!({"add_abilities":["Read Ahead"]})
    { return Err(invalid()); }
    let compiled = lower_object_predicate_ext(predicate, Some(&[Zone::Battlefield]), Some(ControllerRelation::ContextController),
        Some(false), ctx.schema_version, false, false, false)?;
    if compiled != QualifiedContinuousModifier::read_ahead_saga_predicate() { return Err(invalid()); }
    build_envelope(ctx, RecipientBinding::Battlefield { predicate: compiled }, empty_modifier(),
        ContinuousQualifiers { granted_abilities: vec![GrantedAbility::SagaReadAhead], ..Default::default() }).map(Some)
}
