use std::collections::{BTreeMap, HashMap, HashSet};

use _quorune_rules_native::battlefield::Plan;
use _quorune_rules_native::continuous_layers::{
    ABILITY_LAYER, ADD_ABILITY, ADD_COLORS, ADD_ENCHANTMENT_CREATURE, ADD_FRAGMENT,
    ADD_ORACLE_NAMES, ADD_RULES_TEXT, ADD_TYPES, Base, CLEAR_ABILITIES, CLEAR_COLORS, COPY_VALUES,
    DEFAULT_PT, DELTA_PT, Effect, FACE_DOWN, INSERT_NAME_STICKER, LayerProgram,
    MODIFY_BY_LINKED_EXILE_STATS, MODIFY_PT_BY_RECIPIENT_QUANTITY, MODIFY_PT_IF_NO_ABILITIES,
    POWER_LAYER, PROHIBIT_ABILITY, REMOVE_ABILITY, REMOVE_COLOR_PROTECTION, REMOVE_COLORS,
    REMOVE_CREATURE, REMOVE_DEFENSIVE_KEYWORD_FAMILIES, REMOVE_FRAGMENT, REMOVE_LANDWALK,
    REMOVE_PLANESWALKER, REMOVE_TYPES, REPLACE_TEXT, SET_BASIC_LAND_TYPES, SET_CAPTURED_TEXT_BOX,
    SET_COLORS, SET_CONTROLLER, SET_CREATURE_SUBTYPE, SET_CREATURE_SUBTYPE_SET,
    SET_CREATURE_SUBTYPES, SET_LINKED_EXILE_CREATURE_STATS, SET_LINKED_EXILE_CREATURE_SUBTYPES,
    SET_MANA_VALUE_PT, SET_NAME, SET_POWER, SET_PT, SET_TOUGHNESS, SET_TYPES, SWITCH_PT,
    TRANSFER_TEXT, VocabularyWire, evaluate,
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

fn base_object() -> Base {
    Base {
        card_types: vec!["Creature".into()],
        subtypes: vec!["Human".into()],
        supertypes: vec![],
        colors: vec!["G".into()],
        pt: (Some(2), Some(3)),
        mana_value: Some(3),
        fragments: vec![],
        fragment_removals: BTreeMap::new(),
        zone: "battlefield".into(),
        context_owner: Some("A".into()),
        context_controller: "A".into(),
        controller: Some("A".into()),
        name: "Field Bear".into(),
        text: "Reach. Deals damage to creatures.".into(),
        executable_text: "Reach. Deals damage to creatures.".into(),
        abilities: vec!["Reach".into()],
        reference: "A1".into(),
        phased_out: false,
        token: false,
    }
}

fn empty_vocab() -> VocabularyWire {
    VocabularyWire {
        correlated: HashMap::new(),
        creature_subtypes: HashSet::new(),
        all_creature_subtypes_title: vec![],
        planeswalker_subtypes: HashSet::new(),
        landwalk: HashSet::new(),
        land_subtypes: HashSet::new(),
        hexproof: HashSet::new(),
    }
}

fn rich_vocab() -> VocabularyWire {
    let mut correlated = HashMap::new();
    correlated.insert(
        "creature".into(),
        ["human", "elf", "wizard", "bear", "sliver", "borg"]
            .into_iter()
            .map(String::from)
            .collect(),
    );
    correlated.insert(
        "kindred".into(),
        ["human", "elf", "wizard", "bear", "sliver", "borg"]
            .into_iter()
            .map(String::from)
            .collect(),
    );
    correlated.insert(
        "artifact".into(),
        ["equipment", "vehicle"]
            .into_iter()
            .map(String::from)
            .collect(),
    );
    correlated.insert(
        "land".into(),
        ["plains", "island", "swamp", "mountain", "forest"]
            .into_iter()
            .map(String::from)
            .collect(),
    );
    correlated.insert(
        "planeswalker".into(),
        ["jace", "chandra"].into_iter().map(String::from).collect(),
    );
    VocabularyWire {
        correlated,
        creature_subtypes: ["human", "elf", "wizard", "bear", "sliver", "borg"]
            .into_iter()
            .map(String::from)
            .collect(),
        all_creature_subtypes_title: ["Bear", "Borg", "Elf", "Human", "Sliver", "Wizard"]
            .into_iter()
            .map(String::from)
            .collect(),
        planeswalker_subtypes: ["jace", "chandra"].into_iter().map(String::from).collect(),
        landwalk: ["islandwalk", "forestwalk", "swampwalk"]
            .into_iter()
            .map(String::from)
            .collect(),
        land_subtypes: ["plains", "island", "swamp", "mountain", "forest"]
            .into_iter()
            .map(String::from)
            .collect(),
        hexproof: ["hexproof", "hexproof from blue"]
            .into_iter()
            .map(String::from)
            .collect(),
    }
}

fn effect_at(
    id: &str,
    layer: u8,
    rank: u8,
    cda: bool,
    timestamp: u64,
    deps: Vec<&str>,
    plan: Plan,
    operations: Vec<(u8, u8, Vec<String>, i64, i64, Option<(String, usize)>)>,
) -> Effect {
    Effect {
        order: (
            layer,
            rank,
            cda,
            timestamp,
            id.into(),
            deps.into_iter().map(String::from).collect(),
        ),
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

fn type_plan(required_type: &str) -> Plan {
    let mut plan: Plan = Default::default();
    plan.1.0.push(required_type.into());
    plan
}

fn color_plan(required_color: &str) -> Plan {
    let mut plan: Plan = Default::default();
    plan.4.0.push(required_color.into());
    plan
}

#[test]
fn full_cr_613_layer_pipeline_orders_layers_1_through_7d() {
    let vocab = rich_vocab();
    let base = base_object();
    // Provide effects deliberately shuffled across layers 1, 2, 3, 4, 5, 6, 7a, 7b, 7c, 7d.
    let e_switch = effect_at(
        "l7d_switch",
        POWER_LAYER,
        3,
        false,
        10,
        vec![],
        Default::default(),
        vec![(SWITCH_PT, 0, vec![], 0, 0, None)],
    );
    let e_delta = effect_at(
        "l7c_counter_and_buff",
        POWER_LAYER,
        2,
        false,
        9,
        vec![],
        Default::default(),
        vec![(DELTA_PT, 0, vec![], 1, 3, None)],
    );
    let e_set_pt = effect_at(
        "l7b_set_pt",
        POWER_LAYER,
        1,
        false,
        8,
        vec![],
        Default::default(),
        vec![(SET_PT, 0, vec![], 4, 2, None)],
    );
    let e_cda = effect_at(
        "l7a_cda",
        POWER_LAYER,
        0,
        true,
        100, // Later timestamp than non-CDA, still runs first in 7a.
        vec![],
        Default::default(),
        vec![(SET_MANA_VALUE_PT, 0, vec![], 0, 0, None)],
    );
    let mut e_ability = effect_at(
        "l6_grant_flying",
        ABILITY_LAYER,
        0,
        false,
        7,
        vec![],
        color_plan("U"),
        vec![(ADD_ABILITY, 0, vec!["Flying".into()], 0, 0, None)],
    );
    e_ability.controller = Some("B".into());
    let e_color = effect_at(
        "l5_make_blue",
        5,
        0,
        false,
        6,
        vec![],
        type_plan("artifact"),
        vec![(SET_COLORS, 3, vec!["U".into()], 0, 0, None)],
    );
    let e_type = effect_at(
        "l4_add_artifact",
        4,
        0,
        false,
        5,
        vec![],
        Default::default(),
        vec![(ADD_TYPES, 0, vec!["Artifact".into()], 0, 0, None)],
    );
    let e_text = effect_at(
        "l3_rewrite_text",
        3,
        0,
        false,
        4,
        vec![],
        Default::default(),
        vec![
            (REPLACE_TEXT, 0, vec!["creatures".into(), "players".into()], 0, 0, None),
            (SET_NAME, 0, vec!["Mirrored Hero".into()], 0, 0, None),
        ],
    );
    let e_control = effect_at(
        "l2_steal",
        2,
        0,
        false,
        3,
        vec![],
        Default::default(),
        vec![(SET_CONTROLLER, 0, vec!["B".into()], 0, 0, None)],
    );
    let e_copy = effect_at(
        "l1_copy_stats",
        1,
        0,
        false,
        2,
        vec![],
        Default::default(),
        vec![(COPY_VALUES, 7, vec![], 1, 1, None)],
    );

    // Order in input vector: [switch(0), delta(1), set_pt(2), cda(3), ability(4), color(5), type(6), text(7), control(8), copy(9)]
    let program = LayerProgram::new(
        vec![
            e_switch, e_delta, e_set_pt, e_cda, e_ability, e_color, e_type, e_text, e_control,
            e_copy,
        ],
        false,
    );
    let result = evaluate(base, &program, &[true; 10], &vocab, false, false).unwrap();

    // Exact application order from Layer 1 through Layer 7d.
    assert_eq!(result.3.0, [9, 8, 7, 6, 5, 4, 3, 2, 1, 0]);
    assert!(result.3.1.is_empty());
    assert!(result.3.2.is_empty());
    // Layer 1-6 results.
    assert_eq!(result.0.0, ["Artifact", "Creature"]);
    assert_eq!(result.0.3, ["U"]);
    assert_eq!(result.6.0, "Mirrored Hero");
    assert_eq!(result.6.1.as_deref(), Some("B"));
    assert_eq!(result.6.2, "Reach. Deals damage to players.");
    assert_eq!(result.6.3, "Reach. Deals damage to players.");
    assert!(result.6.6); // clear_printed_activations from REPLACE_TEXT
    assert_eq!(result.6.4, ["Reach", "Flying"]);
    // Layer 7: 7a=(3,3) -> 7b=(4,2) -> 7c=(5,5) -> 7d=(5,5); base_power recorded before 7c is 4.
    assert_eq!(result.1, (Some(5), Some(5)));
    assert_eq!(result.4, Some(4));
}

#[test]
fn timestamps_and_cda_precedence_and_id_tiebreak() {
    let vocab = empty_vocab();

    // Later timestamp wins even if placed earlier in the input slice.
    let newer = effect_at(
        "new",
        POWER_LAYER,
        1,
        false,
        20,
        vec![],
        Default::default(),
        vec![(SET_PT, 0, vec![], 5, 6, None)],
    );
    let older = effect_at(
        "old",
        POWER_LAYER,
        1,
        false,
        10,
        vec![],
        Default::default(),
        vec![(SET_PT, 0, vec![], 1, 1, None)],
    );
    let program = LayerProgram::new(vec![newer, older], false);
    let result = evaluate(base_object(), &program, &[true; 2], &vocab, false, false).unwrap();
    assert_eq!(result.3.0, [1, 0]);
    assert_eq!(result.1, (Some(5), Some(6)));

    // Equal timestamps break ties lexicographically by effect id ("a" before "b").
    let eff_b = effect_at(
        "b_id",
        POWER_LAYER,
        1,
        false,
        10,
        vec![],
        Default::default(),
        vec![(SET_PT, 0, vec![], 7, 7, None)],
    );
    let eff_a = effect_at(
        "a_id",
        POWER_LAYER,
        1,
        false,
        10,
        vec![],
        Default::default(),
        vec![(SET_PT, 0, vec![], 2, 2, None)],
    );
    let tie_program = LayerProgram::new(vec![eff_b, eff_a], false);
    let tie_result =
        evaluate(base_object(), &tie_program, &[true; 2], &vocab, false, false).unwrap();
    assert_eq!(tie_result.3.0, [1, 0]);
    assert_eq!(tie_result.1, (Some(7), Some(7)));

    // CDA (cda=true) sorts before non-CDA (cda=false) in the same layer/sublayer even with later timestamp.
    let non_cda = effect_at(
        "non_cda",
        POWER_LAYER,
        0,
        false,
        1,
        vec![],
        Default::default(),
        vec![(SET_POWER, 0, vec![], 9, 0, None)],
    );
    let cda = effect_at(
        "cda",
        POWER_LAYER,
        0,
        true,
        99,
        vec![],
        Default::default(),
        vec![(SET_POWER, 0, vec![], 4, 0, None)],
    );
    let cda_program = LayerProgram::new(vec![non_cda, cda], false);
    let cda_result =
        evaluate(base_object(), &cda_program, &[true; 2], &vocab, false, false).unwrap();
    assert_eq!(cda_result.3.0, [1, 0]);
    assert_eq!(cda_result.1, (Some(9), Some(3)));

    // CLEAR_ABILITIES between earlier and later ADD_ABILITY timestamps wipes only the earlier grant.
    let grant_early = effect_at(
        "grant_early",
        ABILITY_LAYER,
        0,
        false,
        1,
        vec![],
        Default::default(),
        vec![(ADD_ABILITY, 0, vec!["Trample".into()], 0, 0, None)],
    );
    let clear_mid = effect_at(
        "clear_mid",
        ABILITY_LAYER,
        0,
        false,
        2,
        vec![],
        Default::default(),
        vec![(CLEAR_ABILITIES, 0, vec![], 0, 0, None)],
    );
    let grant_late = effect_at(
        "grant_late",
        ABILITY_LAYER,
        0,
        false,
        3,
        vec![],
        Default::default(),
        vec![(ADD_ABILITY, 0, vec!["Haste".into()], 0, 0, None)],
    );
    let ability_program = LayerProgram::new(vec![grant_late, clear_mid, grant_early], false);
    let ability_result =
        evaluate(base_object(), &ability_program, &[true; 3], &vocab, false, false).unwrap();
    assert_eq!(ability_result.3.0, [2, 1, 0]);
    assert_eq!(ability_result.6.4, ["Haste"]);
    assert!(ability_result.6.6); // clear_printed_activations
    assert!(ability_result.6.7); // clear_intrinsic_activations
}

#[test]
fn dependencies_override_timestamps_and_reconsider_released_dependents() {
    let vocab = empty_vocab();

    // Older effect "a" (ts=1) depends on newer "b" (ts=2) which depends on newest "c" (ts=3).
    // Dependency order must be [c, b, a].
    let eff_a = effect_at(
        "a",
        POWER_LAYER,
        1,
        false,
        1,
        vec!["b"],
        Default::default(),
        vec![(SET_POWER, 0, vec![], 1, 0, None)],
    );
    let eff_b = effect_at(
        "b",
        POWER_LAYER,
        1,
        false,
        2,
        vec!["c"],
        Default::default(),
        vec![(SET_POWER, 0, vec![], 2, 0, None)],
    );
    let eff_c = effect_at(
        "c",
        POWER_LAYER,
        1,
        false,
        3,
        vec![],
        Default::default(),
        vec![(SET_POWER, 0, vec![], 3, 0, None)],
    );
    let program = LayerProgram::new(vec![eff_a, eff_b, eff_c], false);
    let result = evaluate(base_object(), &program, &[true; 3], &vocab, false, false).unwrap();
    assert_eq!(result.3.0, [2, 1, 0]);
    assert!(result.3.2.is_empty());
    assert_eq!(result.1.0, Some(1));

    // In non-legacy mode, releasing dependent "dep" (ts=2) immediately runs it before
    // independent "later" (ts=3). Legacy mode finishes the initial ready batch first.
    let root = effect_at(
        "root",
        POWER_LAYER,
        1,
        false,
        1,
        vec![],
        Default::default(),
        vec![(SET_TOUGHNESS, 0, vec![], 0, 2, None)],
    );
    let dep = effect_at(
        "dep",
        POWER_LAYER,
        1,
        false,
        2,
        vec!["root"],
        Default::default(),
        vec![(SET_TOUGHNESS, 0, vec![], 0, 4, None)],
    );
    let later = effect_at(
        "later",
        POWER_LAYER,
        1,
        false,
        3,
        vec![],
        Default::default(),
        vec![(SET_TOUGHNESS, 0, vec![], 0, 9, None)],
    );
    let rel_program = LayerProgram::new(vec![root, dep, later], false);
    let current = evaluate(base_object(), &rel_program, &[true; 3], &vocab, false, false).unwrap();
    let legacy = evaluate(base_object(), &rel_program, &[true; 3], &vocab, true, false).unwrap();
    assert_eq!(current.3.0, [0, 1, 2]);
    assert_eq!(current.1.1, Some(9));
    assert_eq!(legacy.3.0, [0, 2, 1]);
    assert_eq!(legacy.1.1, Some(4));

    // Duplicate IDs and mismatched identity length fail closed (None).
    let dup1 = effect_at(
        "dup",
        4,
        0,
        false,
        1,
        vec![],
        Default::default(),
        vec![(ADD_TYPES, 0, vec!["Artifact".into()], 0, 0, None)],
    );
    let dup2 = effect_at(
        "dup",
        4,
        0,
        false,
        2,
        vec![],
        Default::default(),
        vec![(ADD_TYPES, 0, vec!["Enchantment".into()], 0, 0, None)],
    );
    let dup_program = LayerProgram::new(vec![dup1, dup2], false);
    assert!(evaluate(base_object(), &dup_program, &[true; 2], &vocab, false, false).is_none());
    assert!(evaluate(base_object(), &rel_program, &[true; 2], &vocab, false, false).is_none());
}

#[test]
fn dependency_cycles_are_recorded_and_broken_in_timestamp_order() {
    let vocab = empty_vocab();

    // 2-node cycle: a (ts=1) <-> b (ts=2).
    let a = effect_at(
        "a",
        POWER_LAYER,
        1,
        false,
        1,
        vec!["b"],
        Default::default(),
        vec![(SET_PT, 0, vec![], 1, 1, None)],
    );
    let b = effect_at(
        "b",
        POWER_LAYER,
        1,
        false,
        2,
        vec!["a"],
        Default::default(),
        vec![(SET_PT, 0, vec![], 8, 9, None)],
    );
    let two_cycle = LayerProgram::new(vec![b, a], false);
    let res2 = evaluate(base_object(), &two_cycle, &[true; 2], &vocab, false, false).unwrap();
    assert_eq!(res2.3.0, [1, 0]);
    assert_eq!(res2.3.2, vec![vec![1, 0]]);
    assert_eq!(res2.1, (Some(8), Some(9)));

    // 3-node SCC (c1 -> c2 -> c3 -> c1) plus dependent tail (x depends on c1).
    let c1 = effect_at(
        "c1",
        POWER_LAYER,
        1,
        false,
        10,
        vec!["c3"],
        Default::default(),
        vec![(SET_POWER, 0, vec![], 1, 0, None)],
    );
    let c2 = effect_at(
        "c2",
        POWER_LAYER,
        1,
        false,
        20,
        vec!["c1"],
        Default::default(),
        vec![(SET_POWER, 0, vec![], 2, 0, None)],
    );
    let c3 = effect_at(
        "c3",
        POWER_LAYER,
        1,
        false,
        30,
        vec!["c2"],
        Default::default(),
        vec![(SET_POWER, 0, vec![], 3, 0, None)],
    );
    let tail = effect_at(
        "tail",
        POWER_LAYER,
        1,
        false,
        1,
        vec!["c1"],
        Default::default(),
        vec![(SET_POWER, 0, vec![], 6, 0, None)],
    );
    let scc_program = LayerProgram::new(vec![tail, c3, c2, c1], false);
    let scc_res = evaluate(base_object(), &scc_program, &[true; 4], &vocab, false, false).unwrap();
    assert_eq!(scc_res.3.2, vec![vec![3, 2, 1]]);
    assert_eq!(scc_res.3.0, [3, 0, 2, 1]);
    // Last applied is index 1 (c3, power 3).
    assert_eq!(scc_res.1.0, Some(3));
}

#[test]
fn copy_values_and_face_down_cover_all_copiable_components() {
    let vocab = rich_vocab();
    let copy_program = LayerProgram::new(
        vec![effect_at(
            "copy_all",
            1,
            0,
            false,
            1,
            vec![],
            Default::default(),
            vec![
                (COPY_VALUES, 0, vec!["Artifact".into(), "Creature".into()], 0, 0, None),
                (COPY_VALUES, 1, vec!["Elf".into()], 0, 0, None),
                (COPY_VALUES, 2, vec!["Legendary".into()], 0, 0, None),
                (COPY_VALUES, 3, vec!["U".into(), "R".into()], 0, 0, None),
                (COPY_VALUES, 4, vec!["Cloned Sage".into()], 0, 0, None),
                (COPY_VALUES, 5, vec!["Draw a card.".into(), "draw(1)".into()], 0, 0, None),
                (COPY_VALUES, 6, vec!["Flying".into()], 0, 0, None),
                (COPY_VALUES, 7, vec![], 3, 4, None),
            ],
        )],
        false,
    );
    let mut base = base_object();
    base.fragments.push(("printed".into(), 99));
    let copied = evaluate(base, &copy_program, &[true], &vocab, false, false).unwrap();
    assert_eq!(copied.0.0, ["Artifact", "Creature"]);
    assert_eq!(copied.0.1, ["Elf"]);
    assert_eq!(copied.0.2, ["Legendary"]);
    assert_eq!(copied.0.3, ["R", "U"]);
    assert_eq!(copied.1, (Some(3), Some(4)));
    assert!(copied.2.is_empty());
    assert_eq!(copied.6.0, "Cloned Sage");
    assert_eq!(copied.6.2, "Draw a card.");
    assert_eq!(copied.6.3, "draw(1)");
    assert_eq!(copied.6.4, ["Flying"]);
    assert!(copied.6.6);

    let face_down_program = LayerProgram::new(
        vec![effect_at(
            "fd",
            1,
            0,
            false,
            1,
            vec![],
            Default::default(),
            vec![(FACE_DOWN, 0, vec![], 2, 2, None)],
        )],
        false,
    );
    let mut rich_base = base_object();
    rich_base.supertypes = vec!["Legendary".into()];
    rich_base.fragments.push(("printed".into(), 42));
    let fd = evaluate(rich_base, &face_down_program, &[true], &vocab, false, false).unwrap();
    assert_eq!(fd.0.0, ["Creature"]);
    assert!(fd.0.1.is_empty());
    assert!(fd.0.2.is_empty());
    assert!(fd.0.3.is_empty());
    assert_eq!(fd.1, (Some(2), Some(2)));
    assert!(fd.2.is_empty());
    assert!(fd.6.0.is_empty());
    assert!(fd.6.2.is_empty());
    assert!(fd.6.3.is_empty());
    assert!(fd.6.4.is_empty());
    assert!(fd.6.6 && fd.6.7);
}

#[test]
fn control_changes_and_recipient_filters_and_source_absent() {
    let vocab = empty_vocab();

    // Two control changes: ts=1 sets B, ts=2 sets C. C wins and gates downstream effects.
    let steal_b = effect_at(
        "steal_b",
        2,
        0,
        false,
        1,
        vec![],
        Default::default(),
        vec![(SET_CONTROLLER, 0, vec!["B".into()], 0, 0, None)],
    );
    let steal_c = effect_at(
        "steal_c",
        2,
        0,
        false,
        2,
        vec![],
        Default::default(),
        vec![(SET_CONTROLLER, 0, vec!["C".into()], 0, 0, None)],
    );
    let mut for_a = effect_at(
        "for_a",
        POWER_LAYER,
        2,
        false,
        3,
        vec![],
        Default::default(),
        vec![(DELTA_PT, 0, vec![], 10, 10, None)],
    );
    for_a.controller = Some("A".into());

    let mut for_c_nonowner = effect_at(
        "for_c_nonowner",
        POWER_LAYER,
        2,
        false,
        4,
        vec![],
        Default::default(),
        vec![(DELTA_PT, 0, vec![], 1, 2, None)],
    );
    for_c_nonowner.controller = Some("C".into());
    for_c_nonowner.controlled_by_nonowner = true;
    for_c_nonowner.excluded_controllers = vec!["D".into()];
    for_c_nonowner.reference_excluded = Some("Z9".into());
    for_c_nonowner.token = Some(false);

    let mut absent = effect_at(
        "absent",
        POWER_LAYER,
        2,
        false,
        5,
        vec![],
        Default::default(),
        vec![(DELTA_PT, 0, vec![], 99, 99, None)],
    );
    absent.source_absent = true;

    let mut anchored = effect_at(
        "anchored",
        ABILITY_LAYER,
        0,
        false,
        6,
        vec![],
        Default::default(),
        vec![(ADD_ABILITY, 0, vec!["Vigilance".into()], 0, 0, None)],
    );
    anchored.recipient_anchor = Some(3); // mirrors for_c_nonowner (wait: layer 6 runs before layer 7)

    // Use a separate anchor on Layer 4 so it is populated before Layer 6 runs.
    let mut anchor_root = effect_at(
        "anchor_root",
        4,
        0,
        false,
        1,
        vec![],
        Default::default(),
        vec![(ADD_TYPES, 0, vec!["Snow".into()], 0, 0, None)],
    );
    anchor_root.recipient_anchor = Some(0);
    anchor_root.controller = Some("C".into());
    anchored.recipient_anchor = Some(0);

    let program = LayerProgram::new(
        vec![anchor_root, steal_b, steal_c, for_a, for_c_nonowner, absent, anchored],
        false,
    );
    let res = evaluate(base_object(), &program, &[true; 7], &vocab, false, false).unwrap();
    assert_eq!(res.6.1.as_deref(), Some("C"));
    assert_eq!(res.0.0, ["Creature", "Snow"]);
    assert_eq!(res.6.4, ["Reach", "Vigilance"]);
    assert_eq!(res.1, (Some(3), Some(5)));
    assert!(res.3.1.contains(&3)); // for_a skipped
    assert!(res.3.1.contains(&5)); // absent skipped
}

#[test]
fn type_subtype_color_and_land_type_rules() {
    let vocab = rich_vocab();

    // CR 205.3d: Adding "Elf" to a pure Artifact drops it; adding "Equipment" keeps it.
    let mut art_base = base_object();
    art_base.card_types = vec!["Artifact".into()];
    art_base.subtypes = vec![];
    art_base.colors = vec!["R".into(), "G".into()];
    let program = LayerProgram::new(
        vec![
            effect_at(
                "add_subs",
                4,
                0,
                false,
                1,
                vec![],
                Default::default(),
                vec![(ADD_TYPES, 1, vec!["Elf".into(), "Equipment".into()], 0, 0, None)],
            ),
            effect_at(
                "rem_red",
                5,
                0,
                false,
                2,
                vec![],
                Default::default(),
                vec![(REMOVE_COLORS, 3, vec!["R".into()], 0, 0, None)],
            ),
            effect_at(
                "add_enc_cre",
                4,
                0,
                false,
                3,
                vec![],
                Default::default(),
                vec![(ADD_ENCHANTMENT_CREATURE, 0, vec![], 0, 0, None)],
            ),
            effect_at(
                "clear_c",
                5,
                0,
                false,
                4,
                vec![],
                Default::default(),
                vec![(CLEAR_COLORS, 3, vec![], 0, 0, None)],
            ),
        ],
        false,
    );
    let res = evaluate(art_base, &program, &[true; 4], &vocab, false, false).unwrap();
    assert_eq!(res.0.0, ["Artifact", "Creature"]);
    assert_eq!(res.0.1, ["Equipment"]);
    assert!(res.0.3.is_empty());

    // SET_TYPES replaces non-instant/sorcery types and strips uncorrelated subtypes;
    // REMOVE_CREATURE strips creature subtypes unless Kindred is present.
    let mut kind_base = base_object();
    kind_base.card_types = vec!["Kindred".into(), "Creature".into()];
    kind_base.subtypes = vec!["Elf".into()];
    let remove_cre_kindred = LayerProgram::new(
        vec![effect_at(
            "rm_cre",
            4,
            0,
            false,
            1,
            vec![],
            Default::default(),
            vec![(REMOVE_CREATURE, 0, vec![], 0, 0, None)],
        )],
        false,
    );
    let kr = evaluate(kind_base, &remove_cre_kindred, &[true], &vocab, false, false).unwrap();
    assert_eq!(kr.0.0, ["Kindred"]);
    assert_eq!(kr.0.1, ["Elf"]);

    // REMOVE_PLANESWALKER strips planeswalker subtypes.
    let mut pw_base = base_object();
    pw_base.card_types = vec!["Planeswalker".into()];
    pw_base.subtypes = vec!["Jace".into()];
    let pw_prog = LayerProgram::new(
        vec![effect_at(
            "rm_pw",
            4,
            0,
            false,
            1,
            vec![],
            Default::default(),
            vec![(REMOVE_PLANESWALKER, 0, vec![], 0, 0, None)],
        )],
        false,
    );
    let pwr = evaluate(pw_base, &pw_prog, &[true], &vocab, false, false).unwrap();
    assert!(pwr.0.0.is_empty());
    assert!(pwr.0.1.is_empty());

    // SET_BASIC_LAND_TYPES replaces land subtypes and clears printed abilities/fragments on lands.
    let mut land_base = base_object();
    land_base.card_types = vec!["Land".into()];
    land_base.subtypes = vec!["Forest".into()];
    land_base.abilities = vec!["{T}: Add {G}".into()];
    land_base.fragments = vec![("mana".into(), 1)];
    let blood_moon = LayerProgram::new(
        vec![effect_at(
            "moon",
            4,
            0,
            false,
            1,
            vec![],
            Default::default(),
            vec![(SET_BASIC_LAND_TYPES, 1, vec!["Mountain".into()], 0, 0, None)],
        )],
        false,
    );
    let mr = evaluate(land_base, &blood_moon, &[true], &vocab, false, false).unwrap();
    assert_eq!(mr.0.1, ["Mountain"]);
    assert!(mr.6.4.is_empty());
    assert!(mr.2.is_empty());
    assert!(mr.6.6);
    assert!(!mr.6.7);

    // SET_TYPES on a Creature -> Artifact removes creature subtypes; REMOVE_TYPES removes explicit type.
    let set_types_prog = LayerProgram::new(
        vec![
            effect_at(
                "st",
                4,
                0,
                false,
                1,
                vec![],
                Default::default(),
                vec![(SET_TYPES, 0, vec!["Artifact".into(), "Enchantment".into()], 0, 0, None)],
            ),
            effect_at(
                "rt",
                4,
                0,
                false,
                2,
                vec![],
                Default::default(),
                vec![(REMOVE_TYPES, 0, vec!["Enchantment".into()], 0, 0, None)],
            ),
        ],
        false,
    );
    let str_res = evaluate(base_object(), &set_types_prog, &[true; 2], &vocab, false, false).unwrap();
    assert_eq!(str_res.0.0, ["Artifact"]);
    assert!(str_res.0.1.is_empty());
}

#[test]
fn ability_grant_remove_prohibit_landwalk_fragments_and_defensive_families() {
    let vocab = rich_vocab();
    let mut base = base_object();
    base.abilities = vec![
        "Hexproof from blue".into(),
        "Islandwalk".into(),
        "Forestwalk".into(),
        "Landwalk".into(),
        "Protection".into(),
        "Protection from red".into(),
        "Indestructible".into(),
        "Ward {2}".into(),
        "Flying".into(),
    ];
    base.fragments = vec![("b".into(), 2)];
    base.fragment_removals.insert(10, vec![2]);

    let prog = LayerProgram::new(
        vec![
            effect_at(
                "rm_islandwalk",
                ABILITY_LAYER,
                0,
                false,
                1,
                vec![],
                Default::default(),
                vec![(REMOVE_ABILITY, 0, vec!["Islandwalk".into()], 0, 0, None)],
            ),
            effect_at(
                "prohibit_hex",
                ABILITY_LAYER,
                0,
                false,
                2,
                vec![],
                Default::default(),
                vec![(PROHIBIT_ABILITY, 0, vec!["Hexproof".into()], 0, 0, None)],
            ),
            effect_at(
                "try_grant_hex",
                ABILITY_LAYER,
                0,
                false,
                3,
                vec![],
                Default::default(),
                vec![(ADD_ABILITY, 0, vec!["Hexproof".into()], 0, 0, None)],
            ),
            effect_at(
                "rm_def",
                ABILITY_LAYER,
                0,
                false,
                4,
                vec![],
                Default::default(),
                vec![(REMOVE_DEFENSIVE_KEYWORD_FAMILIES, 0, vec![], 0, 0, None)],
            ),
            effect_at(
                "rm_landwalk",
                ABILITY_LAYER,
                0,
                false,
                5,
                vec![],
                Default::default(),
                vec![(REMOVE_LANDWALK, 0, vec![], 0, 0, None)],
            ),
            effect_at(
                "frags",
                ABILITY_LAYER,
                0,
                false,
                6,
                vec![],
                Default::default(),
                vec![
                    (REMOVE_FRAGMENT, 0, vec!["static_key".into()], 0, 0, Some(("b".into(), 10))),
                    (ADD_FRAGMENT, 0, vec![], 0, 0, Some(("a".into(), 7))),
                ],
            ),
            effect_at(
                "text_box",
                3,
                0,
                false,
                1,
                vec![],
                Default::default(),
                vec![
                    (ADD_RULES_TEXT, 0, vec!["Flying".into()], 0, 0, None),
                    (INSERT_NAME_STICKER, 0, vec!["Shiny".into()], 0, 0, None),
                ],
            ),
        ],
        false,
    );
    let res = evaluate(base, &prog, &[true; 7], &vocab, false, false).unwrap();
    assert_eq!(res.6.4, ["Flying"]);
    assert_eq!(res.6.5, ["hexproof"]);
    assert_eq!(res.2, [7]);
    assert!(res.7); // added_fragment
    assert_eq!(res.6.8, ["static_key"]);
    assert_eq!(res.6.0, "Shiny Field Bear");
    assert!(res.6.2.ends_with("\nFlying"));

    // SET_CAPTURED_TEXT_BOX and REMOVE_COLOR_PROTECTION
    let mut prot_base = base_object();
    prot_base.abilities = vec!["Protection".into(), "Protection from green".into(), "Haste".into()];
    let prot_prog = LayerProgram::new(
        vec![effect_at(
            "rm_green_prot",
            ABILITY_LAYER,
            0,
            false,
            1,
            vec![],
            Default::default(),
            vec![(REMOVE_COLOR_PROTECTION, 0, vec!["green".into()], 0, 0, None)],
        )],
        false,
    );
    let pr = evaluate(prot_base, &prot_prog, &[true], &vocab, false, false).unwrap();
    assert_eq!(pr.6.4, ["Haste"]);

    let cap_prog = LayerProgram::new(
        vec![effect_at(
            "capture",
            3,
            0,
            false,
            1,
            vec![],
            Default::default(),
            vec![(
                SET_CAPTURED_TEXT_BOX,
                0,
                vec!["Captured".into(), "cap()".into(), "Trample".into()],
                0,
                0,
                None,
            )],
        )],
        false,
    );
    let cr = evaluate(base_object(), &cap_prog, &[true], &vocab, false, false).unwrap();
    assert_eq!(cr.6.2, "Captured");
    assert_eq!(cr.6.3, "cap()");
    assert_eq!(cr.6.4, ["Trample"]);
    assert!(cr.6.6);

    // Unrepresented external ops fail closed.
    for op in [ADD_ORACLE_NAMES, TRANSFER_TEXT] {
        let closed = LayerProgram::new(
            vec![effect_at("closed", 3, 0, false, 1, vec![], Default::default(), vec![(op, 0, vec![], 0, 0, None)])],
            false,
        );
        assert!(evaluate(base_object(), &closed, &[true], &vocab, false, false).is_none());
    }
}

#[test]
fn base_pt_counters_switch_temporary_tracking_and_extended_pt_ops() {
    let vocab = rich_vocab();

    // 7b SET_PT -> 7c +1/+1 counter -> 7c temporary +2/+0 -> 7d SWITCH_PT.
    let mut temp_buff = effect_at(
        "temp_buff",
        POWER_LAYER,
        2,
        false,
        2,
        vec![],
        Default::default(),
        vec![(DELTA_PT, 0, vec![], 2, 0, None)],
    );
    temp_buff.temporary = true;

    let prog = LayerProgram::new(
        vec![
            effect_at(
                "set_base",
                POWER_LAYER,
                1,
                false,
                1,
                vec![],
                Default::default(),
                vec![(SET_PT, 0, vec![], 2, 4, None)],
            ),
            effect_at(
                "counters",
                POWER_LAYER,
                2,
                false,
                1,
                vec![],
                Default::default(),
                vec![(DELTA_PT, 0, vec![], 1, 1, None)],
            ),
            temp_buff,
            effect_at(
                "switch",
                POWER_LAYER,
                3,
                false,
                3,
                vec![],
                Default::default(),
                vec![(SWITCH_PT, 0, vec![], 0, 0, None)],
            ),
        ],
        false,
    );
    let res = evaluate(base_object(), &prog, &[true; 4], &vocab, false, true).unwrap();
    // Before temp: (3,5). With temp: (5,5). After switch: pt=(5,5), baseline=(5,3) => temp=(0,2).
    assert_eq!(res.1, (Some(5), Some(5)));
    assert_eq!(res.4, Some(2)); // base power before 7c
    assert_eq!(res.5, Some((Some(0), Some(2))));

    // Temporary non-ADD_ABILITY Layer 6 effect marks temporary delta as uncertain (None, None).
    let mut temp_l6 = effect_at(
        "temp_clear",
        ABILITY_LAYER,
        0,
        false,
        1,
        vec![],
        Default::default(),
        vec![(CLEAR_ABILITIES, 0, vec![], 0, 0, None)],
    );
    temp_l6.temporary = true;
    let mut temp_p = effect_at(
        "temp_p",
        POWER_LAYER,
        2,
        false,
        2,
        vec![],
        Default::default(),
        vec![(DELTA_PT, 0, vec![], 1, 1, None)],
    );
    temp_p.temporary = true;
    let uncertain_prog = LayerProgram::new(vec![temp_l6, temp_p], false);
    let uncertain =
        evaluate(base_object(), &uncertain_prog, &[true; 2], &vocab, false, true).unwrap();
    assert_eq!(uncertain.5, Some((None, None)));

    // DEFAULT_PT fills missing stats only for creatures.
    let mut no_pt_creature = base_object();
    no_pt_creature.pt = (None, None);
    let default_prog = LayerProgram::new(
        vec![effect_at(
            "def",
            POWER_LAYER,
            1,
            false,
            1,
            vec![],
            Default::default(),
            vec![(DEFAULT_PT, 0, vec![], 0, 0, None)],
        )],
        false,
    );
    assert_eq!(
        evaluate(no_pt_creature, &default_prog, &[true], &vocab, false, false)
            .unwrap()
            .1,
        (Some(0), Some(0))
    );
    let mut no_pt_art = base_object();
    no_pt_art.card_types = vec!["Artifact".into()];
    no_pt_art.pt = (None, None);
    assert_eq!(
        evaluate(no_pt_art, &default_prog, &[true], &vocab, false, false)
            .unwrap()
            .1,
        (None, None)
    );

    // SET_MANA_VALUE_PT fails closed when mana_value is None.
    let mut no_mv = base_object();
    no_mv.mana_value = None;
    let mv_prog = LayerProgram::new(
        vec![effect_at(
            "mv",
            POWER_LAYER,
            1,
            false,
            1,
            vec![],
            Default::default(),
            vec![(SET_MANA_VALUE_PT, 0, vec![], 0, 0, None)],
        )],
        false,
    );
    assert!(evaluate(no_mv, &mv_prog, &[true], &vocab, false, false).is_none());

    // Overflow in DELTA_PT fails closed.
    let overflow_prog = LayerProgram::new(
        vec![effect_at(
            "ov",
            POWER_LAYER,
            2,
            false,
            1,
            vec![],
            Default::default(),
            vec![(DELTA_PT, 0, vec![], i64::MAX, 0, None)],
        )],
        false,
    );
    assert!(evaluate(base_object(), &overflow_prog, &[true], &vocab, false, false).is_none());

    // Extended stat and subtype opcodes.
    let mut van = base_object();
    van.abilities.clear();
    van.subtypes = vec!["Human".into(), "Elf".into()];
    van.colors = vec!["W".into(), "U".into(), "C".into()];
    let ext_prog = LayerProgram::new(
        vec![
            effect_at(
                "linked_sub",
                4,
                0,
                false,
                1,
                vec![],
                Default::default(),
                vec![(SET_LINKED_EXILE_CREATURE_SUBTYPES, 1, vec!["Sliver".into()], 0, 0, None)],
            ),
            effect_at(
                "linked_set",
                POWER_LAYER,
                1,
                false,
                1,
                vec![],
                Default::default(),
                vec![(SET_LINKED_EXILE_CREATURE_STATS, 1, vec![], 3, 3, None)],
            ),
            effect_at(
                "linked_mod",
                POWER_LAYER,
                2,
                false,
                2,
                vec![],
                Default::default(),
                vec![(MODIFY_BY_LINKED_EXILE_STATS, 1, vec![], 1, 2, None)],
            ),
            effect_at(
                "qty_colors",
                POWER_LAYER,
                2,
                false,
                3,
                vec![],
                Default::default(),
                vec![(MODIFY_PT_BY_RECIPIENT_QUANTITY, 0, vec!["2".into()], 1, 1, None)],
            ),
            effect_at(
                "qty_subtypes",
                POWER_LAYER,
                2,
                false,
                4,
                vec![],
                Default::default(),
                vec![(MODIFY_PT_BY_RECIPIENT_QUANTITY, 1, vec![], 1, 0, None)],
            ),
            effect_at(
                "no_abilities",
                POWER_LAYER,
                2,
                false,
                5,
                vec![],
                Default::default(),
                vec![(MODIFY_PT_IF_NO_ABILITIES, 0, vec![], 2, 2, None)],
            ),
        ],
        false,
    );
    let ext_res = evaluate(van, &ext_prog, &[true; 6], &vocab, false, false).unwrap();
    // Subtypes replaced with ["Sliver"]; stats: (3,3) + (1,2) + (2,2) + (1,0) + (2,2) = (9,9).
    assert_eq!(ext_res.0.1, ["Sliver"]);
    assert_eq!(ext_res.1, (Some(9), Some(9)));
}

#[test]
fn changeling_grants_all_creature_subtypes_without_affecting_noncreatures() {
    let vocab = rich_vocab();

    // Creature with a non-creature subtype ("Equipment") keeps it while gaining all creature types.
    let mut cre = base_object();
    cre.card_types = vec!["Artifact".into(), "Creature".into()];
    cre.subtypes = vec!["Equipment".into(), "Human".into()];
    let changeling_prog = LayerProgram::new(
        vec![
            effect_at(
                "changeling_types",
                4,
                0,
                true,
                1,
                vec![],
                Default::default(),
                vec![(SET_CREATURE_SUBTYPE_SET, 1, vec!["all".into()], 0, 0, None)],
            ),
            effect_at(
                "changeling_kw",
                ABILITY_LAYER,
                0,
                false,
                1,
                vec![],
                Default::default(),
                vec![(ADD_ABILITY, 0, vec!["Changeling".into()], 0, 0, None)],
            ),
        ],
        false,
    );
    let cr = evaluate(cre, &changeling_prog, &[true; 2], &vocab, false, false).unwrap();
    assert_eq!(
        cr.0.1,
        ["Bear", "Borg", "Elf", "Equipment", "Human", "Sliver", "Wizard"]
    );
    assert!(cr.6.4.contains(&"Changeling".to_owned()));

    // Non-creature, non-kindred permanent does NOT gain creature subtypes from Changeling.
    let mut art = base_object();
    art.card_types = vec!["Artifact".into()];
    art.subtypes = vec!["Equipment".into()];
    let ar = evaluate(art, &changeling_prog, &[true; 2], &vocab, false, false).unwrap();
    assert_eq!(ar.0.1, ["Equipment"]);

    // Timestamp ordering: SET_CREATURE_SUBTYPES("Borg") after Changeling strips creature types
    // while keeping correlated non-creature subtypes ("Equipment").
    let mut cre2 = base_object();
    cre2.card_types = vec!["Artifact".into(), "Creature".into()];
    cre2.subtypes = vec!["Equipment".into(), "Human".into()];
    let borg_prog = LayerProgram::new(
        vec![
            effect_at(
                "changeling",
                4,
                0,
                true,
                1,
                vec![],
                Default::default(),
                vec![(SET_CREATURE_SUBTYPE_SET, 1, vec!["all".into()], 0, 0, None)],
            ),
            effect_at(
                "borg",
                4,
                0,
                false,
                2,
                vec![],
                Default::default(),
                vec![(SET_CREATURE_SUBTYPES, 1, vec!["Borg".into()], 0, 0, None)],
            ),
            effect_at(
                "single_sub",
                4,
                0,
                false,
                3,
                vec![],
                Default::default(),
                vec![(SET_CREATURE_SUBTYPE, 1, vec!["Bear".into()], 0, 0, None)],
            ),
        ],
        false,
    );
    let br = evaluate(cre2, &borg_prog, &[true; 3], &vocab, false, false).unwrap();
    assert_eq!(br.0.1, ["Bear", "Equipment"]);
}

#[cfg(feature = "native-game")]
mod native_game_layers {
    use _quorune_rules_native::game::artifacts::protection::ProtectionQuality;
    use _quorune_rules_native::game::artifacts::{AbilityKind, CardType, Keyword, ManaColor};
    use _quorune_rules_native::game::layers::{
        FaceDownPreset, FaceDownValues, NameStickerEdit, TextBoxSnapshot, TextTransferMode,
        add_oracle_names, add_rules_text_line, insert_name_sticker, is_defensive_keyword,
        is_defensive_keyword_label, remove_color_protection, remove_defensive_ability_labels,
        remove_defensive_keyword_families, set_captured_text_box, transfer_text,
    };
    use _quorune_rules_native::game::state::FaceDownForm;

    #[test]
    fn unlimited_hand_size_ability_kind_contract_and_serde_roundtrip() {
        let kind = AbilityKind::UnlimitedHandSize;
        assert_eq!(kind.kind_name(), "unlimited_hand_size");
        assert!(!kind.is_spell());
        assert!(!kind.is_continuous());
        assert!(!kind.is_combat_ability());
        let encoded = serde_json::to_string(&kind).expect("serialize UnlimitedHandSize");
        assert_eq!(encoded, r#"{"kind":"unlimited_hand_size"}"#);
        let decoded: AbilityKind =
            serde_json::from_str(&encoded).expect("deserialize UnlimitedHandSize");
        assert_eq!(decoded, AbilityKind::UnlimitedHandSize);
    }

    #[test]
    fn game_layer_form_and_keyword_public_helpers() {
        let disguise = FaceDownValues::from_preset(FaceDownPreset::Disguise2x2Ward2);
        assert_eq!(disguise, FaceDownValues::from_face_down_form(FaceDownForm::Disguise));
        assert!(disguise.grants_ward_two());
        assert!(disguise.validate().is_ok());

        let mut snap = TextBoxSnapshot {
            name: "Bear __".into(),
            text: "Reach".into(),
            executable_text: "Reach".into(),
            abilities: vec!["Reach".into()],
            card_types: vec![CardType::Creature],
            colors: vec![ManaColor::Green],
            power: Some(2),
            toughness: Some(2),
            ..TextBoxSnapshot::default()
        };
        insert_name_sticker(
            &mut snap,
            &NameStickerEdit {
                text: "Furious".into(),
                position: 0,
            },
        )
        .unwrap();
        assert_eq!(snap.name, "Furious Bear");

        add_rules_text_line(&mut snap.text, "Trample").unwrap();
        add_rules_text_line(&mut snap.text, "  Trample  ").unwrap();
        assert_eq!(snap.text, "Reach\nTrample");

        assert!(add_oracle_names(&mut snap, "digest1", Some("wrong"), &["Alt".into()]).is_err());
        add_oracle_names(&mut snap, "digest1", Some("digest1"), &["Alt".into()]).unwrap();
        assert_eq!(snap.additional_rules_names, vec!["Alt"]);

        let captured = TextBoxSnapshot {
            text: "Vigilance".into(),
            executable_text: "Vigilance".into(),
            abilities: vec!["Vigilance".into()],
            ..TextBoxSnapshot::default()
        };
        set_captured_text_box(&mut snap, &captured).unwrap();
        assert_eq!(snap.abilities, vec!["Vigilance"]);

        let donor = TextBoxSnapshot {
            name: "Donor".into(),
            text: "Flying".into(),
            executable_text: "Flying".into(),
            abilities: vec!["Flying".into()],
            power: Some(4),
            toughness: Some(4),
            ..TextBoxSnapshot::default()
        };
        assert!(transfer_text(TextTransferMode::FullText, &mut snap, &donor, true).is_err());
        transfer_text(TextTransferMode::FullText, &mut snap, &donor, false).unwrap();
        assert_eq!(snap.name, "Donor");
        assert_eq!((snap.power, snap.toughness), (Some(4), Some(4)));

        assert!(is_defensive_keyword(Keyword::Hexproof));
        assert!(!is_defensive_keyword(Keyword::Flying));
        assert!(is_defensive_keyword_label("Ward {2}"));
        assert!(!is_defensive_keyword_label("Trample"));

        let mut keywords = vec![Keyword::Flying, Keyword::Hexproof, Keyword::Indestructible];
        let mut prot = vec![
            ProtectionQuality::Color(ManaColor::Red),
            ProtectionQuality::Color(ManaColor::Blue),
        ];
        assert!(remove_color_protection(&mut prot, ManaColor::Colorless).is_err());
        remove_color_protection(&mut prot, ManaColor::Red).unwrap();
        assert_eq!(prot, vec![ProtectionQuality::Color(ManaColor::Blue)]);
        let mut hex_from = vec![ManaColor::Black];
        remove_defensive_keyword_families(&mut keywords, &mut prot, &mut hex_from);
        assert_eq!(keywords, vec![Keyword::Flying]);
        assert!(prot.is_empty());
        assert!(hex_from.is_empty());

        let mut labels = vec!["Hexproof from red".into(), "Ward {3}".into(), "Haste".into()];
        remove_defensive_ability_labels(&mut labels);
        assert_eq!(labels, vec!["Haste"]);
    }

    #[test]
    fn v6_sweep2_devoid_split_second_ward_changeling_and_kindred_contracts() {
        assert!(CardType::Kindred.requires_v6());
        assert!(!CardType::Creature.requires_v6());

        for (kw, expected_label) in [
            (Keyword::Devoid, "Devoid"),
            (Keyword::SplitSecond, "Split second"),
            (Keyword::Changeling, "Changeling"),
            (Keyword::Ward, "Ward"),
            (Keyword::Shadow, "Shadow"),
            (Keyword::Horsemanship, "Horsemanship"),
            (Keyword::Fear, "Fear"),
            (Keyword::Intimidate, "Intimidate"),
            (Keyword::Skulk, "Skulk"),
            (Keyword::Infect, "Infect"),
            (Keyword::Wither, "Wither"),
            (Keyword::Toxic, "Toxic"),
        ] {
            assert!(kw.requires_v6());
            assert_eq!(kw.label(), expected_label);
        }

        assert!(is_defensive_keyword(Keyword::Ward));
        assert!(!is_defensive_keyword(Keyword::Devoid));
        assert!(!is_defensive_keyword(Keyword::SplitSecond));
        assert!(is_defensive_keyword_label("Ward {2}"));
        assert!(!is_defensive_keyword_label("Devoid"));
        assert!(!is_defensive_keyword_label("Split second"));

        let mut labels = vec![
            "Ward {2}".into(),
            "Devoid".into(),
            "Split second".into(),
            "Changeling".into(),
        ];
        remove_defensive_ability_labels(&mut labels);
        assert_eq!(labels, vec!["Devoid", "Split second", "Changeling"]);
    }
}
