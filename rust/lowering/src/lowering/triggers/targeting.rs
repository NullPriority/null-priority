//! `object.became_target` (67 findings / 66 distinct cards) and
//! `player.committed_crime` / `crime.committed` (17 IDs) lowering.
//!
//! Emits typed [`BecameTargetSpec`] -> `Timing::BecameTarget` and typed
//! [`CommittedCrimeSpec`] -> `Timing::CommittedCrime`.

use serde::{Deserialize, Serialize};
use serde_json::Value;

use crate::lowering::context::{LoweringError, LoweringResult};
use crate::lowering::input::AbilityIR;
use crate::lowering::triggers::entry_and_zone::arrivals::{
    COVERAGE_BATCH, COVERAGE_INTERVENING, battlefield_predicate, build_sub, condition_opt,
    flatten_all, is_atom, is_source_controller, non_null_opt, parse_card_type_list,
    parse_string_list, parse_usage_limit,
};
use _np_rules_native::game::artifacts::object_predicate::{ControllerRelation, ObjectPredicate};
use _np_rules_native::game::artifacts::trigger::{PlayerRelation, TriggerEvent};
use _np_rules_native::game::events::{
    BecameTargetSubject as RuntimeBecameTargetSubject, SourceRoster,
    StackKindFilter as RuntimeStackKindFilter, Subscription, Timing, UsageLimit,
};

// ---------------------------------------------------------------------------
// Public hook entrypoint (called by `lowering/triggers/mod.rs`)
// ---------------------------------------------------------------------------

/// Hook for `object.became_target` inside `lowering/triggers.rs`.
///
/// Parses the full typed [`BecameTargetSpec`] and lowers it to
/// `Timing::BecameTarget`.
pub(crate) fn lower_became_target_hook(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKindPlaceholder>> {
    if ability.event != "object.became_target" {
        return Ok(None);
    }
    let spec = parse_became_target_spec(schema_version, ability)?;
    let sub = spec.to_runtime_subscription()?;
    let event = TriggerEvent::Subscription(sub);
    if !event.is_closed() {
        return Ok(None);
    }
    Ok(Some(
        _np_rules_native::game::artifacts::AbilityKind::Triggered { event },
    ))
}

/// Hook for `player.committed_crime` / `crime.committed` inside `lowering/triggers/mod.rs`.
///
/// Parses the typed [`CommittedCrimeSpec`] and lowers it to `Timing::CommittedCrime`.
pub(crate) fn lower_committed_crime_hook(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<Option<AbilityKindPlaceholder>> {
    if !matches!(
        ability.event.as_str(),
        "player.committed_crime" | "crime.committed"
    ) {
        return Ok(None);
    }
    let spec = parse_committed_crime_spec(schema_version, ability)?;
    let sub = spec.to_runtime_subscription()?;
    let event = TriggerEvent::Subscription(sub);
    if !event.is_closed() {
        return Ok(None);
    }
    Ok(Some(
        _np_rules_native::game::artifacts::AbilityKind::Triggered { event },
    ))
}

/// Marker type kept strictly for hook signature clarity on fail-closed-only events
/// (`object.became_target` and `object.enter_graveyard`), since those events
/// always return `Err` until the runtime adds their `Timing` variants.
pub(crate) type AbilityKindPlaceholder = _np_rules_native::game::artifacts::AbilityKind;

// ---------------------------------------------------------------------------
// 1. `object.became_target` typed spec (67 findings / 66 distinct cards)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum StackKindFilter {
    Spell,
    SpellCopy,
    ActivatedAbility,
    ActivatedAbilityCopy,
    TriggeredAbility,
    TriggeredAbilityCopy,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub(crate) enum BecameTargetSubject {
    /// `card eq $source.ref` (*Tar Pit Warrior*, *Shimmering Glasskite*).
    Source,
    /// `source_attachment_target_ref eq $context.card`.
    AttachedObject,
    /// Filtered permanent subject (e.g. creature/planeswalker/spirit/sliver you control).
    Predicate {
        #[serde(default)]
        exclude_source: bool,
        predicate: ObjectPredicate,
    },
    /// Exact disjunction such as self OR controlled Spirit.
    AnyOf { branches: Vec<BecameTargetSubject> },
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum BecameTargetFrequency {
    EachOccurrence,
    FirstTimeEachTurn,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub(crate) struct BecameTargetSpec {
    pub(crate) source_zone: SourceRoster,
    pub(crate) subject: BecameTargetSubject,
    #[serde(default)]
    pub(crate) stack_controller: PlayerRelation,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub(crate) stack_kinds: Vec<StackKindFilter>,
    pub(crate) frequency: BecameTargetFrequency,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) limit: Option<UsageLimit>,
}

impl BecameTargetSpec {
    pub(crate) fn to_runtime_timing(&self) -> Timing {
        Timing::BecameTarget {
            subject: self.subject.to_runtime(),
            stack_controller: self.stack_controller,
            stack_kinds: self
                .stack_kinds
                .iter()
                .map(|kind| kind.to_runtime())
                .collect(),
            first_time_each_turn: matches!(self.frequency, BecameTargetFrequency::FirstTimeEachTurn),
        }
    }

    pub(crate) fn to_runtime_subscription(&self) -> LoweringResult<Subscription> {
        build_sub(self.source_zone, self.to_runtime_timing(), false, self.limit)
    }

    pub(crate) fn missing_runtime_diagnostic(&self) -> String {
        format!(
            "object.became_target trigger requires Timing::BecameTarget (source={:?}, stack_controller={:?}, stack_kinds={}, frequency={:?})",
            self.source_zone,
            self.stack_controller,
            self.stack_kinds.len(),
            self.frequency,
        )
    }
}

impl StackKindFilter {
    pub(crate) fn to_runtime(&self) -> RuntimeStackKindFilter {
        match self {
            Self::Spell => RuntimeStackKindFilter::Spell,
            Self::SpellCopy => RuntimeStackKindFilter::SpellCopy,
            Self::ActivatedAbility => RuntimeStackKindFilter::ActivatedAbility,
            Self::ActivatedAbilityCopy => RuntimeStackKindFilter::ActivatedAbilityCopy,
            Self::TriggeredAbility => RuntimeStackKindFilter::TriggeredAbility,
            Self::TriggeredAbilityCopy => RuntimeStackKindFilter::TriggeredAbilityCopy,
        }
    }
}

impl BecameTargetSubject {
    pub(crate) fn to_runtime(&self) -> RuntimeBecameTargetSubject {
        match self {
            Self::Source => RuntimeBecameTargetSubject::Source,
            Self::AttachedObject => RuntimeBecameTargetSubject::AttachedObject,
            Self::Predicate {
                exclude_source,
                predicate,
            } => RuntimeBecameTargetSubject::Predicate {
                exclude_source: *exclude_source,
                predicate: predicate.clone(),
            },
            Self::AnyOf { branches } => RuntimeBecameTargetSubject::AnyOf {
                branches: branches.iter().map(Self::to_runtime).collect(),
            },
        }
    }
}

/// Parse an `object.became_target` ability into a lossless [`BecameTargetSpec`].
pub(crate) fn parse_became_target_spec(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<BecameTargetSpec> {
    if schema_version < 6 {
        return Err(LoweringError::native(
            "object.became_target lowering requires schema-v6",
        ));
    }
    if ability.event != "object.became_target" {
        return Err(LoweringError::native(format!(
            "expected event `object.became_target`, got `{}`",
            ability.event
        )));
    }
    if ability.active_zone != "battlefield" {
        return Err(LoweringError::native(format!(
            "object.became_target requires active_zone `battlefield`, got `{}`",
            ability.active_zone
        )));
    }
    if ability.has_coverage(COVERAGE_BATCH) || ability.has_coverage(COVERAGE_INTERVENING) {
        return Err(LoweringError::native(
            "object.became_target does not accept batch or intervening coverage flags",
        ));
    }
    let limit = parse_usage_limit(non_null_opt(&ability.trigger_limit))?;
    let condition = condition_opt(ability).ok_or_else(|| {
        LoweringError::native("object.became_target requires a non-null event_condition")
    })?;
    let clauses = flatten_all(condition).ok_or_else(|| {
        LoweringError::native("object.became_target event_condition must be a flat conjunction")
    })?;

    let mut stack_controller: Option<PlayerRelation> = None;
    let mut stack_kinds: Vec<StackKindFilter> = Vec::new();
    let mut subject_clauses: Vec<&Value> = Vec::new();

    for clause in clauses {
        if let Some(val) = is_atom(clause, "stack_controller", "ne") {
            if !is_source_controller(val) || stack_controller.is_some() {
                return Err(LoweringError::native(
                    "unsupported or duplicate stack_controller ne clause on object.became_target",
                ));
            }
            stack_controller = Some(PlayerRelation::Opponent);
        } else if let Some(val) = is_atom(clause, "stack_controller", "eq") {
            if !is_source_controller(val) || stack_controller.is_some() {
                return Err(LoweringError::native(
                    "unsupported or duplicate stack_controller eq clause on object.became_target",
                ));
            }
            stack_controller = Some(PlayerRelation::Controller);
        } else if let Some(val) = is_atom(clause, "stack_kind", "in") {
            if !stack_kinds.is_empty() {
                return Err(LoweringError::native(
                    "duplicate stack_kind clause on object.became_target",
                ));
            }
            stack_kinds = parse_stack_kind_list(val)?;
        } else {
            subject_clauses.push(clause);
        }
    }

    let subject = parse_became_target_subject(&subject_clauses)?;
    let is_first_time_template = ability
        .template_id()
        .is_some_and(|tpl| tpl.starts_with("first-time-targeted-"));
    let frequency = resolve_became_target_frequency(is_first_time_template, limit)?;

    Ok(BecameTargetSpec {
        source_zone: SourceRoster::Battlefield,
        subject,
        stack_controller: stack_controller.unwrap_or(PlayerRelation::Any),
        stack_kinds,
        frequency,
        limit,
    })
}

fn resolve_became_target_frequency(
    is_first_time_template: bool,
    limit: Option<UsageLimit>,
) -> LoweringResult<BecameTargetFrequency> {
    if is_first_time_template
        && limit.is_some_and(|existing| existing != UsageLimit::OncePerTurnLiveIncarnation)
    {
        return Err(LoweringError::native(
            "first-time-targeted-* trigger_limit contradicts first-time-each-turn frequency",
        ));
    }
    if matches!(limit, Some(UsageLimit::OncePerTurnLiveIncarnation)) || is_first_time_template {
        Ok(BecameTargetFrequency::FirstTimeEachTurn)
    } else {
        Ok(BecameTargetFrequency::EachOccurrence)
    }
}

fn parse_became_target_subject(clauses: &[&Value]) -> LoweringResult<BecameTargetSubject> {
    if clauses.is_empty() {
        return Err(LoweringError::native(
            "object.became_target requires at least one subject clause",
        ));
    }
    if clauses.len() == 1 {
        let single = clauses[0];
        if let Some(val) = is_atom(single, "card", "eq")
            && val.as_str() == Some("$source.ref")
        {
            return Ok(BecameTargetSubject::Source);
        }
        if let Some(val) = is_atom(single, "source_attachment_target_ref", "eq")
            && val.as_str() == Some("$context.card")
        {
            return Ok(BecameTargetSubject::AttachedObject);
        }
        if let Some(map) = single.as_object()
            && map.len() == 1
            && let Some(any_arr) = map.get("any").and_then(Value::as_array)
        {
            if any_arr.is_empty() {
                return Err(LoweringError::native(
                    "object.became_target `any` subject branch list must not be empty",
                ));
            }
            let mut branches = Vec::with_capacity(any_arr.len());
            for item in any_arr {
                let inner = flatten_all(item).ok_or_else(|| {
                    LoweringError::native(
                        "object.became_target `any` branch must be a valid conjunction",
                    )
                })?;
                branches.push(parse_became_target_subject(&inner)?);
            }
            return Ok(BecameTargetSubject::AnyOf { branches });
        }
    }

    let mut predicate = battlefield_predicate();
    let mut exclude_source = false;
    let mut saw_filter = false;

    for clause in clauses {
        if let Some(val) = is_atom(clause, "card", "ne") {
            if val.as_str() != Some("$source.ref") {
                return Err(LoweringError::native(
                    "object.became_target `card ne` only supports `$source.ref`",
                ));
            }
            exclude_source = true;
            predicate.exclude_source = true;
            saw_filter = true;
        } else if let Some(val) = is_atom(clause, "controller", "eq") {
            if !is_source_controller(val) {
                return Err(LoweringError::native(
                    "object.became_target `controller eq` only supports `$source.controller`",
                ));
            }
            predicate.controller = ControllerRelation::ContextController;
            saw_filter = true;
        } else if let Some(val) = is_atom(clause, "controller", "ne") {
            if !is_source_controller(val) {
                return Err(LoweringError::native(
                    "object.became_target `controller ne` only supports `$source.controller`",
                ));
            }
            predicate.controller = ControllerRelation::Opponent;
            saw_filter = true;
        } else if let Some(val) = is_atom(clause, "types", "contains_any") {
            predicate.types_any = parse_card_type_list(val)?;
            saw_filter = true;
        } else if let Some(val) = is_atom(clause, "subtypes", "contains_any") {
            predicate.subtypes_any = parse_string_list(val, "subtypes")?;
            saw_filter = true;
        } else {
            return Err(LoweringError::native(format!(
                "unsupported object.became_target subject clause: {clause}"
            )));
        }
    }

    if !saw_filter {
        return Err(LoweringError::native(
            "object.became_target predicate subject had no recognized clauses",
        ));
    }

    Ok(BecameTargetSubject::Predicate {
        exclude_source,
        predicate,
    })
}

fn parse_stack_kind_list(value: &Value) -> LoweringResult<Vec<StackKindFilter>> {
    let arr = value
        .as_array()
        .ok_or_else(|| LoweringError::native("stack_kind `in` value must be an array"))?;
    if arr.is_empty() {
        return Err(LoweringError::native(
            "stack_kind `in` array must not be empty",
        ));
    }
    let mut out = Vec::with_capacity(arr.len());
    for entry in arr {
        let kind = match entry.as_str() {
            Some("spell") => StackKindFilter::Spell,
            Some("spell_copy") => StackKindFilter::SpellCopy,
            Some("activated_ability") => StackKindFilter::ActivatedAbility,
            Some("activated_ability_copy") => StackKindFilter::ActivatedAbilityCopy,
            Some("triggered_ability") => StackKindFilter::TriggeredAbility,
            Some("triggered_ability_copy") => StackKindFilter::TriggeredAbilityCopy,
            _ => {
                return Err(LoweringError::native(format!(
                    "unsupported stack_kind entry: {entry}"
                )));
            }
        };
        if out.contains(&kind) {
            return Err(LoweringError::native(format!(
                "duplicate stack_kind entry: {entry}"
            )));
        }
        out.push(kind);
    }
    Ok(out)
}

// ---------------------------------------------------------------------------
// 2. `player.committed_crime` / `crime.committed` typed spec (17 IDs)
// ---------------------------------------------------------------------------

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub(crate) struct CommittedCrimeSpec {
    pub(crate) source_zone: SourceRoster,
    #[serde(default)]
    pub(crate) actor: PlayerRelation,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub(crate) during_controller_turn: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) limit: Option<UsageLimit>,
}

impl CommittedCrimeSpec {
    pub(crate) fn to_runtime_timing(&self) -> Timing {
        Timing::CommittedCrime {
            actor: self.actor,
            during_controller_turn: self.during_controller_turn,
        }
    }

    pub(crate) fn to_runtime_subscription(&self) -> LoweringResult<Subscription> {
        build_sub(self.source_zone, self.to_runtime_timing(), false, self.limit)
    }
}

/// Parse a `player.committed_crime` or `crime.committed` ability into a
/// lossless [`CommittedCrimeSpec`].
pub(crate) fn parse_committed_crime_spec(
    schema_version: u16,
    ability: &AbilityIR,
) -> LoweringResult<CommittedCrimeSpec> {
    if schema_version < 6 {
        return Err(LoweringError::native(
            "player.committed_crime lowering requires schema-v6",
        ));
    }
    let is_legacy_alias = match ability.event.as_str() {
        "player.committed_crime" => false,
        "crime.committed" => true,
        other => {
            return Err(LoweringError::native(format!(
                "expected event `player.committed_crime` or `crime.committed`, got `{other}`"
            )));
        }
    };
    let source_zone = match ability.active_zone.as_str() {
        "battlefield" => SourceRoster::Battlefield,
        "graveyard" if !is_legacy_alias => SourceRoster::Graveyard,
        other => {
            return Err(LoweringError::native(format!(
                "{} does not support active_zone `{other}`",
                ability.event
            )));
        }
    };
    if ability.has_coverage(COVERAGE_BATCH) || ability.has_coverage(COVERAGE_INTERVENING) {
        return Err(LoweringError::native(format!(
            "{} does not accept batch or intervening coverage flags",
            ability.event
        )));
    }
    let limit = parse_usage_limit(non_null_opt(&ability.trigger_limit))?;

    if is_legacy_alias {
        if condition_opt(ability).is_some() {
            return Err(LoweringError::native(
                "crime.committed does not accept an event_condition",
            ));
        }
        return Ok(CommittedCrimeSpec {
            source_zone,
            actor: PlayerRelation::Controller,
            during_controller_turn: false,
            limit,
        });
    }

    let mut actor: Option<PlayerRelation> = None;
    let mut during_controller_turn = false;
    if let Some(condition) = condition_opt(ability) {
        let clauses = flatten_all(condition).ok_or_else(|| {
            LoweringError::native(
                "player.committed_crime event_condition must be a flat conjunction",
            )
        })?;
        for clause in clauses {
            if let Some(val) = is_atom(clause, "player", "eq") {
                let valid_ref = match source_zone {
                    SourceRoster::Graveyard => {
                        val.as_str() == Some("$source.owner") || is_source_controller(val)
                    }
                    _ => is_source_controller(val),
                };
                if !valid_ref || actor.is_some() {
                    return Err(LoweringError::native(
                        "unsupported or duplicate player eq clause on player.committed_crime",
                    ));
                }
                actor = Some(PlayerRelation::Controller);
            } else if let Some(val) = is_atom(clause, "player", "ne") {
                if !is_source_controller(val) || actor.is_some() {
                    return Err(LoweringError::native(
                        "unsupported or duplicate player ne clause on player.committed_crime",
                    ));
                }
                actor = Some(PlayerRelation::Opponent);
            } else if let Some(val) = is_atom(clause, "active_player", "eq") {
                if !is_source_controller(val) || during_controller_turn {
                    return Err(LoweringError::native(
                        "unsupported or duplicate active_player eq clause on player.committed_crime",
                    ));
                }
                during_controller_turn = true;
            } else {
                return Err(LoweringError::native(format!(
                    "unsupported player.committed_crime event_condition clause: {clause}"
                )));
            }
        }
    }

    Ok(CommittedCrimeSpec {
        source_zone,
        actor: actor.unwrap_or(PlayerRelation::Any),
        during_controller_turn,
        limit,
    })
}

/// The effect lowerers share the same actor, source and usage checks as
/// the subscription. A paid branch cannot be moved into the decline arm.
pub(crate) fn controller_crime_effect(
    ctx: &crate::lowering::context::LoweringContext<'_>,
    zone: &str,
    paid: bool,
) -> bool {
    use _np_rules_native::game::artifacts::instruction_path::{InstructionBranch, InstructionChild};
    let Some(ability) = ctx.current_ability else { return false };
    if ability.event != "player.committed_crime"
        || ability.active_zone != zone
        || !ability.has_capability("player.action.crime")
        || !ability.has_capability("trigger.event.normalized_public_action")
        || ability.target_schema.is_some()
        || ability.effects.len() != 1
        || ctx.current_instruction_index != Some(0)
        || ctx.current_mode.is_some()
    {
        return false;
    }
    let Ok(spec) = parse_committed_crime_spec(ctx.schema_version, ability) else { return false };
    if spec.actor != PlayerRelation::Controller || spec.during_controller_turn {
        return false;
    }
    if !paid {
        return !ctx.has_instruction_children()
            && spec.limit == Some(UsageLimit::OncePerTurnLiveIncarnation)
            && ability.has_capability("trigger.usage.once_per_turn");
    }
    let root = &ability.effects[0];
    spec.limit.is_none()
        && ability.has_capability("effect.choice.optional_fixed_mana_payment")
        && ctx.instruction_child_depth == 1
        && ctx.instruction_children[0] == Some(InstructionChild {
            branch: InstructionBranch::Then, slot: 0,
        })
        && root.get("op").and_then(Value::as_str) == Some("offer_optional_mana_payment")
        && root.get("player").and_then(Value::as_str) == Some("$controller")
        && root.get("effects").and_then(Value::as_array).is_some_and(|ops| ops.len() == 1)
}

// ---------------------------------------------------------------------------
// Focused unit tests
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn make_ability(event: &str, zone: &str, condition: Value) -> AbilityIR {
        AbilityIR {
            event: event.to_string(),
            active_zone: zone.to_string(),
            event_condition: Some(condition),
            ..AbilityIR::default()
        }
    }


    #[test]
    fn tar_pit_warrior_and_shimmering_glasskite_lower_to_became_target() {
        let tar_pit = make_ability(
            "object.became_target",
            "battlefield",
            json!({"all": [{"field": "card", "op": "eq", "value": "$source.ref"}]}),
        );
        let spec = parse_became_target_spec(6, &tar_pit).expect("Tar Pit Warrior spec");
        assert_eq!(spec.subject, BecameTargetSubject::Source);
        assert_eq!(spec.stack_controller, PlayerRelation::Any);
        assert_eq!(spec.frequency, BecameTargetFrequency::EachOccurrence);
        let kind = lower_became_target_hook(6, &tar_pit)
            .expect("ok")
            .expect("lowered");
        match kind {
            _np_rules_native::game::artifacts::AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } => {
                assert_eq!(sub.source, SourceRoster::Battlefield);
                assert_eq!(
                    sub.timing,
                    Timing::BecameTarget {
                        subject: RuntimeBecameTargetSubject::Source,
                        stack_controller: PlayerRelation::Any,
                        stack_kinds: Vec::new(),
                        first_time_each_turn: false,
                    }
                );
            }
            other => panic!("expected TriggerEvent::Subscription, got {other:?}"),
        }

        let glasskite = make_ability(
            "object.became_target",
            "battlefield",
            json!({"field": "card", "op": "eq", "value": "$source.ref"}),
        );
        let gspec = parse_became_target_spec(6, &glasskite).expect("Shimmering Glasskite spec");
        assert_eq!(gspec.subject, BecameTargetSubject::Source);
    }

    #[test]
    fn became_target_filters_stack_controller_and_kinds() {
        let ab = make_ability(
            "object.became_target",
            "battlefield",
            json!({"all": [
                {"field": "controller", "op": "eq", "value": "$source.controller"},
                {"field": "types", "op": "contains_any", "value": ["creature"]},
                {"field": "stack_controller", "op": "ne", "value": "$source.controller"},
                {"field": "stack_kind", "op": "in", "value": ["spell", "spell_copy"]}
            ]}),
        );
        let spec = parse_became_target_spec(6, &ab).expect("filtered became_target");
        assert_eq!(spec.stack_controller, PlayerRelation::Opponent);
        assert_eq!(
            spec.stack_kinds,
            vec![StackKindFilter::Spell, StackKindFilter::SpellCopy]
        );
        assert!(matches!(
            spec.subject,
            BecameTargetSubject::Predicate { .. }
        ));
        let kind = lower_became_target_hook(6, &ab)
            .expect("ok")
            .expect("lowered");
        match kind {
            _np_rules_native::game::artifacts::AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } => match sub.timing {
                Timing::BecameTarget {
                    subject,
                    stack_controller,
                    stack_kinds,
                    ..
                } => {
                    assert!(matches!(subject, RuntimeBecameTargetSubject::Predicate { .. }));
                    assert_eq!(stack_controller, PlayerRelation::Opponent);
                    assert_eq!(
                        stack_kinds,
                        vec![
                            RuntimeStackKindFilter::Spell,
                            RuntimeStackKindFilter::SpellCopy,
                        ]
                    );
                }
                other => panic!("expected Timing::BecameTarget, got {other:?}"),
            },
            other => panic!("expected TriggerEvent::Subscription, got {other:?}"),
        }
    }

    #[test]
    fn became_target_attached_and_any_of_subjects_lower() {
        let attached = make_ability(
            "object.became_target",
            "battlefield",
            json!({"field": "source_attachment_target_ref", "op": "eq", "value": "$context.card"}),
        );
        let kind = lower_became_target_hook(6, &attached)
            .expect("ok")
            .expect("lowered");
        match kind {
            _np_rules_native::game::artifacts::AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } => assert_eq!(
                sub.timing,
                Timing::BecameTarget {
                    subject: RuntimeBecameTargetSubject::AttachedObject,
                    stack_controller: PlayerRelation::Any,
                    stack_kinds: Vec::new(),
                    first_time_each_turn: false,
                }
            ),
            other => panic!("expected TriggerEvent::Subscription, got {other:?}"),
        }

        let any_of = make_ability(
            "object.became_target",
            "battlefield",
            json!({"all": [
                {"any": [
                    {"field": "card", "op": "eq", "value": "$source.ref"},
                    {"all": [
                        {"field": "controller", "op": "eq", "value": "$source.controller"},
                        {"field": "subtypes", "op": "contains_any", "value": ["spirit"]}
                    ]}
                ]},
                {"field": "stack_controller", "op": "ne", "value": "$source.controller"}
            ]}),
        );
        let kind = lower_became_target_hook(6, &any_of)
            .expect("ok")
            .expect("lowered");
        match kind {
            _np_rules_native::game::artifacts::AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } => match sub.timing {
                Timing::BecameTarget {
                    subject: RuntimeBecameTargetSubject::AnyOf { branches },
                    stack_controller,
                    stack_kinds,
                    ..
                } => {
                    assert_eq!(branches.len(), 2);
                    assert_eq!(branches[0], RuntimeBecameTargetSubject::Source);
                    assert!(matches!(
                        branches[1],
                        RuntimeBecameTargetSubject::Predicate { .. }
                    ));
                    assert_eq!(stack_controller, PlayerRelation::Opponent);
                    assert!(stack_kinds.is_empty());
                }
                other => panic!("expected Timing::BecameTarget(AnyOf), got {other:?}"),
            },
            other => panic!("expected TriggerEvent::Subscription, got {other:?}"),
        }
    }

    #[test]
    fn became_target_rejects_duplicate_and_empty_stack_kinds() {
        let dup = make_ability(
            "object.became_target",
            "battlefield",
            json!({"all": [
                {"field": "card", "op": "eq", "value": "$source.ref"},
                {"field": "stack_kind", "op": "in", "value": ["spell", "spell"]}
            ]}),
        );
        assert!(parse_became_target_spec(6, &dup).is_err());

        let empty = make_ability(
            "object.became_target",
            "battlefield",
            json!({"all": [
                {"field": "card", "op": "eq", "value": "$source.ref"},
                {"field": "stack_kind", "op": "in", "value": []}
            ]}),
        );
        assert!(parse_became_target_spec(6, &empty).is_err());
    }

    #[test]
    fn became_target_rejects_contradictory_first_time_limit() {
        assert_eq!(
            resolve_became_target_frequency(true, None).unwrap(),
            BecameTargetFrequency::FirstTimeEachTurn
        );
        assert_eq!(
            resolve_became_target_frequency(true, Some(UsageLimit::OncePerTurnLiveIncarnation))
                .unwrap(),
            BecameTargetFrequency::FirstTimeEachTurn
        );
        assert_eq!(
            resolve_became_target_frequency(false, None).unwrap(),
            BecameTargetFrequency::EachOccurrence
        );
        assert!(
            resolve_became_target_frequency(true, Some(UsageLimit::OncePerTurnEventIncarnation))
                .is_err()
        );
    }

    #[test]
    fn committed_crime_variants_lower_cleanly() {
        // Controller once-per-turn (Bandit's Haul / Vadmir shape)
        let mut own_opt = make_ability(
            "player.committed_crime",
            "battlefield",
            json!({"field": "player", "op": "eq", "value": "$source.controller"}),
        );
        own_opt.trigger_limit = Some(json!({"kind": "once_per_turn", "schema_version": 1}));
        let kind = lower_committed_crime_hook(6, &own_opt)
            .expect("ok")
            .expect("lowered");
        match kind {
            _np_rules_native::game::artifacts::AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } => {
                assert_eq!(sub.source, SourceRoster::Battlefield);
                assert_eq!(
                    sub.timing,
                    Timing::CommittedCrime {
                        actor: PlayerRelation::Controller,
                        during_controller_turn: false,
                    }
                );
                assert_eq!(sub.limit, Some(UsageLimit::OncePerTurnLiveIncarnation));
            }
            other => panic!("expected TriggerEvent::Subscription, got {other:?}"),
        }

        // Opponent commits a crime (Patrolling Peacemaker shape)
        let opp = make_ability(
            "player.committed_crime",
            "battlefield",
            json!({"field": "player", "op": "ne", "value": "$source.controller"}),
        );
        let spec = parse_committed_crime_spec(6, &opp).expect("opponent crime spec");
        assert_eq!(spec.source_zone, SourceRoster::Battlefield);
        assert_eq!(spec.actor, PlayerRelation::Opponent);
        assert!(!spec.during_controller_turn);

        // During controller's turn (Overzealous Muscle shape)
        let during = make_ability(
            "player.committed_crime",
            "battlefield",
            json!({"all": [
                {"field": "player", "op": "eq", "value": "$source.controller"},
                {"field": "active_player", "op": "eq", "value": "$source.controller"}
            ]}),
        );
        let dspec = parse_committed_crime_spec(6, &during).expect("during-turn crime spec");
        assert_eq!(dspec.actor, PlayerRelation::Controller);
        assert!(dspec.during_controller_turn);

        // Any player commits a crime (no event_condition)
        let any_ab = AbilityIR {
            event: "player.committed_crime".to_string(),
            active_zone: "battlefield".to_string(),
            event_condition: None,
            ..AbilityIR::default()
        };
        let aspec = parse_committed_crime_spec(6, &any_ab).expect("any-player crime spec");
        assert_eq!(aspec.actor, PlayerRelation::Any);
        assert!(!aspec.during_controller_turn);

        // Graveyard owner (Forsaken Miner shape)
        let gy = make_ability(
            "player.committed_crime",
            "graveyard",
            json!({"field": "player", "op": "eq", "value": "$source.owner"}),
        );
        let gspec = parse_committed_crime_spec(6, &gy).expect("graveyard crime spec");
        assert_eq!(gspec.source_zone, SourceRoster::Graveyard);
        assert_eq!(gspec.actor, PlayerRelation::Controller);

        // Legacy alias `crime.committed` (Kaervek, the Punisher shape)
        let alias = AbilityIR {
            event: "crime.committed".to_string(),
            active_zone: "battlefield".to_string(),
            event_condition: None,
            ..AbilityIR::default()
        };
        let kspec = parse_committed_crime_spec(6, &alias).expect("crime.committed alias spec");
        assert_eq!(kspec.source_zone, SourceRoster::Battlefield);
        assert_eq!(kspec.actor, PlayerRelation::Controller);
        assert!(!kspec.during_controller_turn);
    }

    #[test]
    fn committed_crime_rejects_invalid_envelopes() {
        let dup_player = make_ability(
            "player.committed_crime",
            "battlefield",
            json!({"all": [
                {"field": "player", "op": "eq", "value": "$source.controller"},
                {"field": "player", "op": "ne", "value": "$source.controller"}
            ]}),
        );
        assert!(parse_committed_crime_spec(6, &dup_player).is_err());

        let bad_clause = make_ability(
            "player.committed_crime",
            "battlefield",
            json!({"field": "unknown", "op": "eq", "value": "$source.controller"}),
        );
        assert!(parse_committed_crime_spec(6, &bad_clause).is_err());

        let bad_zone = make_ability(
            "player.committed_crime",
            "hand",
            json!({"field": "player", "op": "eq", "value": "$source.controller"}),
        );
        assert!(parse_committed_crime_spec(6, &bad_zone).is_err());

        let bad_alias_zone = AbilityIR {
            event: "crime.committed".to_string(),
            active_zone: "graveyard".to_string(),
            event_condition: None,
            ..AbilityIR::default()
        };
        assert!(parse_committed_crime_spec(6, &bad_alias_zone).is_err());

        let bad_schema = make_ability(
            "player.committed_crime",
            "battlefield",
            json!({"field": "player", "op": "eq", "value": "$source.controller"}),
        );
        assert!(parse_committed_crime_spec(5, &bad_schema).is_err());
    }
}
