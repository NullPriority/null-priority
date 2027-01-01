use super::*;
use std::collections::BTreeSet;

#[test]
fn authored_cast_validation_preserves_first_error_order() {
    let mut spec = StaticCastRuleSpec {
        kind: StaticCastRuleKind::CastLimit,
        player_scope: StaticCastPlayerScope::AllPlayers,
        spell_queries: vec![SpellQuery::default()],
        condition: StaticCastCondition::Always,
        origin_zones: BTreeSet::new(),
        maximum_per_turn: Some(2),
        chosen_name: false,
        affects_abilities: false,
        required_enchant_spec: None,
        player_restriction: None,
    };
    assert_eq!(
        spec.validate().unwrap_err().message(),
        "static cast-rule spell queries must be non-empty and exclude lands"
    );
    spec.spell_queries = vec![SpellQuery::nonland(), SpellQuery::nonland()];
    assert_eq!(
        spec.validate().unwrap_err().message(),
        "static cast-rule spell queries must be unique"
    );
    spec.spell_queries.pop();
    assert_eq!(
        spec.validate().unwrap_err().message(),
        "static cast limits support only one per turn"
    );
    spec.maximum_per_turn = Some(1);
    assert!(spec.validate().is_ok());
}

#[test]
fn linked_name_validation_keeps_its_position_before_ability_checks() {
    let queries = [SpellQuery::nonland()];
    let origins = BTreeSet::new();
    let blank_names = BTreeSet::from([" ".to_owned()]);
    let valid_names = BTreeSet::from(["Example".to_owned()]);
    let mut rule = StaticCastRuleValidation {
        kind: StaticCastRuleKind::TimingPermission,
        player_scope: StaticCastPlayerScope::AllPlayers,
        spell_queries: &queries,
        condition: StaticCastCondition::Always,
        origin_zones: &origins,
        maximum_per_turn: None,
        chosen_name: false,
        affects_abilities: true,
        required_enchant_spec: None,
        player_restriction: None,
        linked_exile_names: &blank_names,
    };
    assert_eq!(
        rule.validate().unwrap_err().message(),
        "only cast prohibitions may match linked exile names"
    );
    rule.kind = StaticCastRuleKind::CastProhibition;
    assert_eq!(
        rule.validate().unwrap_err().message(),
        "linked exile names must not be empty or whitespace"
    );
    rule.linked_exile_names = &valid_names;
    assert_eq!(
        rule.validate().unwrap_err().message(),
        "only uncounterable rules may affect abilities"
    );
    rule.affects_abilities = false;
    assert!(rule.validate().is_ok());
}
