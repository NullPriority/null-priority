// Shared Rust unit-test fixture definitions; never compiled into production.
use np_card_program::artifacts::*;

pub(crate) fn fixture_card_provenance() -> CardProvenance {
    let pin = "0".repeat(64);
    CardProvenance {
        oracle_source_hash: pin.clone(),
        rulings_source_hash: pin.clone(),
        card_program_fingerprint: pin,
        commander_legal: true,
    }
}

pub(crate) fn fixture_ability(
    id: impl Into<AbilityId>,
    kind: AbilityKind,
    targets: Vec<TargetRequirement>,
    instructions: Vec<Operation>,
) -> AbilityDefinition {
    AbilityDefinition {
        id: id.into(),
        kind,
        targets,
        instructions,
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
    }
}

pub(crate) fn fixture_forest(id: &str) -> CardDefinition {
    CardDefinition {
        layout: Default::default(),
        secondary_face: None,
        id: id.into(),
        name: "Forest".into(),
        card_types: vec![CardType::Land],
        legendary: false,
        basic: true,
        snow: false,
        world: false,
        token: false,
        subtypes: vec!["forest".into()],
        power: None,
        toughness: None,
        keywords: vec![],
        colors: vec![],
        color_identity: vec![ManaColor::Green],
        mana_cost: None,
        aura_enchant: None,
        abilities: vec![fixture_ability(
            format!("{id}:static:front:intrinsic-mana-forest"),
            AbilityKind::Activated {
                activation: ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Priority,
                    cost: ActivationCost {
                        mana: ManaCost { generic: 0, colored: [0; 6] },
                        tap_source: true,
                        untap_source: false,
                        sacrifice_source: false,
                        exile_source: false,
                        discard_source: false,
                        life_payment: 0,
                        energy_payment: 0,
                        loyalty_delta: None,
                        crew_power: None,
                        selected_cost: None,
                        station: None,
                    },
                    result: ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 1, 0])),
                    spend_restriction: None,
                    requirements: Default::default(),
                },
            },
            vec![],
            vec![],
        )],
        source: fixture_card_provenance(),
        saga_final_chapter: None,
    }
}

pub(crate) fn test_instant_card(id: &str, name: &str, ability_id: &str, token_id: &str) -> CardDefinition {
    CardDefinition {
        layout: Default::default(),
        secondary_face: None,
        id: id.to_owned(),
        name: name.to_owned(),
        card_types: vec![CardType::Instant],
        legendary: false,
        basic: false,
        snow: false,
        world: false,
        token: false,
        subtypes: Vec::new(),
        power: None,
        toughness: None,
        keywords: Vec::new(),
        colors: vec![ManaColor::White],
        color_identity: vec![ManaColor::White],
        mana_cost: Some(ManaCost {
            generic: 1,
            colored: [1, 0, 0, 0, 0, 0],
        }),
        aura_enchant: None,
        abilities: vec![fixture_ability(
            ability_id,
            AbilityKind::Spell,
            Vec::new(),
            vec![Operation::CreateToken {
                token: token_id.to_owned(),
                count: 1,
                recipient: None,
                tapped: false,
                attacking: false,
                cleanup: None,
            }],
        )],
        source: fixture_card_provenance(),
        saga_final_chapter: None,
    }
}

pub(crate) const VALIDATION_CARD_ID: &str = "10000000-0000-4000-8000-000000000001";

pub(crate) fn validation_zero_mana() -> ManaCost {
    ManaCost {
        generic: 0,
        colored: [0; 6],
    }
}

pub(crate) fn validation_base_card(card_types: Vec<CardType>) -> CardDefinition {
    CardDefinition {
        layout: Default::default(),
        secondary_face: None,
        id: VALIDATION_CARD_ID.into(),
        name: "Validation Fixture".into(),
        card_types,
        legendary: false,
        basic: false,
        snow: false,
        world: false,
        token: false,
        subtypes: Vec::new(),
        power: None,
        toughness: None,
        keywords: Vec::new(),
        colors: Vec::new(),
        color_identity: Vec::new(),
        mana_cost: Some(validation_zero_mana()),
        aura_enchant: None,
        abilities: Vec::new(),
        source: CardProvenance {
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            card_program_fingerprint: "0".repeat(64),
            commander_legal: true,
        },
            saga_final_chapter: None,
    }
}
