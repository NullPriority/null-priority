//! Lower global, source-opponent, hand-size, turn-history, player-state, and
//! matching-companion `ability.static.declaration-restriction.v1` templates
//! into `AbilityKind::QualifiedContinuous` with typed `DeclarationRestriction`
//! rules.

use serde_json::{Map, Value};

use super::super::context::{LoweringContext, LoweringError, LoweringResult};
use super::{
    battlefield_creature_predicate, battlefield_declaration_ability, empty_modifier,
    get_predicate_parts, is_default_declaration_predicate, is_default_except,
    lower_declaration_object_predicate, self_declaration_ability, validate_restriction,
};
use _np_rules_native::game::artifacts::continuous::{
    ContinuousModifier, QualifiedContinuousModifier, RecipientBinding,
};
use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;
use _np_rules_native::game::artifacts::quantity::PublicCondition;
use _np_rules_native::game::artifacts::AbilityKind;
use _np_rules_native::game::combat::declaration_rules::DeclarationRestriction;

pub(crate) const TEMPLATE_GLOBAL_SOURCE_CONTROLLER_ATTACK: &str =
    "global-source-controller-attack-v1";
pub(crate) const TEMPLATE_GLOBAL_MONARCH_SOURCE_CONTROLLER_ATTACK: &str =
    "global-monarch-source-controller-attack-v1";
pub(crate) const TEMPLATE_SOURCE_CONTROLLER_ATTACK_MAXIMUM: &str =
    "source-controller-attack-maximum-v1";
pub(crate) const TEMPLATE_GLOBAL_SOURCE_CONTROLLER_HAND_SIZE_ATTACK: &str =
    "global-source-controller-hand-size-attack-v1";
pub(crate) const TEMPLATE_SOURCE_OPPONENTS_CAST_SPELL_THIS_TURN_ATTACK: &str =
    "source-opponents-cast-spell-this-turn-attack-v1";
pub(crate) const TEMPLATE_OPPONENT_DAMAGED_THIS_TURN_ATTACK_UNLESS: &str =
    "intrinsic-opponent-damaged-this-turn-attack-unless-v1";
pub(crate) const TEMPLATE_DEFENDING_PLAYER_POISONED_ATTACK_UNLESS: &str =
    "intrinsic-defending-player-poisoned-attack-unless-v1";
pub(crate) const TEMPLATE_DEFENDING_PLAYER_MONARCH_ATTACK_UNLESS: &str =
    "intrinsic-defending-player-monarch-attack-unless-v1";
pub(crate) const TEMPLATE_MATCHING_COMPANION_MINIMUM: &str =
    "intrinsic-matching-companion-minimum-v1";

fn require_attack_declaration(val: &Map<String, Value>) -> bool {
    val.get("declarations")
        .and_then(Value::as_array)
        .is_some_and(|items| items.len() == 1 && items[0].as_str() == Some("attack"))
}

fn require_no_cant_transform(val: &Map<String, Value>) -> bool {
    !val.get("cant_transform")
        .is_some_and(|v| v.as_bool() != Some(false))
}

fn conditional_battlefield_declaration_ability(
    schema_version: u16,
    predicate: ObjectPredicate,
    condition: Option<PublicCondition>,
    restriction: DeclarationRestriction,
) -> LoweringResult<AbilityKind> {
    if schema_version < 6 {
        return Err(LoweringError::native(
            "global combat declaration restriction requires schema-v6",
        ));
    }
    let validated = validate_restriction(restriction, schema_version)?;
    let modifier = QualifiedContinuousModifier {
        base: ContinuousModifier {
            recipients: RecipientBinding::Battlefield { predicate },
            modifier: empty_modifier(),
        },
        condition,
        quantity: None,
        exclude_recipient_from_quantity: false,
        recipient_quantity: None,
        protection: Vec::new(),
        declaration_rules: vec![validated],
        form: None,
        form_changes: Vec::new(),
        hexproof_from: Vec::new(),
        hexproof_from_qualities: Vec::new(),
        granted_abilities: Vec::new(),
        all_creature_types: false,
        leveler_bands: None,
        control_change: None,
        station_symbols: None,
    };
    modifier
        .validate(schema_version)
        .map_err(|err| LoweringError::native(err.to_string()))?;
    Ok(AbilityKind::QualifiedContinuous { modifier })
}

fn lower_source_controller_attack_restriction(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
    template_id: &str,
    condition: Option<PublicCondition>,
) -> LoweringResult<AbilityKind> {
    let includes_planeswalkers = val
        .get("includes_planeswalkers")
        .and_then(Value::as_bool)
        .ok_or_else(|| {
            LoweringError::native(format!(
                "{template_id} requires boolean includes_planeswalkers"
            ))
        })?;
    if val.get("template_id").and_then(Value::as_str) != Some(template_id)
        || val.get("scope").and_then(Value::as_str) != Some("global")
        || val.get("mode").and_then(Value::as_str) != Some("prohibit")
        || val.get("count").and_then(Value::as_u64) != Some(0)
        || val.get("option_relation").and_then(Value::as_str) != Some("source_controller")
        || val.get("applies_when_condition").and_then(Value::as_bool) != Some(true)
        || !require_attack_declaration(val)
        || !require_no_cant_transform(val)
    {
        return Err(LoweringError::native(format!(
            "unsupported {template_id} envelope"
        )));
    }
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if !is_default_declaration_predicate(opposing, false, false)
        || !is_default_declaration_predicate(matching, false, false)
    {
        return Err(LoweringError::native(format!(
            "unsupported {template_id} opposing/matching predicate"
        )));
    }
    let predicate = if is_default_declaration_predicate(subject, false, false) {
        battlefield_creature_predicate()
    } else {
        lower_declaration_object_predicate(subject, template_id)?
    };
    let rule = if includes_planeswalkers {
        DeclarationRestriction::CantAttackSourceController
    } else {
        DeclarationRestriction::CantAttackSourceControllerPlayerOnly
    };
    conditional_battlefield_declaration_ability(ctx.schema_version, predicate, condition, rule)
}

/// `global-source-controller-attack-v1` (e.g. "Creatures can't attack you.",
/// "Creatures without flying can't attack you.", "Creatures with power 2 or
/// less can't attack you.", "Creatures with flying can't attack you or
/// planeswalkers you control.").
pub(crate) fn lower_global_source_controller_attack(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    if !val.get("condition").is_some_and(Value::is_null) {
        return Err(LoweringError::native(
            "global-source-controller-attack-v1 requires null condition",
        ));
    }
    lower_source_controller_attack_restriction(
        ctx,
        val,
        TEMPLATE_GLOBAL_SOURCE_CONTROLLER_ATTACK,
        None,
    )
}

/// `global-monarch-source-controller-attack-v1` ("As long as you're the
/// monarch, creatures with power 2 or less can't attack you.").
pub(crate) fn lower_global_monarch_source_controller_attack(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    let cond = val
        .get("condition")
        .and_then(Value::as_object)
        .ok_or_else(|| {
            LoweringError::native(
                "global-monarch-source-controller-attack-v1 requires condition object",
            )
        })?;
    if cond.len() != 3
        || cond.get("kind").and_then(Value::as_str) != Some("player_state")
        || cond.get("player").and_then(Value::as_str) != Some("source_controller")
        || cond.get("state").and_then(Value::as_str) != Some("monarch")
    {
        return Err(LoweringError::native(
            "unsupported global-monarch-source-controller-attack-v1 condition",
        ));
    }
    lower_source_controller_attack_restriction(
        ctx,
        val,
        TEMPLATE_GLOBAL_MONARCH_SOURCE_CONTROLLER_ATTACK,
        Some(PublicCondition::ControllerIsMonarch),
    )
}

/// `source-controller-attack-maximum-v1` ("No more than N creatures can attack
/// you each combat.").
pub(crate) fn lower_source_controller_attack_maximum(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    let count = val
        .get("count")
        .and_then(Value::as_u64)
        .filter(|&n| n > 0 && n <= u64::from(u16::MAX))
        .ok_or_else(|| {
            LoweringError::native(
                "source-controller-attack-maximum-v1 requires positive u16 count",
            )
        })?;
    if val.get("template_id").and_then(Value::as_str)
        != Some(TEMPLATE_SOURCE_CONTROLLER_ATTACK_MAXIMUM)
        || val.get("scope").and_then(Value::as_str) != Some("global")
        || val.get("mode").and_then(Value::as_str) != Some("maximum_option_uses")
        || val.get("option_relation").and_then(Value::as_str) != Some("source_controller")
        || !val.get("condition").is_some_and(Value::is_null)
        || val.get("applies_when_condition").and_then(Value::as_bool) != Some(true)
        || val.get("includes_planeswalkers").and_then(Value::as_bool) != Some(false)
        || !require_attack_declaration(val)
        || !require_no_cant_transform(val)
    {
        return Err(LoweringError::native(
            "unsupported source-controller-attack-maximum-v1 envelope",
        ));
    }
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if !is_default_declaration_predicate(subject, false, false)
        || !is_default_declaration_predicate(opposing, false, false)
        || !is_default_declaration_predicate(matching, false, false)
    {
        return Err(LoweringError::native(
            "unsupported source-controller-attack-maximum-v1 predicate",
        ));
    }
    battlefield_declaration_ability(
        ctx.schema_version,
        battlefield_creature_predicate(),
        vec![DeclarationRestriction::MaxAttackersAgainstSourceController {
            maximum: count as u16,
        }],
    )
}

/// `global-source-controller-hand-size-attack-v1` ("Creatures with power
/// greater than the number of cards in your hand can't attack.").
pub(crate) fn lower_global_source_controller_hand_size_attack(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    if val.get("template_id").and_then(Value::as_str)
        != Some(TEMPLATE_GLOBAL_SOURCE_CONTROLLER_HAND_SIZE_ATTACK)
        || val.get("scope").and_then(Value::as_str) != Some("global")
        || val.get("mode").and_then(Value::as_str) != Some("prohibit")
        || val.get("count").and_then(Value::as_u64) != Some(0)
        || !val.get("option_relation").is_some_and(Value::is_null)
        || !val.get("condition").is_some_and(Value::is_null)
        || val.get("applies_when_condition").and_then(Value::as_bool) != Some(true)
        || val.get("includes_planeswalkers").and_then(Value::as_bool) != Some(false)
        || !require_attack_declaration(val)
        || !require_no_cant_transform(val)
    {
        return Err(LoweringError::native(
            "unsupported global-source-controller-hand-size-attack-v1 envelope",
        ));
    }
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if !is_default_declaration_predicate(opposing, false, false)
        || !is_default_declaration_predicate(matching, false, false)
        || !is_default_except(subject, &["types_any", "stat"])
    {
        return Err(LoweringError::native(
            "unsupported global-source-controller-hand-size-attack-v1 predicate",
        ));
    }
    let types_any = subject
        .get("types_any")
        .and_then(Value::as_array)
        .filter(|items| items.len() == 1 && items[0].as_str() == Some("creature"));
    if types_any.is_none() {
        return Err(LoweringError::native(
            "global-source-controller-hand-size-attack-v1 requires types_any=[\"creature\"]",
        ));
    }
    let stat = subject
        .get("stat")
        .and_then(Value::as_object)
        .ok_or_else(|| {
            LoweringError::native(
                "global-source-controller-hand-size-attack-v1 requires subject.stat",
            )
        })?;
    if stat.get("stat").and_then(Value::as_str) != Some("power")
        || stat.get("operator").and_then(Value::as_str) != Some("gt")
        || stat.get("operand").and_then(Value::as_str) != Some("source_controller_hand_size")
        || !stat.get("value").is_none_or(Value::is_null)
    {
        return Err(LoweringError::native(
            "unsupported global-source-controller-hand-size-attack-v1 stat comparison",
        ));
    }
    battlefield_declaration_ability(
        ctx.schema_version,
        battlefield_creature_predicate(),
        vec![DeclarationRestriction::CantAttackIfPowerGreaterThanSourceControllerHandSize],
    )
}

/// `source-opponents-cast-spell-this-turn-attack-v1` ("Each opponent who cast
/// a spell this turn can't attack with creatures.").
pub(crate) fn lower_source_opponents_cast_spell_this_turn_attack(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    if val.get("template_id").and_then(Value::as_str)
        != Some(TEMPLATE_SOURCE_OPPONENTS_CAST_SPELL_THIS_TURN_ATTACK)
        || val.get("scope").and_then(Value::as_str) != Some("source_opponents")
        || val.get("mode").and_then(Value::as_str) != Some("prohibit")
        || val.get("count").and_then(Value::as_u64) != Some(0)
        || !val.get("option_relation").is_some_and(Value::is_null)
        || val.get("applies_when_condition").and_then(Value::as_bool) != Some(true)
        || val.get("includes_planeswalkers").and_then(Value::as_bool) != Some(false)
        || !require_attack_declaration(val)
        || !require_no_cant_transform(val)
    {
        return Err(LoweringError::native(
            "unsupported source-opponents-cast-spell-this-turn-attack-v1 envelope",
        ));
    }
    let cond = val
        .get("condition")
        .and_then(Value::as_object)
        .ok_or_else(|| {
            LoweringError::native(
                "source-opponents-cast-spell-this-turn-attack-v1 requires condition object",
            )
        })?;
    if cond.len() != 3
        || cond.get("kind").and_then(Value::as_str) != Some("turn_history")
        || cond.get("fact").and_then(Value::as_str) != Some("cast_spell")
        || cond.get("player").and_then(Value::as_str) != Some("attacking_player")
    {
        return Err(LoweringError::native(
            "unsupported source-opponents-cast-spell-this-turn-attack-v1 condition",
        ));
    }
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if !is_default_declaration_predicate(subject, false, false)
        || !is_default_declaration_predicate(opposing, false, false)
        || !is_default_declaration_predicate(matching, false, false)
    {
        return Err(LoweringError::native(
            "unsupported source-opponents-cast-spell-this-turn-attack-v1 predicate",
        ));
    }
    battlefield_declaration_ability(
        ctx.schema_version,
        battlefield_creature_predicate(),
        vec![DeclarationRestriction::SourceOpponentsCantAttackIfCastSpellThisTurn],
    )
}

/// `intrinsic-opponent-damaged-this-turn-attack-unless-v1` ("This creature
/// can't attack unless an opponent has been dealt damage this turn.").
pub(crate) fn lower_opponent_damaged_this_turn_attack_unless(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "intrinsic-opponent-damaged-this-turn-attack-unless-v1 requires schema-v6",
        ));
    }
    if val.get("template_id").and_then(Value::as_str)
        != Some(TEMPLATE_OPPONENT_DAMAGED_THIS_TURN_ATTACK_UNLESS)
        || val.get("scope").and_then(Value::as_str) != Some("self")
        || val.get("mode").and_then(Value::as_str) != Some("prohibit")
        || val.get("count").and_then(Value::as_u64) != Some(0)
        || !val.get("option_relation").is_some_and(Value::is_null)
        || val.get("applies_when_condition").and_then(Value::as_bool) != Some(false)
        || val.get("includes_planeswalkers").and_then(Value::as_bool) != Some(false)
        || !require_attack_declaration(val)
        || !require_no_cant_transform(val)
    {
        return Err(LoweringError::native(
            "unsupported intrinsic-opponent-damaged-this-turn-attack-unless-v1 envelope",
        ));
    }
    let cond = val
        .get("condition")
        .and_then(Value::as_object)
        .ok_or_else(|| {
            LoweringError::native(
                "intrinsic-opponent-damaged-this-turn-attack-unless-v1 requires condition object",
            )
        })?;
    if cond.len() != 3
        || cond.get("kind").and_then(Value::as_str) != Some("turn_history")
        || cond.get("fact").and_then(Value::as_str) != Some("opponent_dealt_damage")
        || cond.get("player").and_then(Value::as_str) != Some("source_controller")
    {
        return Err(LoweringError::native(
            "unsupported intrinsic-opponent-damaged-this-turn-attack-unless-v1 condition",
        ));
    }
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if !is_default_declaration_predicate(subject, false, false)
        || !is_default_declaration_predicate(opposing, false, false)
        || !is_default_declaration_predicate(matching, false, false)
    {
        return Err(LoweringError::native(
            "unsupported intrinsic-opponent-damaged-this-turn-attack-unless-v1 predicate",
        ));
    }
    self_declaration_ability(
        ctx.schema_version,
        DeclarationRestriction::CantAttackUnlessOpponentDealtDamageThisTurn,
    )
}

fn lower_defending_player_state_attack_unless(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
    template_id: &str,
    expected_state: &str,
    rule: DeclarationRestriction,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(format!(
            "{template_id} requires schema-v6"
        )));
    }
    if val.get("template_id").and_then(Value::as_str) != Some(template_id)
        || val.get("scope").and_then(Value::as_str) != Some("self")
        || val.get("mode").and_then(Value::as_str) != Some("prohibit")
        || val.get("count").and_then(Value::as_u64) != Some(0)
        || !val.get("option_relation").is_some_and(Value::is_null)
        || val.get("applies_when_condition").and_then(Value::as_bool) != Some(false)
        || val.get("includes_planeswalkers").and_then(Value::as_bool) != Some(false)
        || !require_attack_declaration(val)
        || !require_no_cant_transform(val)
    {
        return Err(LoweringError::native(format!(
            "unsupported {template_id} envelope"
        )));
    }
    let cond = val
        .get("condition")
        .and_then(Value::as_object)
        .ok_or_else(|| {
            LoweringError::native(format!("{template_id} requires condition object"))
        })?;
    if cond.len() != 3
        || cond.get("kind").and_then(Value::as_str) != Some("player_state")
        || cond.get("player").and_then(Value::as_str) != Some("defending_player")
        || cond.get("state").and_then(Value::as_str) != Some(expected_state)
    {
        return Err(LoweringError::native(format!(
            "unsupported {template_id} condition"
        )));
    }
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if !is_default_declaration_predicate(subject, false, false)
        || !is_default_declaration_predicate(opposing, false, false)
        || !is_default_declaration_predicate(matching, false, false)
    {
        return Err(LoweringError::native(format!(
            "unsupported {template_id} predicate"
        )));
    }
    self_declaration_ability(ctx.schema_version, rule)
}

/// `intrinsic-defending-player-poisoned-attack-unless-v1` ("This creature
/// can't attack unless defending player is poisoned.").
pub(crate) fn lower_defending_player_poisoned_attack_unless(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    lower_defending_player_state_attack_unless(
        ctx,
        val,
        TEMPLATE_DEFENDING_PLAYER_POISONED_ATTACK_UNLESS,
        "poisoned",
        DeclarationRestriction::CantAttackUnlessDefendingPlayerPoisoned,
    )
}

/// `intrinsic-defending-player-monarch-attack-unless-v1` ("This creature can't
/// attack unless defending player is the monarch.").
pub(crate) fn lower_defending_player_monarch_attack_unless(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    lower_defending_player_state_attack_unless(
        ctx,
        val,
        TEMPLATE_DEFENDING_PLAYER_MONARCH_ATTACK_UNLESS,
        "monarch",
        DeclarationRestriction::CantAttackUnlessDefendingPlayerIsMonarch,
    )
}

/// `intrinsic-matching-companion-minimum-v1` ("This creature can't attack
/// unless a <matching> creature also attacks.").
pub(crate) fn lower_matching_companion_minimum(
    ctx: &LoweringContext<'_>,
    val: &Map<String, Value>,
) -> LoweringResult<AbilityKind> {
    if ctx.schema_version < 6 {
        return Err(LoweringError::native(
            "intrinsic-matching-companion-minimum-v1 requires schema-v6",
        ));
    }
    let count = val
        .get("count")
        .and_then(Value::as_u64)
        .filter(|&n| n > 0 && n <= u64::from(u16::MAX))
        .ok_or_else(|| {
            LoweringError::native(
                "intrinsic-matching-companion-minimum-v1 requires positive u16 count",
            )
        })?;
    if val.get("template_id").and_then(Value::as_str) != Some(TEMPLATE_MATCHING_COMPANION_MINIMUM)
        || val.get("scope").and_then(Value::as_str) != Some("self")
        || val.get("mode").and_then(Value::as_str) != Some("minimum_matching_selections")
        || !val.get("option_relation").is_some_and(Value::is_null)
        || !val.get("condition").is_some_and(Value::is_null)
        || val.get("applies_when_condition").and_then(Value::as_bool) != Some(true)
        || val.get("includes_planeswalkers").and_then(Value::as_bool) != Some(false)
        || !require_attack_declaration(val)
        || !require_no_cant_transform(val)
    {
        return Err(LoweringError::native(
            "unsupported intrinsic-matching-companion-minimum-v1 envelope",
        ));
    }
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if !is_default_declaration_predicate(subject, false, false)
        || !is_default_declaration_predicate(opposing, false, false)
    {
        return Err(LoweringError::native(
            "unsupported intrinsic-matching-companion-minimum-v1 subject/opposing predicate",
        ));
    }
    let predicate = lower_declaration_object_predicate(
        matching,
        TEMPLATE_MATCHING_COMPANION_MINIMUM,
    )?;
    if predicate == battlefield_creature_predicate() {
        return Err(LoweringError::native(
            "intrinsic-matching-companion-minimum-v1 requires a non-trivial matching predicate",
        ));
    }
    self_declaration_ability(
        ctx.schema_version,
        DeclarationRestriction::RequiresMatchingCompanionAttacker {
            predicate,
            minimum: count as u16,
        },
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    use _np_rules_native::game::artifacts::ManaColor;
    use _np_rules_native::game::artifacts::object_predicate::PowerBound;
    use _np_rules_native::game::artifacts::Keyword;
    use serde_json::json;

    use crate::lowering::context::LoweringContext;
    use crate::lowering::input::{CardProgram, CardRecord};

    fn test_ctx_data() -> (CardRecord, CardProgram) {
        let record = CardRecord {
            oracle_id: "00000000-0000-0000-0000-000000000001".to_string(),
            name: "Test Permanent".to_string(),
            ..Default::default()
        };
        let program = CardProgram {
            oracle_id: "00000000-0000-0000-0000-000000000001".to_string(),
            ..Default::default()
        };
        (record, program)
    }

    fn base_pred() -> Value {
        json!({
            "additional_stats": [],
            "colors_any": [],
            "colors_none": [],
            "enchanted": null,
            "goaded": null,
            "has_any_counter": null,
            "keywords_any": [],
            "keywords_none": [],
            "stat": null,
            "subtypes_any": [],
            "subtypes_none": [],
            "supertypes_any": [],
            "supertypes_none": [],
            "tapped": null,
            "token": null,
            "types_any": [],
            "types_none": []
        })
    }

    fn extract_rules(kind: AbilityKind) -> (Option<PublicCondition>, Vec<DeclarationRestriction>) {
        match kind {
            AbilityKind::QualifiedContinuous { modifier } => {
                (modifier.condition, modifier.declaration_rules)
            }
            other => panic!("expected QualifiedContinuous, got {other:?}"),
        }
    }

    #[test]
    fn lowers_global_source_controller_attack_player_and_planeswalkers() {
        let (record, program) = test_ctx_data();
        let ctx = LoweringContext::new(&record, &program, 6);

        let player_only = json!({
            "applies_when_condition": true,
            "condition": null,
            "count": 0,
            "declarations": ["attack"],
            "includes_planeswalkers": false,
            "matching": base_pred(),
            "mode": "prohibit",
            "opposing": base_pred(),
            "option_relation": "source_controller",
            "scope": "global",
            "subject": base_pred(),
            "template_id": TEMPLATE_GLOBAL_SOURCE_CONTROLLER_ATTACK
        });
        let (cond, rules) =
            extract_rules(lower_global_source_controller_attack(&ctx, player_only.as_object().unwrap()).unwrap());
        assert_eq!(cond, None);
        assert_eq!(rules, vec![DeclarationRestriction::CantAttackSourceControllerPlayerOnly]);

        let mut flying_subject = base_pred();
        flying_subject["keywords_any"] = json!(["Flying"]);
        let with_pw = json!({
            "applies_when_condition": true,
            "condition": null,
            "count": 0,
            "declarations": ["attack"],
            "includes_planeswalkers": true,
            "matching": base_pred(),
            "mode": "prohibit",
            "opposing": base_pred(),
            "option_relation": "source_controller",
            "scope": "global",
            "subject": flying_subject,
            "template_id": TEMPLATE_GLOBAL_SOURCE_CONTROLLER_ATTACK
        });
        let lowered = lower_global_source_controller_attack(&ctx, with_pw.as_object().unwrap()).unwrap();
        let AbilityKind::QualifiedContinuous { modifier } = lowered else {
            panic!("expected QualifiedContinuous");
        };
        assert_eq!(
            modifier.declaration_rules,
            vec![DeclarationRestriction::CantAttackSourceController]
        );
        match modifier.base.recipients {
            RecipientBinding::Battlefield { predicate } => {
                assert_eq!(predicate.keywords_all, vec![Keyword::Flying]);
            }
            other => panic!("expected Battlefield recipients, got {other:?}"),
        }
    }

    #[test]
    fn lowers_monarch_power_le_attack_restriction() {
        let (record, program) = test_ctx_data();
        let ctx = LoweringContext::new(&record, &program, 6);
        let mut subject = base_pred();
        subject["stat"] = json!({"operand": "fixed", "operator": "le", "stat": "power", "value": 2});
        let val = json!({
            "applies_when_condition": true,
            "condition": {"kind": "player_state", "player": "source_controller", "state": "monarch"},
            "count": 0,
            "declarations": ["attack"],
            "includes_planeswalkers": false,
            "matching": base_pred(),
            "mode": "prohibit",
            "opposing": base_pred(),
            "option_relation": "source_controller",
            "scope": "global",
            "subject": subject,
            "template_id": TEMPLATE_GLOBAL_MONARCH_SOURCE_CONTROLLER_ATTACK
        });
        let lowered = lower_global_monarch_source_controller_attack(&ctx, val.as_object().unwrap()).unwrap();
        let AbilityKind::QualifiedContinuous { modifier } = lowered else {
            panic!("expected QualifiedContinuous");
        };
        assert_eq!(modifier.condition, Some(PublicCondition::ControllerIsMonarch));
        assert_eq!(
            modifier.declaration_rules,
            vec![DeclarationRestriction::CantAttackSourceControllerPlayerOnly]
        );
        match modifier.base.recipients {
            RecipientBinding::Battlefield { predicate } => {
                assert_eq!(predicate.power, Some(PowerBound::AtMost(2)));
            }
            other => panic!("expected Battlefield recipients, got {other:?}"),
        }
    }

    #[test]
    fn lowers_attack_maximum_and_hand_size_and_cast_spell() {
        let (record, program) = test_ctx_data();
        let ctx = LoweringContext::new(&record, &program, 6);

        let max_val = json!({
            "applies_when_condition": true,
            "condition": null,
            "count": 2,
            "declarations": ["attack"],
            "includes_planeswalkers": false,
            "matching": base_pred(),
            "mode": "maximum_option_uses",
            "opposing": base_pred(),
            "option_relation": "source_controller",
            "scope": "global",
            "subject": base_pred(),
            "template_id": TEMPLATE_SOURCE_CONTROLLER_ATTACK_MAXIMUM
        });
        let (_, rules) = extract_rules(
            lower_source_controller_attack_maximum(&ctx, max_val.as_object().unwrap()).unwrap(),
        );
        assert_eq!(
            rules,
            vec![DeclarationRestriction::MaxAttackersAgainstSourceController { maximum: 2 }]
        );

        let mut hand_subject = base_pred();
        hand_subject["types_any"] = json!(["creature"]);
        hand_subject["stat"] =
            json!({"operand": "source_controller_hand_size", "operator": "gt", "stat": "power", "value": null});
        let hand_val = json!({
            "applies_when_condition": true,
            "condition": null,
            "count": 0,
            "declarations": ["attack"],
            "includes_planeswalkers": false,
            "matching": base_pred(),
            "mode": "prohibit",
            "opposing": base_pred(),
            "option_relation": null,
            "scope": "global",
            "subject": hand_subject,
            "template_id": TEMPLATE_GLOBAL_SOURCE_CONTROLLER_HAND_SIZE_ATTACK
        });
        let (_, rules) = extract_rules(
            lower_global_source_controller_hand_size_attack(&ctx, hand_val.as_object().unwrap())
                .unwrap(),
        );
        assert_eq!(
            rules,
            vec![DeclarationRestriction::CantAttackIfPowerGreaterThanSourceControllerHandSize]
        );

        let cast_val = json!({
            "applies_when_condition": true,
            "condition": {"fact": "cast_spell", "kind": "turn_history", "player": "attacking_player"},
            "count": 0,
            "declarations": ["attack"],
            "includes_planeswalkers": false,
            "matching": base_pred(),
            "mode": "prohibit",
            "opposing": base_pred(),
            "option_relation": null,
            "scope": "source_opponents",
            "subject": base_pred(),
            "template_id": TEMPLATE_SOURCE_OPPONENTS_CAST_SPELL_THIS_TURN_ATTACK
        });
        let (_, rules) = extract_rules(
            lower_source_opponents_cast_spell_this_turn_attack(&ctx, cast_val.as_object().unwrap())
                .unwrap(),
        );
        assert_eq!(
            rules,
            vec![DeclarationRestriction::SourceOpponentsCantAttackIfCastSpellThisTurn]
        );
    }

    #[test]
    fn lowers_self_turn_history_player_state_and_matching_companion() {
        let (record, program) = test_ctx_data();
        let ctx = LoweringContext::new(&record, &program, 6);

        let dmg_val = json!({
            "applies_when_condition": false,
            "condition": {"fact": "opponent_dealt_damage", "kind": "turn_history", "player": "source_controller"},
            "count": 0,
            "declarations": ["attack"],
            "includes_planeswalkers": false,
            "matching": base_pred(),
            "mode": "prohibit",
            "opposing": base_pred(),
            "option_relation": null,
            "scope": "self",
            "subject": base_pred(),
            "template_id": TEMPLATE_OPPONENT_DAMAGED_THIS_TURN_ATTACK_UNLESS
        });
        let (_, rules) = extract_rules(
            lower_opponent_damaged_this_turn_attack_unless(&ctx, dmg_val.as_object().unwrap())
                .unwrap(),
        );
        assert_eq!(
            rules,
            vec![DeclarationRestriction::CantAttackUnlessOpponentDealtDamageThisTurn]
        );

        let poison_val = json!({
            "applies_when_condition": false,
            "condition": {"kind": "player_state", "player": "defending_player", "state": "poisoned"},
            "count": 0,
            "declarations": ["attack"],
            "includes_planeswalkers": false,
            "matching": base_pred(),
            "mode": "prohibit",
            "opposing": base_pred(),
            "option_relation": null,
            "scope": "self",
            "subject": base_pred(),
            "template_id": TEMPLATE_DEFENDING_PLAYER_POISONED_ATTACK_UNLESS
        });
        let (_, rules) = extract_rules(
            lower_defending_player_poisoned_attack_unless(&ctx, poison_val.as_object().unwrap())
                .unwrap(),
        );
        assert_eq!(
            rules,
            vec![DeclarationRestriction::CantAttackUnlessDefendingPlayerPoisoned]
        );

        let monarch_val = json!({
            "applies_when_condition": false,
            "condition": {"kind": "player_state", "player": "defending_player", "state": "monarch"},
            "count": 0,
            "declarations": ["attack"],
            "includes_planeswalkers": false,
            "matching": base_pred(),
            "mode": "prohibit",
            "opposing": base_pred(),
            "option_relation": null,
            "scope": "self",
            "subject": base_pred(),
            "template_id": TEMPLATE_DEFENDING_PLAYER_MONARCH_ATTACK_UNLESS
        });
        let (_, rules) = extract_rules(
            lower_defending_player_monarch_attack_unless(&ctx, monarch_val.as_object().unwrap())
                .unwrap(),
        );
        assert_eq!(
            rules,
            vec![DeclarationRestriction::CantAttackUnlessDefendingPlayerIsMonarch]
        );

        let mut matching = base_pred();
        matching["colors_any"] = json!(["B", "G"]);
        let comp_val = json!({
            "applies_when_condition": true,
            "condition": null,
            "count": 1,
            "declarations": ["attack"],
            "includes_planeswalkers": false,
            "matching": matching,
            "mode": "minimum_matching_selections",
            "opposing": base_pred(),
            "option_relation": null,
            "scope": "self",
            "subject": base_pred(),
            "template_id": TEMPLATE_MATCHING_COMPANION_MINIMUM
        });
        let (_, rules) = extract_rules(
            lower_matching_companion_minimum(&ctx, comp_val.as_object().unwrap()).unwrap(),
        );
        assert_eq!(rules.len(), 1);
        match &rules[0] {
            DeclarationRestriction::RequiresMatchingCompanionAttacker { predicate, minimum } => {
                assert_eq!(*minimum, 1);
                assert_eq!(predicate.colors_any, vec![ManaColor::Black, ManaColor::Green]);
            }
            other => panic!("expected RequiresMatchingCompanionAttacker, got {other:?}"),
        }
    }

    #[test]
    fn rejects_zero_maximum_and_trivial_companion_predicate() {
        let (record, program) = test_ctx_data();
        let ctx = LoweringContext::new(&record, &program, 6);

        let zero_max = json!({
            "applies_when_condition": true,
            "condition": null,
            "count": 0,
            "declarations": ["attack"],
            "includes_planeswalkers": false,
            "matching": base_pred(),
            "mode": "maximum_option_uses",
            "opposing": base_pred(),
            "option_relation": "source_controller",
            "scope": "global",
            "subject": base_pred(),
            "template_id": TEMPLATE_SOURCE_CONTROLLER_ATTACK_MAXIMUM
        });
        assert!(lower_source_controller_attack_maximum(&ctx, zero_max.as_object().unwrap()).is_err());

        let trivial_comp = json!({
            "applies_when_condition": true,
            "condition": null,
            "count": 1,
            "declarations": ["attack"],
            "includes_planeswalkers": false,
            "matching": base_pred(),
            "mode": "minimum_matching_selections",
            "opposing": base_pred(),
            "option_relation": null,
            "scope": "self",
            "subject": base_pred(),
            "template_id": TEMPLATE_MATCHING_COMPANION_MINIMUM
        });
        assert!(lower_matching_companion_minimum(&ctx, trivial_comp.as_object().unwrap()).is_err());
    }
}


pub(super) fn lower_participant_count_comparison(
    ctx: &super::LoweringContext<'_>,
    condition: &serde_json::Map<String, serde_json::Value>,
    declaration: &str,
    applies_when_condition: bool,
) -> super::LoweringResult<super::AbilityKind> {
    use super::{CardType, DeclarationRestriction, LoweringError, Value, is_default_except, self_declaration_ability};
    let invalid = || LoweringError::native("participant count comparison must compare the same live permanent type");
    let attack = match (declaration, condition.get("compare_player").and_then(Value::as_str)) {
        ("attack", Some("defending_player")) => true,
        ("block", Some("attacking_player")) => false,
        _ => return Err(invalid()),
    };
    let Some([predicate]) = condition.get("predicates_any").and_then(Value::as_array).map(Vec::as_slice) else {
        return Err(invalid());
    };
    let Some(predicate) = predicate.as_object() else { return Err(invalid()) };
    let card_type = match predicate.get("types_any").and_then(Value::as_array).map(Vec::as_slice) {
        Some([kind]) if kind.as_str().is_some_and(|label| label.eq_ignore_ascii_case("creature")) => CardType::Creature,
        Some([kind]) if kind.as_str().is_some_and(|label| label.eq_ignore_ascii_case("land")) => CardType::Land,
        _ => return Err(invalid()),
    };
    if applies_when_condition || condition.len() != 7
        || condition.get("kind").and_then(Value::as_str) != Some("battlefield_count")
        || condition.get("player").and_then(Value::as_str) != Some("source_controller")
        || condition.get("minimum").and_then(Value::as_u64) != Some(1)
        || !condition.get("maximum").is_some_and(Value::is_null)
        || condition.get("exclude_source").and_then(Value::as_bool) != Some(false)
        || !is_default_except(predicate, &["types_any"])
    {
        return Err(invalid());
    }
    let rule = if attack {
        DeclarationRestriction::AttackOnlyIfMorePermanents { card_type }
    } else {
        DeclarationRestriction::BlockOnlyIfMorePermanents { card_type }
    };
    self_declaration_ability(ctx.schema_version, rule)
}

pub(super) fn lower_opponent_keywordless_block_prohibition(
    ctx: &super::LoweringContext<'_>, val: &serde_json::Map<String, serde_json::Value>,
) -> super::LoweringResult<super::AbilityKind> {
    use super::{
        ControllerRelation, DeclarationRestriction, Keyword, LoweringError, ObjectPredicate,
        battlefield_creature_predicate, battlefield_declaration_ability, extract_stat_comparison,
        get_predicate_parts, has_expected_envelope, is_default_except, is_default_declaration_predicate,
    };
    let template = "opponent-keywordless-power-block-prohibition-v1";
    let invalid = || LoweringError::native("opponent block prohibition requires exact missing keywords and attacker power");
    if !has_expected_envelope(val, template, "source_opponents", "prohibit", 0, "block", true, true) {
        return Err(invalid());
    }
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if !is_default_except(subject, &["keywords_none"])
        || subject.get("keywords_none") != Some(&serde_json::json!(["Flying", "Reach"]))
        || !is_default_declaration_predicate(opposing, true, false)
        || !is_default_declaration_predicate(matching, false, false)
        || extract_stat_comparison(opposing, template)? != ("power", "le", "fixed", Some(2))
    {
        return Err(invalid());
    }
    battlefield_declaration_ability(ctx.schema_version,
        ObjectPredicate {
            controller: ControllerRelation::Opponent,
            keywords_none: vec![Keyword::Flying, Keyword::Reach],
            ..battlefield_creature_predicate()
        },
        vec![DeclarationRestriction::CantBlockMatching { predicate: ObjectPredicate {
            power: Some(super::PowerBound::AtMost(2)), ..battlefield_creature_predicate()
        }}])
}

pub(super) fn lower_source_power_block_prohibition(
    ctx: &super::LoweringContext<'_>, val: &serde_json::Map<String, serde_json::Value>,
) -> super::LoweringResult<super::AbilityKind> {
    use super::{
        ControllerRelation, DeclarationRestriction, LoweringError, ObjectPredicate, Value,
        battlefield_creature_predicate, battlefield_declaration_ability, extract_stat_comparison,
        get_predicate_parts, has_expected_envelope, is_default_declaration_predicate,
    };
    let template = "source-power-controller-block-prohibition-v1";
    let invalid = || LoweringError::native("source-power block prohibition requires the source controller's attackers");
    if val.get("option_relation").and_then(Value::as_str) != Some("source_controller") {
        return Err(invalid());
    }
    let mut envelope = val.clone();
    envelope.insert("option_relation".into(), Value::Null);
    if !has_expected_envelope(&envelope, template, "global", "prohibit", 0, "block", true, true) {
        return Err(invalid());
    }
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if !is_default_declaration_predicate(subject, true, false)
        || !is_default_declaration_predicate(opposing, false, false)
        || !is_default_declaration_predicate(matching, false, false)
        || extract_stat_comparison(subject, template)? != ("power", "lt", "source", None)
    {
        return Err(invalid());
    }
    battlefield_declaration_ability(ctx.schema_version, ObjectPredicate {
        controller: ControllerRelation::ContextController, ..battlefield_creature_predicate()
    }, vec![DeclarationRestriction::CantBeBlockedByLessThanGrantSourcePower])
}


pub(crate) fn try_lower_directed_attack(
    ctx: &super::LoweringContext<'_>, map: &Map<String, Value>, targets: &[super::TargetRequirement],
) -> super::LoweringResult<Option<super::Operation>> {
    use super::{CardType, ControllerRelation, LoweringError, Operation, TargetRequirement, Zone};
    let directed = serde_json::json!({"kind":"attack_each_combat_this_turn", "schema_version":4});
    if map.get("restriction") != Some(&directed) {
        return Ok(None);
    }
    let exact = serde_json::json!({
        "op":"grant_declaration_restriction_until_end_of_turn", "card":"$target.0", "restriction":directed
    });
    if ctx.schema_version < 6 || exact.as_object() != Some(map) || ctx.instruction_child_depth != 0
        || !matches!(targets, [TargetRequirement::Object { predicate }]
            if predicate.zones == [Zone::Battlefield] && predicate.controller == ControllerRelation::Opponent
                && (predicate.types_all == [CardType::Creature] || predicate.types_any == [CardType::Creature]))
        || !ctx.current_ability.is_some_and(|ability| ability.event == "activate" && ability.active_zone == "battlefield"
            && ability.effects.as_slice() == std::slice::from_ref(&exact)
            && ability.cost_schema.as_ref().is_some_and(|cost| cost["tap_source"].as_bool() == Some(true))
            && ability.has_capability("combat.requirement.resolved_attack_this_turn"))
    {
        return Err(LoweringError::native("directed attack requires one opponent creature and its tap activation"));
    }
    Ok(Some(Operation::GrantDeclarationRestriction {
        target: 0, restriction: DeclarationRestriction::AttackResolvingControllerIfAble,
    }))
}


pub(super) fn lower_attached_transform_prohibition(
    ctx: &super::LoweringContext<'_>, val: &Map<String, Value>,
) -> super::LoweringResult<super::AbilityKind> {
    use super::{AbilityKind, DeclarationRestriction, LoweringError, RecipientBinding};
    let invalid = || LoweringError::native("attached transform prohibition requires exactly attack, block, and transform");
    let (subject, opposing, matching) = get_predicate_parts(val)?;
    if ctx.schema_version != 6 || val.len() != 13
        || val.get("declarations") != Some(&serde_json::json!(["attack", "block"]))
        || val.get("scope").and_then(Value::as_str) != Some("attached") || val.get("mode").and_then(Value::as_str) != Some("prohibit")
        || val.get("cant_transform").and_then(Value::as_bool) != Some(true) || val.get("count").and_then(Value::as_u64) != Some(0)
        || val.get("applies_when_condition").and_then(Value::as_bool) != Some(true) || !val.get("condition").is_some_and(Value::is_null)
        || val.get("includes_planeswalkers").and_then(Value::as_bool) != Some(false) || !val.get("option_relation").is_some_and(Value::is_null)
        || ![subject, opposing, matching].into_iter().all(|predicate|
            is_default_declaration_predicate(predicate, false, false))
    {
        return Err(invalid());
    }
    let AbilityKind::QualifiedContinuous { mut modifier } =
        self_declaration_ability(ctx.schema_version, DeclarationRestriction::CantAttackOrBlock)?
    else { return Err(invalid()); };
    modifier.base.recipients = RecipientBinding::AttachedObject { predicate: battlefield_creature_predicate() };
    modifier.declaration_rules.push(DeclarationRestriction::CantTransform);
    modifier.validate(ctx.schema_version).map_err(|error| LoweringError::native(error.to_string()))?;
    Ok(AbilityKind::QualifiedContinuous { modifier })
}
