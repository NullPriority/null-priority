//! Wave 9 standalone closed lowering helpers for static untap-step participation rules (CR 502.3).
//!
//! Lowers `event == "untap.step"` ability envelopes carrying `participation.untap-step.*.v1`
//! handlers directly into `_np_rules_native::game::artifacts::untap_rule::UntapStepRule`:
//! - `participation.untap-step.static.v1`:
//!   - `prohibition` + `attached_object` -> [`UntapStepRuleKind::ProhibitAttached`]
//!   - `prohibition` + `source` -> [`UntapStepRuleKind::ProhibitSource`]
//!   - `prohibition` + `query` -> [`UntapStepRuleKind::ProhibitQuery`]
//!   - `additional` + `other_player` -> [`UntapStepRuleKind::AdditionalOtherPlayer`]
//! - `participation.untap-step.optional-source.v1`:
//!   - `optional` + `source` -> [`UntapStepRuleKind::OptionalSource`]
//! - `participation.untap-step.fixed-selection-limit.v1`:
//!   - `limit` + `query` -> [`UntapStepRuleKind::FixedSelectionLimit`]
//! - `participation.untap-step.conditional.v1`:
//!   - `prohibition` + `source`/`attached_object` + `query_count_at_least`
//!     -> [`UntapStepRuleKind::Conditional`]
//! - `participation.untap-step.choose-type.v1`:
//!   - `choose_types` + `source_state` -> [`UntapStepRuleKind::ChooseType`]
//!
//! Intentionally fails closed on:
//! - `controller_is_monarch` public condition
//! - `public_fact_at_least` public condition (e.g. `Bombur, Gentle Dreamer`)
//! - `source_counter_at_least` / conditional `additional` / conditional `query`
//!   (e.g. `Quest for Renewal`)
//! - Any unknown handler key, non-v6 schema version, non-battlefield active zone, or
//!   unsupported instruction/condition/subject combination.
//!
//! Wiring snippet for `crate::lowering::mod.rs`:
//! ```ignore
//! pub mod w9_untap_rule;
//!
//! // Inside lower_single_ability(...), before the fallback `triggers::lower_trigger(...)`:
//! // } else if ability.event == w9_untap_rule::UNTAP_STEP_EVENT {
//! //     let rule = w9_untap_rule::lower_untap_step_rule(&ctx, ability)?.ok_or_else(|| {
//! //         LoweringError::native("unsupported ability envelope for event \"untap.step\"")
//! //     })?;
//! //     // Attach `rule` once `AbilityKind` / `CardDefinition` carries `UntapStepRule`.
//! ```

use serde_json::{Map, Value};

use crate::lowering::context::{
    LoweringContext, LoweringError, LoweringResult, exact_bool, exact_str, exact_u16, exact_u32,
    is_version_one,
};
use crate::lowering::input::AbilityIR;
use crate::lowering::predicates::{lower_object_predicate_ext, parse_card_type};
use _np_rules_native::game::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
use _np_rules_native::game::artifacts::untap_rule::{
    UntapPublicCondition, UntapStepRule, UntapStepRuleKind, UntapSubject,
};
use _np_rules_native::game::state::Zone;

/// Canonical ability event for static untap-step participation rules.
pub(crate) const UNTAP_STEP_EVENT: &str = "untap.step";

pub(crate) const HANDLER_STATIC: &str = "participation.untap-step.static.v1";
pub(crate) const HANDLER_OPTIONAL_SOURCE: &str = "participation.untap-step.optional-source.v1";
pub(crate) const HANDLER_FIXED_SELECTION_LIMIT: &str = "participation.untap-step.fixed-selection-limit.v1";
pub(crate) const HANDLER_CONDITIONAL: &str = "participation.untap-step.conditional.v1";
pub(crate) const HANDLER_CHOOSE_TYPE: &str = "participation.untap-step.choose-type.v1";

const BASE_HANDLER_KEYS: &[&str] = &[
    "condition",
    "event",
    "handler_id",
    "instruction",
    "schema_version",
    "subject",
];

const CONDITIONAL_HANDLER_KEYS: &[&str] = &[
    "condition",
    "event",
    "handler_id",
    "instruction",
    "public_condition",
    "schema_version",
    "subject",
];

const CHOOSE_TYPE_HANDLER_KEYS: &[&str] = &[
    "choose_types",
    "event",
    "handler_id",
    "schema_version",
    "source_state",
];

const CONDITION_KEYS: &[&str] = &["source_state", "turn_relation"];
const INSTRUCTION_KEYS: &[&str] = &["kind", "maximum"];
const SUBJECT_KEYS: &[&str] = &["controller_relation", "predicate", "relation"];
const PUBLIC_CONDITION_ENVELOPE_KEYS: &[&str] = &["condition", "scope"];
const QUANTITY_KEYS: &[&str] = &[
    "counter_name",
    "exclude_attached_object",
    "exclude_source",
    "query",
    "schema_version",
    "scope",
];
const QUERY_COUNT_AT_LEAST_KEYS: &[&str] = &[
    "amount",
    "counter_name",
    "kind",
    "predicate",
    "quantity",
    "schema_version",
];

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum TurnRelation {
    SubjectController,
    OtherPlayer,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum InstructionKind {
    Prohibition,
    Optional,
    Additional,
    Limit(u16),
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum SubjectRelation {
    Source,
    AttachedObject,
    Query,
}

fn reject_unknown_keys(
    map: &Map<String, Value>,
    allowed: &[&str],
    label: &str,
) -> LoweringResult<()> {
    for key in map.keys() {
        if !allowed.contains(&key.as_str()) {
            return Err(LoweringError::native(format!(
                "unsupported {label} key {key:?}"
            )));
        }
    }
    Ok(())
}

fn require_present<'a>(
    map: &'a Map<String, Value>,
    key: &str,
    label: &str,
) -> LoweringResult<&'a Value> {
    map.get(key)
        .ok_or_else(|| LoweringError::native(format!("missing {label} field {key:?}")))
}

fn parse_controller_relation(raw: &str, label: &str) -> LoweringResult<ControllerRelation> {
    match raw {
        "any" => Ok(ControllerRelation::Any),
        "source_controller" => Ok(ControllerRelation::ContextController),
        "opponent" => Ok(ControllerRelation::Opponent),
        other => Err(LoweringError::native(format!(
            "unsupported {label} controller_relation {other:?}"
        ))),
    }
}

fn parse_source_state(value: &Value) -> LoweringResult<bool> {
    match exact_str(value, "untap step source_state")? {
        "any" => Ok(false),
        "untapped" => Ok(true),
        other => Err(LoweringError::native(format!(
            "unsupported untap step source_state {other:?}"
        ))),
    }
}

fn parse_condition(value: &Value) -> LoweringResult<(bool, TurnRelation)> {
    let map = value
        .as_object()
        .ok_or_else(|| LoweringError::native("untap step condition must be an object"))?;
    reject_unknown_keys(map, CONDITION_KEYS, "untap step condition")?;

    let source_must_be_untapped = parse_source_state(require_present(
        map,
        "source_state",
        "untap step condition",
    )?)?;

    let turn_relation = match exact_str(
        require_present(map, "turn_relation", "untap step condition")?,
        "untap step turn_relation",
    )? {
        "subject_controller" => TurnRelation::SubjectController,
        "other_player" => TurnRelation::OtherPlayer,
        other => {
            return Err(LoweringError::native(format!(
                "unsupported untap step turn_relation {other:?}"
            )));
        }
    };

    Ok((source_must_be_untapped, turn_relation))
}

fn parse_instruction(value: &Value) -> LoweringResult<InstructionKind> {
    let map = value
        .as_object()
        .ok_or_else(|| LoweringError::native("untap step instruction must be an object"))?;
    reject_unknown_keys(map, INSTRUCTION_KEYS, "untap step instruction")?;

    let kind = exact_str(
        require_present(map, "kind", "untap step instruction")?,
        "untap step instruction.kind",
    )?;
    let maximum = map.get("maximum").unwrap_or(&Value::Null);

    match kind {
        "prohibition" => {
            if !maximum.is_null() {
                return Err(LoweringError::native(
                    "untap step prohibition instruction must have null maximum",
                ));
            }
            Ok(InstructionKind::Prohibition)
        }
        "optional" => {
            if !maximum.is_null() {
                return Err(LoweringError::native(
                    "untap step optional instruction must have null maximum",
                ));
            }
            Ok(InstructionKind::Optional)
        }
        "additional" => {
            if !maximum.is_null() {
                return Err(LoweringError::native(
                    "untap step additional instruction must have null maximum",
                ));
            }
            Ok(InstructionKind::Additional)
        }
        "limit" => {
            let max = exact_u16(maximum, "untap step instruction.maximum")?;
            if max == 0 {
                return Err(LoweringError::native(
                    "untap step limit instruction.maximum must be at least 1",
                ));
            }
            Ok(InstructionKind::Limit(max))
        }
        other => Err(LoweringError::native(format!(
            "unsupported untap step instruction kind {other:?}"
        ))),
    }
}

fn is_trivial_battlefield_predicate(predicate: &ObjectPredicate) -> bool {
    let default = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        ..ObjectPredicate::default()
    };
    predicate == &default
}

fn parse_subject(
    value: &Value,
    schema_version: u16,
) -> LoweringResult<(SubjectRelation, ControllerRelation, Option<ObjectPredicate>)> {
    let map = value
        .as_object()
        .ok_or_else(|| LoweringError::native("untap step subject must be an object"))?;
    reject_unknown_keys(map, SUBJECT_KEYS, "untap step subject")?;

    let relation = match exact_str(
        require_present(map, "relation", "untap step subject")?,
        "untap step subject.relation",
    )? {
        "source" => SubjectRelation::Source,
        "attached_object" => SubjectRelation::AttachedObject,
        "query" => SubjectRelation::Query,
        other => {
            return Err(LoweringError::native(format!(
                "unsupported untap step subject.relation {other:?}"
            )));
        }
    };

    let controller_relation = parse_controller_relation(
        exact_str(
            require_present(map, "controller_relation", "untap step subject")?,
            "untap step subject.controller_relation",
        )?,
        "untap step subject",
    )?;

    let raw_predicate = map.get("predicate").unwrap_or(&Value::Null);
    let predicate = if raw_predicate.is_null() {
        None
    } else {
        let controller_override =
            (controller_relation != ControllerRelation::Any).then_some(controller_relation);
        Some(lower_object_predicate_ext(
            raw_predicate,
            None,
            controller_override,
            None,
            schema_version,
            true,
            true,
            true,
        )?)
    };

    Ok((relation, controller_relation, predicate))
}

fn parse_public_condition(
    value: &Value,
    schema_version: u16,
) -> LoweringResult<UntapPublicCondition> {
    let envelope = value
        .as_object()
        .ok_or_else(|| LoweringError::native("untap step public_condition must be an object"))?;
    reject_unknown_keys(
        envelope,
        PUBLIC_CONDITION_ENVELOPE_KEYS,
        "untap step public_condition",
    )?;

    let scope = exact_str(
        require_present(envelope, "scope", "untap step public_condition")?,
        "untap step public_condition.scope",
    )?;
    if scope == "subject_controller_not_monarch" {
        if schema_version < 6 || envelope.len() != 2
            || envelope.get("condition") != Some(&serde_json::json!({
                "amount": null,
                "counter_name": null,
                "kind": "controller_is_monarch",
                "schema_version": 1
            }))
        {
            return Err(LoweringError::native("invalid subject-controller monarch exception"));
        }
        return Ok(UntapPublicCondition::SubjectControllerNotMonarch);
    }
    let controller = match scope {
        "any_opponent" => ControllerRelation::Opponent,
        "source_controller" => ControllerRelation::ContextController,
        other => {
            return Err(LoweringError::native(format!(
                "unsupported untap step public_condition scope {other:?}"
            )));
        }
    };

    let cond = require_present(envelope, "condition", "untap step public_condition")?
        .as_object()
        .ok_or_else(|| {
            LoweringError::native("untap step public_condition.condition must be an object")
        })?;

    let kind = exact_str(
        require_present(cond, "kind", "untap step public_condition.condition")?,
        "untap step public_condition.condition.kind",
    )?;

    match kind {
        "query_count_at_least" => {
            reject_unknown_keys(
                cond,
                QUERY_COUNT_AT_LEAST_KEYS,
                "untap step query_count_at_least condition",
            )?;
            let cond_version = exact_u32(
                require_present(cond, "schema_version", "query_count_at_least")?,
                "query_count_at_least.schema_version",
            )?;
            if cond_version != 2 {
                return Err(LoweringError::native(format!(
                    "unsupported untap step query_count_at_least schema_version {cond_version}"
                )));
            }
            if !cond.get("counter_name").unwrap_or(&Value::Null).is_null() {
                return Err(LoweringError::native(
                    "untap step query_count_at_least does not support counter_name",
                ));
            }
            if !cond.get("predicate").unwrap_or(&Value::Null).is_null() {
                return Err(LoweringError::native(
                    "untap step query_count_at_least requires null predicate when quantity is present",
                ));
            }
            let min_count = exact_u32(
                require_present(cond, "amount", "query_count_at_least")?,
                "query_count_at_least.amount",
            )?;
            if min_count == 0 {
                return Err(LoweringError::native(
                    "untap step query_count_at_least amount must be at least 1",
                ));
            }

            let quantity = require_present(cond, "quantity", "query_count_at_least")?
                .as_object()
                .ok_or_else(|| {
                    LoweringError::native(
                        "untap step query_count_at_least quantity must be an object",
                    )
                })?;
            reject_unknown_keys(quantity, QUANTITY_KEYS, "untap step condition quantity")?;
            if !is_version_one(quantity.get("schema_version").unwrap_or(&Value::Null)) {
                return Err(LoweringError::native(
                    "untap step condition quantity requires schema_version 1",
                ));
            }
            let quantity_scope = exact_str(
                require_present(quantity, "scope", "untap step condition quantity")?,
                "untap step condition quantity.scope",
            )?;
            if quantity_scope != "controller_zone" {
                return Err(LoweringError::native(format!(
                    "unsupported untap step condition quantity scope {quantity_scope:?}"
                )));
            }
            if !quantity
                .get("counter_name")
                .unwrap_or(&Value::Null)
                .is_null()
            {
                return Err(LoweringError::native(
                    "untap step condition quantity does not support counter_name",
                ));
            }
            let exclude_attached = exact_bool(
                quantity
                    .get("exclude_attached_object")
                    .unwrap_or(&Value::Bool(false)),
                "untap step condition quantity.exclude_attached_object",
            )?;
            if exclude_attached {
                return Err(LoweringError::native(
                    "untap step condition quantity does not support exclude_attached_object",
                ));
            }
            let exclude_self = exact_bool(
                quantity
                    .get("exclude_source")
                    .unwrap_or(&Value::Bool(false)),
                "untap step condition quantity.exclude_source",
            )?;
            let raw_query = require_present(quantity, "query", "untap step condition quantity")?;
            let predicate = lower_object_predicate_ext(
                raw_query,
                None,
                Some(controller),
                Some(exclude_self),
                schema_version,
                true,
                true,
                true,
            )?;

            Ok(UntapPublicCondition::MatchingObjectCountAtLeast {
                predicate,
                min_count,
                exclude_self,
            })
        }
        "controller_is_monarch" => Err(LoweringError::native(
            "untap step controller_is_monarch condition is not supported by UntapStepRule",
        )),
        "public_fact_at_least" => Err(LoweringError::native(
            "untap step public_fact_at_least condition is not supported by UntapStepRule",
        )),
        "source_counter_at_least" => Err(LoweringError::native(
            "untap step source_counter_at_least condition is not supported by UntapStepRule",
        )),
        other => Err(LoweringError::native(format!(
            "unsupported untap step public_condition kind {other:?}"
        ))),
    }
}

fn build_subject(
    relation: SubjectRelation,
    predicate: Option<ObjectPredicate>,
) -> LoweringResult<UntapSubject> {
    match relation {
        SubjectRelation::Source => {
            if let Some(pred) = predicate {
                if !is_trivial_battlefield_predicate(&pred) {
                    return Err(LoweringError::native(
                        "untap step source subject does not accept extra predicate filters",
                    ));
                }
            }
            Ok(UntapSubject::Source)
        }
        SubjectRelation::AttachedObject => Ok(UntapSubject::AttachedObject { filter: predicate }),
        SubjectRelation::Query => {
            let pred = predicate.ok_or_else(|| {
                LoweringError::native("untap step query subject requires a predicate")
            })?;
            Ok(UntapSubject::Query { predicate: pred })
        }
    }
}

/// Lower a single `participation.untap-step.*.v1` handler object into a validated [`UntapStepRule`].
pub(crate) fn lower_untap_step_handler(
    handler: &Value,
    schema_version: u16,
) -> LoweringResult<UntapStepRule> {
    if schema_version < 6 {
        return Err(LoweringError::native(
            "static untap-step participation rules require artifact schema v6",
        ));
    }

    let map = handler
        .as_object()
        .ok_or_else(|| LoweringError::native("untap step handler must be an object"))?;

    let handler_id = exact_str(
        require_present(map, "handler_id", "untap step handler")?,
        "untap step handler_id",
    )?;

    if handler_id == HANDLER_CHOOSE_TYPE {
        reject_unknown_keys(
            map,
            CHOOSE_TYPE_HANDLER_KEYS,
            "untap step choose-type handler",
        )?;
        if !is_version_one(map.get("schema_version").unwrap_or(&Value::Null)) {
            return Err(LoweringError::native(
                "untap step choose-type handler requires schema_version 1",
            ));
        }
        let event = exact_str(
            require_present(map, "event", "untap step choose-type handler")?,
            "untap step choose-type handler event",
        )?;
        if event != UNTAP_STEP_EVENT {
            return Err(LoweringError::native(format!(
                "untap step handler event must be {UNTAP_STEP_EVENT:?}, got {event:?}"
            )));
        }
        let source_must_be_untapped = parse_source_state(require_present(
            map,
            "source_state",
            "untap step choose-type handler",
        )?)?;
        let raw_choices = require_present(map, "choose_types", "untap step choose-type handler")?
            .as_array()
            .ok_or_else(|| {
                LoweringError::native("untap step choose_types must be an array of card types")
            })?;
        let mut choices = Vec::with_capacity(raw_choices.len());
        for entry in raw_choices {
            let name = exact_str(entry, "untap step choose_types entry")?;
            choices.push(parse_card_type(name)?);
        }
        let rule = UntapStepRule::new(UntapStepRuleKind::ChooseType {
            choices,
            source_must_be_untapped,
        });
        rule.validate()
            .map_err(|err| LoweringError::native(err.detail))?;
        return Ok(rule);
    }

    let allowed_keys = match handler_id {
        HANDLER_STATIC | HANDLER_OPTIONAL_SOURCE | HANDLER_FIXED_SELECTION_LIMIT => {
            BASE_HANDLER_KEYS
        }
        HANDLER_CONDITIONAL => CONDITIONAL_HANDLER_KEYS,
        other => {
            return Err(LoweringError::native(format!(
                "unsupported untap step handler_id {other:?}"
            )));
        }
    };
    reject_unknown_keys(map, allowed_keys, "untap step handler")?;

    if !is_version_one(map.get("schema_version").unwrap_or(&Value::Null)) {
        return Err(LoweringError::native(
            "untap step handler requires schema_version 1",
        ));
    }

    let event = exact_str(
        require_present(map, "event", "untap step handler")?,
        "untap step handler event",
    )?;
    if event != UNTAP_STEP_EVENT {
        return Err(LoweringError::native(format!(
            "untap step handler event must be {UNTAP_STEP_EVENT:?}, got {event:?}"
        )));
    }

    let (source_must_be_untapped, turn_relation) =
        parse_condition(require_present(map, "condition", "untap step handler")?)?;
    let instruction =
        parse_instruction(require_present(map, "instruction", "untap step handler")?)?;
    let (subject_relation, controller_relation, subject_predicate) = parse_subject(
        require_present(map, "subject", "untap step handler")?,
        schema_version,
    )?;

    let rule_kind = match handler_id {
        HANDLER_STATIC => match (instruction, turn_relation) {
            (InstructionKind::Prohibition, TurnRelation::SubjectController) => {
                match subject_relation {
                    SubjectRelation::AttachedObject => UntapStepRuleKind::ProhibitAttached {
                        filter: subject_predicate,
                        source_must_be_untapped,
                    },
                    SubjectRelation::Source => {
                        if let Some(pred) = subject_predicate {
                            if !is_trivial_battlefield_predicate(&pred) {
                                return Err(LoweringError::native(
                                    "untap step prohibit_source does not accept extra predicate filters",
                                ));
                            }
                        }
                        UntapStepRuleKind::ProhibitSource {
                            source_must_be_untapped,
                        }
                    }
                    SubjectRelation::Query => {
                        let predicate = subject_predicate.ok_or_else(|| {
                            LoweringError::native(
                                "untap step prohibit_query requires a subject predicate",
                            )
                        })?;
                        UntapStepRuleKind::ProhibitQuery {
                            predicate,
                            source_must_be_untapped,
                        }
                    }
                }
            }
            (InstructionKind::Additional, TurnRelation::OtherPlayer) => {
                let subject = build_subject(subject_relation, subject_predicate)?;
                UntapStepRuleKind::AdditionalOtherPlayer {
                    subject,
                    source_must_be_untapped,
                }
            }
            _ => {
                return Err(LoweringError::native(
                    "unsupported instruction/turn_relation pair for participation.untap-step.static.v1",
                ));
            }
        },
        HANDLER_OPTIONAL_SOURCE => {
            if instruction != InstructionKind::Optional
                || turn_relation != TurnRelation::SubjectController
                || subject_relation != SubjectRelation::Source
            {
                return Err(LoweringError::native(
                    "participation.untap-step.optional-source.v1 requires optional/subject_controller/source",
                ));
            }
            if let Some(pred) = subject_predicate {
                let mut check = pred;
                if controller_relation == ControllerRelation::ContextController
                    && check.controller == ControllerRelation::ContextController
                {
                    check.controller = ControllerRelation::Any;
                }
                if !is_trivial_battlefield_predicate(&check) {
                    return Err(LoweringError::native(
                        "untap step optional_source does not accept extra predicate filters",
                    ));
                }
            }
            UntapStepRuleKind::OptionalSource {
                source_must_be_untapped,
            }
        }
        HANDLER_FIXED_SELECTION_LIMIT => {
            let InstructionKind::Limit(max) = instruction else {
                return Err(LoweringError::native(
                    "participation.untap-step.fixed-selection-limit.v1 requires limit instruction",
                ));
            };
            if turn_relation != TurnRelation::SubjectController
                || subject_relation != SubjectRelation::Query
            {
                return Err(LoweringError::native(
                    "participation.untap-step.fixed-selection-limit.v1 requires subject_controller/query",
                ));
            }
            let predicate = subject_predicate.filter(|p| !is_trivial_battlefield_predicate(p));
            UntapStepRuleKind::FixedSelectionLimit {
                max,
                predicate,
                source_must_be_untapped,
            }
        }
        HANDLER_CONDITIONAL => {
            if instruction != InstructionKind::Prohibition
                || turn_relation != TurnRelation::SubjectController
            {
                return Err(LoweringError::native(
                    "participation.untap-step.conditional.v1 only lowers prohibition/subject_controller rules",
                ));
            }
            if subject_relation == SubjectRelation::Query {
                return Err(LoweringError::native(
                    "participation.untap-step.conditional.v1 does not support query subjects",
                ));
            }
            let subject = build_subject(subject_relation, subject_predicate)?;
            let condition = parse_public_condition(
                require_present(map, "public_condition", "untap step conditional handler")?,
                schema_version,
            )?;
            UntapStepRuleKind::Conditional {
                subject,
                condition,
                source_must_be_untapped,
            }
        }
        _ => unreachable!("handler_id already validated"),
    };

    let rule = UntapStepRule::new(rule_kind);
    rule.validate()
        .map_err(|err| LoweringError::native(err.detail))?;
    Ok(rule)
}

/// Lower an `untap.step` [`AbilityIR`] into a validated [`UntapStepRule`].
///
/// Returns `Ok(None)` when `ability.event != "untap.step"`.
pub(crate) fn lower_untap_step_rule(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<UntapStepRule>> {
    if ability.event != UNTAP_STEP_EVENT {
        return Ok(None);
    }
    if ability.active_zone != "battlefield" {
        return Err(LoweringError::native(format!(
            "untap.step rule requires active_zone \"battlefield\", got {:?}",
            ability.active_zone
        )));
    }
    if !ability.effects.is_empty()
        || ability.cost_schema.is_some()
        || ability.target_schema.is_some()
        || ability.event_condition.is_some()
        || ability.trigger_limit.is_some()
        || ability.destination.is_some()
    {
        return Err(LoweringError::native(
            "untap.step static participation ability must not carry effects, costs, targets, or trigger fields",
        ));
    }
    if ability.handlers.len() != 1 {
        return Err(LoweringError::native(format!(
            "untap.step ability requires exactly 1 handler, got {}",
            ability.handlers.len()
        )));
    }

    lower_untap_step_handler(&ability.handlers[0], ctx.schema_version).map(Some)
}

#[cfg(test)]
mod tests {
    use super::*;
    use _np_rules_native::game::artifacts::CardType;
    use _np_rules_native::game::artifacts::untap_rule::{UntapStepEffect, UntapTurnRelation};
    use serde_json::json;

    fn trivial_battlefield_pred() -> Value {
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
            "subtypes_all": [],
            "supertypes_all": [],
            "tapped": null,
            "token": null,
            "types_all": [],
            "types_any": [],
            "zones": ["battlefield"]
        })
    }

    fn creature_battlefield_pred() -> Value {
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
            "subtypes_all": [],
            "supertypes_all": [],
            "tapped": null,
            "token": null,
            "types_all": ["creature"],
            "types_any": [],
            "zones": ["battlefield"]
        })
    }

    fn make_ability(handler: Value) -> AbilityIR {
        AbilityIR {
            event: UNTAP_STEP_EVENT.to_string(),
            active_zone: "battlefield".to_string(),
            handlers: vec![handler],
            ..AbilityIR::default()
        }
    }

    #[test]
    fn lowers_waterknot_prohibit_attached() {
        let handler = json!({
            "condition": { "source_state": "any", "turn_relation": "subject_controller" },
            "event": "untap.step",
            "handler_id": "participation.untap-step.static.v1",
            "instruction": { "kind": "prohibition", "maximum": null },
            "schema_version": 1,
            "subject": {
                "controller_relation": "any",
                "predicate": creature_battlefield_pred(),
                "relation": "attached_object"
            }
        });
        let rule = lower_untap_step_handler(&handler, 6).expect("lower Waterknot");
        assert_eq!(rule.handler_id(), HANDLER_STATIC);
        assert_eq!(rule.effect(), UntapStepEffect::Prohibit);
        assert_eq!(rule.turn_relation(), UntapTurnRelation::SubjectController);
        assert!(!rule.source_must_be_untapped());
        match rule.rule {
            UntapStepRuleKind::ProhibitAttached { filter, .. } => {
                let pred = filter.expect("creature filter");
                assert_eq!(pred.zones, vec![Zone::Battlefield]);
                assert_eq!(pred.types_all, vec![CardType::Creature]);
            }
            other => panic!("expected ProhibitAttached, got {other:?}"),
        }
    }

    #[test]
    fn lowers_jasconian_isle_prohibit_source() {
        let handler = json!({
            "condition": { "source_state": "any", "turn_relation": "subject_controller" },
            "event": "untap.step",
            "handler_id": "participation.untap-step.static.v1",
            "instruction": { "kind": "prohibition", "maximum": null },
            "schema_version": 1,
            "subject": {
                "controller_relation": "any",
                "predicate": trivial_battlefield_pred(),
                "relation": "source"
            }
        });
        let rule = lower_untap_step_handler(&handler, 6).expect("lower Jasconian Isle");
        assert_eq!(
            rule.rule,
            UntapStepRuleKind::ProhibitSource {
                source_must_be_untapped: false
            }
        );
    }

    #[test]
    fn lowers_prohibit_query() {
        let handler = json!({
            "condition": { "source_state": "any", "turn_relation": "subject_controller" },
            "event": "untap.step",
            "handler_id": "participation.untap-step.static.v1",
            "instruction": { "kind": "prohibition", "maximum": null },
            "schema_version": 1,
            "subject": {
                "controller_relation": "any",
                "predicate": creature_battlefield_pred(),
                "relation": "query"
            }
        });
        let rule = lower_untap_step_handler(&handler, 6).expect("lower ProhibitQuery");
        assert!(matches!(rule.rule, UntapStepRuleKind::ProhibitQuery { .. }));
    }

    #[test]
    fn lowers_drumbellower_and_benders_waterskin_additional() {
        let drumbellower = json!({
            "condition": { "source_state": "any", "turn_relation": "other_player" },
            "event": "untap.step",
            "handler_id": "participation.untap-step.static.v1",
            "instruction": { "kind": "additional", "maximum": null },
            "schema_version": 1,
            "subject": {
                "controller_relation": "source_controller",
                "predicate": creature_battlefield_pred(),
                "relation": "query"
            }
        });
        let rule = lower_untap_step_handler(&drumbellower, 6).expect("lower Drumbellower");
        assert_eq!(rule.effect(), UntapStepEffect::Additional);
        assert_eq!(rule.turn_relation(), UntapTurnRelation::OtherPlayer);
        match rule.rule {
            UntapStepRuleKind::AdditionalOtherPlayer {
                subject: UntapSubject::Query { predicate },
                ..
            } => {
                assert_eq!(predicate.controller, ControllerRelation::ContextController);
                assert_eq!(predicate.types_all, vec![CardType::Creature]);
            }
            other => panic!("expected AdditionalOtherPlayer Query, got {other:?}"),
        }

        let waterskin = json!({
            "condition": { "source_state": "any", "turn_relation": "other_player" },
            "event": "untap.step",
            "handler_id": "participation.untap-step.static.v1",
            "instruction": { "kind": "additional", "maximum": null },
            "schema_version": 1,
            "subject": {
                "controller_relation": "any",
                "predicate": trivial_battlefield_pred(),
                "relation": "source"
            }
        });
        let rule = lower_untap_step_handler(&waterskin, 6).expect("lower Bender's Waterskin");
        assert_eq!(
            rule.rule,
            UntapStepRuleKind::AdditionalOtherPlayer {
                subject: UntapSubject::Source,
                source_must_be_untapped: false,
            }
        );
    }

    #[test]
    fn lowers_tawnoss_coffin_optional_source() {
        let handler = json!({
            "condition": { "source_state": "any", "turn_relation": "subject_controller" },
            "event": "untap.step",
            "handler_id": "participation.untap-step.optional-source.v1",
            "instruction": { "kind": "optional", "maximum": null },
            "schema_version": 1,
            "subject": {
                "controller_relation": "source_controller",
                "predicate": trivial_battlefield_pred(),
                "relation": "source"
            }
        });
        let rule = lower_untap_step_handler(&handler, 6).expect("lower Tawnos's Coffin");
        assert_eq!(rule.handler_id(), HANDLER_OPTIONAL_SOURCE);
        assert_eq!(rule.effect(), UntapStepEffect::Optional);
        assert_eq!(
            rule.rule,
            UntapStepRuleKind::OptionalSource {
                source_must_be_untapped: false
            }
        );

        let mut with_extra_filter = handler.clone();
        with_extra_filter["subject"]["predicate"] = creature_battlefield_pred();
        assert!(lower_untap_step_handler(&with_extra_filter, 6).is_err());

        let mut with_opponent = handler;
        with_opponent["subject"]["controller_relation"] = json!("opponent");
        assert!(lower_untap_step_handler(&with_opponent, 6).is_err());
    }

    #[test]
    fn lowers_static_orb_fixed_selection_limit() {
        let handler = json!({
            "condition": { "source_state": "untapped", "turn_relation": "subject_controller" },
            "event": "untap.step",
            "handler_id": "participation.untap-step.fixed-selection-limit.v1",
            "instruction": { "kind": "limit", "maximum": 2 },
            "schema_version": 1,
            "subject": {
                "controller_relation": "any",
                "predicate": trivial_battlefield_pred(),
                "relation": "query"
            }
        });
        let rule = lower_untap_step_handler(&handler, 6).expect("lower Static Orb");
        assert_eq!(rule.handler_id(), HANDLER_FIXED_SELECTION_LIMIT);
        assert_eq!(rule.effect(), UntapStepEffect::Limit { max: 2 });
        assert!(rule.source_must_be_untapped());
        assert_eq!(
            rule.rule,
            UntapStepRuleKind::FixedSelectionLimit {
                max: 2,
                predicate: None,
                source_must_be_untapped: true,
            }
        );
    }

    #[test]
    fn lowers_winters_rest_and_alirios_conditional() {
        let winters_rest = json!({
            "condition": { "source_state": "any", "turn_relation": "subject_controller" },
            "event": "untap.step",
            "handler_id": "participation.untap-step.conditional.v1",
            "instruction": { "kind": "prohibition", "maximum": null },
            "public_condition": {
                "condition": {
                    "amount": 1,
                    "counter_name": null,
                    "kind": "query_count_at_least",
                    "predicate": null,
                    "quantity": {
                        "counter_name": null,
                        "exclude_attached_object": false,
                        "exclude_source": true,
                        "query": {
                            "colors_all": [],
                            "colors_any": [],
                            "controller": null,
                            "exclude_ref": null,
                            "excluded_types": [],
                            "include_phased_out": false,
                            "keywords_all": [],
                            "known_to_actor": null,
                            "owner": null,
                            "subtypes_all": [],
                            "supertypes_all": ["snow"],
                            "tapped": null,
                            "token": null,
                            "types_all": [],
                            "types_any": [],
                            "zones": ["battlefield"]
                        },
                        "schema_version": 1,
                        "scope": "controller_zone"
                    },
                    "schema_version": 2
                },
                "scope": "source_controller"
            },
            "schema_version": 1,
            "subject": {
                "controller_relation": "any",
                "predicate": creature_battlefield_pred(),
                "relation": "attached_object"
            }
        });
        let rule = lower_untap_step_handler(&winters_rest, 6).expect("lower Winter's Rest");
        assert_eq!(rule.handler_id(), HANDLER_CONDITIONAL);
        match rule.rule {
            UntapStepRuleKind::Conditional {
                subject: UntapSubject::AttachedObject { .. },
                condition:
                    UntapPublicCondition::MatchingObjectCountAtLeast {
                        predicate,
                        min_count,
                        exclude_self,
                    },
                ..
            } => {
                assert_eq!(min_count, 1);
                assert!(exclude_self);
                assert_eq!(predicate.controller, ControllerRelation::ContextController);
                assert_eq!(predicate.supertypes_all, vec!["snow"]);
            }
            other => panic!("expected Conditional AttachedObject, got {other:?}"),
        }

        let alirios = json!({
            "condition": { "source_state": "any", "turn_relation": "subject_controller" },
            "event": "untap.step",
            "handler_id": "participation.untap-step.conditional.v1",
            "instruction": { "kind": "prohibition", "maximum": null },
            "public_condition": {
                "condition": {
                    "amount": 1,
                    "counter_name": null,
                    "kind": "query_count_at_least",
                    "predicate": null,
                    "quantity": {
                        "counter_name": null,
                        "exclude_attached_object": false,
                        "exclude_source": false,
                        "query": {
                            "colors_all": [],
                            "colors_any": [],
                            "controller": null,
                            "exclude_ref": null,
                            "excluded_types": [],
                            "include_phased_out": false,
                            "keywords_all": [],
                            "known_to_actor": null,
                            "owner": null,
                            "subtypes_all": ["reflection"],
                            "supertypes_all": [],
                            "tapped": null,
                            "token": null,
                            "types_all": [],
                            "types_any": [],
                            "zones": ["battlefield"]
                        },
                        "schema_version": 1,
                        "scope": "controller_zone"
                    },
                    "schema_version": 2
                },
                "scope": "source_controller"
            },
            "schema_version": 1,
            "subject": {
                "controller_relation": "any",
                "predicate": trivial_battlefield_pred(),
                "relation": "source"
            }
        });
        let rule = lower_untap_step_handler(&alirios, 6).expect("lower Alirios");
        assert!(matches!(
            rule.rule,
            UntapStepRuleKind::Conditional {
                subject: UntapSubject::Source,
                ..
            }
        ));
    }

    #[test]
    fn lowers_storage_matrix_choose_type_and_rejects_invalid() {
        let storage_matrix = json!({
            "choose_types": ["artifact", "creature", "land"],
            "event": "untap.step",
            "handler_id": "participation.untap-step.choose-type.v1",
            "schema_version": 1,
            "source_state": "untapped"
        });
        let rule = lower_untap_step_handler(&storage_matrix, 6).expect("lower Storage Matrix");
        assert_eq!(rule.handler_id(), HANDLER_CHOOSE_TYPE);
        assert_eq!(rule.effect(), UntapStepEffect::ChooseType);
        assert_eq!(rule.turn_relation(), UntapTurnRelation::SubjectController);
        assert!(rule.source_must_be_untapped());
        assert_eq!(
            rule.rule,
            UntapStepRuleKind::ChooseType {
                choices: vec![CardType::Artifact, CardType::Creature, CardType::Land],
                source_must_be_untapped: true,
            }
        );

        // Adjacent rejects: schema < 6, single choice, duplicate choice, non-permanent type,
        // unsupported source_state, extra key.
        assert!(lower_untap_step_handler(&storage_matrix, 5).is_err());

        let mut single = storage_matrix.clone();
        single["choose_types"] = json!(["artifact"]);
        assert!(lower_untap_step_handler(&single, 6).is_err());

        let mut duplicate = storage_matrix.clone();
        duplicate["choose_types"] = json!(["artifact", "artifact"]);
        assert!(lower_untap_step_handler(&duplicate, 6).is_err());

        let mut non_permanent = storage_matrix.clone();
        non_permanent["choose_types"] = json!(["artifact", "instant"]);
        assert!(lower_untap_step_handler(&non_permanent, 6).is_err());

        let mut bad_state = storage_matrix.clone();
        bad_state["source_state"] = json!("tapped");
        assert!(lower_untap_step_handler(&bad_state, 6).is_err());

        let mut extra_key = storage_matrix;
        extra_key
            .as_object_mut()
            .unwrap()
            .insert("extra".to_string(), json!(true));
        assert!(lower_untap_step_handler(&extra_key, 6).is_err());
    }

    #[test]
    fn fails_closed_on_monarch_public_fact_and_quest_counter() {
        let bombur = json!({
            "condition": { "source_state": "any", "turn_relation": "subject_controller" },
            "event": "untap.step",
            "handler_id": "participation.untap-step.conditional.v1",
            "instruction": { "kind": "prohibition", "maximum": null },
            "public_condition": {
                "condition": {
                    "amount": 1,
                    "counter_name": null,
                    "fact": "controller_has_enduring_story",
                    "fact_parameter": null,
                    "kind": "public_fact_at_least",
                    "predicate": null,
                    "quantity": null,
                    "schema_version": 4
                },
                "scope": "source_controller_without_enduring_story"
            },
            "schema_version": 1,
            "subject": {
                "controller_relation": "any",
                "predicate": trivial_battlefield_pred(),
                "relation": "source"
            }
        });
        assert!(lower_untap_step_handler(&bombur, 6).is_err());

        let monarch = json!({
            "condition": { "source_state": "any", "turn_relation": "subject_controller" },
            "event": "untap.step",
            "handler_id": "participation.untap-step.conditional.v1",
            "instruction": { "kind": "prohibition", "maximum": null },
            "public_condition": {
                "condition": {
                    "amount": null,
                    "counter_name": null,
                    "kind": "controller_is_monarch",
                    "schema_version": 1
                },
                "scope": "subject_controller_not_monarch"
            },
            "schema_version": 1,
            "subject": {
                "controller_relation": "any",
                "predicate": trivial_battlefield_pred(),
                "relation": "source"
            }
        });
        assert!(lower_untap_step_handler(&monarch, 6).is_err());
        let mut attached = monarch;
        attached["subject"]["relation"] = json!("attached_object");
        attached["subject"]["predicate"] = creature_battlefield_pred();
        assert!(matches!(lower_untap_step_handler(&attached, 6).unwrap().rule,
            UntapStepRuleKind::Conditional {
                condition: UntapPublicCondition::SubjectControllerNotMonarch, ..
            }));
        assert!(lower_untap_step_handler(&attached, 5).is_err());
        attached["public_condition"]["condition"]["amount"] = json!(1);
        assert!(lower_untap_step_handler(&attached, 6).is_err());

        let quest = json!({
            "condition": { "source_state": "any", "turn_relation": "other_player" },
            "event": "untap.step",
            "handler_id": "participation.untap-step.conditional.v1",
            "instruction": { "kind": "additional", "maximum": null },
            "public_condition": {
                "condition": {
                    "amount": 4,
                    "counter_name": "quest",
                    "kind": "source_counter_at_least",
                    "schema_version": 1
                },
                "scope": "source_quest_counter_threshold"
            },
            "schema_version": 1,
            "subject": {
                "controller_relation": "source_controller",
                "predicate": creature_battlefield_pred(),
                "relation": "query"
            }
        });
        assert!(lower_untap_step_handler(&quest, 6).is_err());
    }

    #[test]
    fn rejects_non_v6_extra_keys_and_non_untap_events() {
        let handler = json!({
            "condition": { "source_state": "any", "turn_relation": "subject_controller" },
            "event": "untap.step",
            "handler_id": "participation.untap-step.static.v1",
            "instruction": { "kind": "prohibition", "maximum": null },
            "schema_version": 1,
            "subject": {
                "controller_relation": "any",
                "predicate": trivial_battlefield_pred(),
                "relation": "source"
            }
        });
        assert!(lower_untap_step_handler(&handler, 5).is_err());

        let mut with_extra = handler.clone();
        with_extra
            .as_object_mut()
            .unwrap()
            .insert("extra".to_string(), json!(true));
        assert!(lower_untap_step_handler(&with_extra, 6).is_err());

        let record = crate::lowering::input::CardRecord::default();
        let program = crate::lowering::input::CardProgram::default();
        let ctx = LoweringContext::new(&record, &program, 6);
        let non_untap = AbilityIR {
            event: "step.begin".to_string(),
            active_zone: "battlefield".to_string(),
            ..AbilityIR::default()
        };
        assert!(lower_untap_step_rule(&ctx, &non_untap).unwrap().is_none());

        let valid_ability = make_ability(handler);
        assert!(
            lower_untap_step_rule(&ctx, &valid_ability)
                .unwrap()
                .is_some()
        );
    }
}
