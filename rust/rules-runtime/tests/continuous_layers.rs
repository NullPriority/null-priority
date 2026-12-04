use _quorune_rules_native::battlefield::Plan;
use _quorune_rules_native::continuous_layers::{
    ADD_COLORS, ADD_TYPES, Base, DELTA_PT, Effect, LayerProgram, SWITCH_PT, VocabularyWire,
    evaluate,
};

fn effect(
    id: &str,
    layer: u8,
    rank: u8,
    plan: Plan,
    operations: Vec<(u8, u8, Vec<String>, i64, i64, Option<(String, usize)>)>,
) -> Effect {
    Effect {
        order: (layer, rank, false, 1, id.into(), vec![]),
        plan,
        owner: None,
        controller: None,
        excluded_controllers: vec![],
        reference_excluded: None,
        token: None,
        controlled_by_nonowner: false,
        recipient_anchor: None,
        operations,
        source_absent: false,
        temporary: false,
    }
}

#[test]
fn later_layers_see_types_from_earlier_layers_and_track_stats_before_modifiers() {
    let base = Base {
        card_types: vec!["Creature".into()],
        subtypes: vec![],
        supertypes: vec![],
        colors: vec![],
        pt: (Some(2), Some(3)),
        mana_value: Some(2),
        fragments: vec![],
        fragment_removals: Default::default(),
        zone: "battlefield".into(),
        context_owner: Some("A".into()),
        context_controller: "A".into(),
        controller: Some("A".into()),
        name: "Test object".into(),
        text: String::new(),
        executable_text: String::new(),
        abilities: vec![],
        reference: "A1".into(),
        phased_out: false,
        token: false,
    };
    let vocabulary = VocabularyWire {
        correlated: Default::default(),
        creature_subtypes: Default::default(),
        all_creature_subtypes_title: vec![],
        planeswalker_subtypes: Default::default(),
        landwalk: Default::default(),
        land_subtypes: Default::default(),
        hexproof: Default::default(),
    };
    let mut artifact: Plan = Default::default();
    artifact.1.0.push("artifact".into());
    let color = effect(
        "color",
        5,
        0,
        artifact,
        vec![(ADD_COLORS, 3, vec!["U".into()], 0, 0, None)],
    );
    let types = effect(
        "types",
        4,
        0,
        Default::default(),
        vec![(ADD_TYPES, 0, vec!["Artifact".into()], 0, 0, None)],
    );
    let power = effect(
        "boost",
        7,
        2,
        Default::default(),
        vec![(DELTA_PT, 0, vec![], 2, 0, None)],
    );
    let switch = effect(
        "switch",
        7,
        3,
        Default::default(),
        vec![(SWITCH_PT, 0, vec![], 0, 0, None)],
    );
    let plan = LayerProgram::new(vec![color, power, switch, types], false);
    let result = evaluate(base, &plan, &[true; 4], &vocabulary, false, false).unwrap();

    assert_eq!(result.0.0, ["Artifact", "Creature"]);
    assert_eq!(result.0.3, ["U"]);
    assert_eq!(result.1, (Some(3), Some(4)));
    assert_eq!(result.3.0, [3, 0, 1, 2]);
    assert_eq!(result.4, Some(2));
}
