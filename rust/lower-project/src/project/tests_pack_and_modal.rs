use super::*;
use super::test_support::{
    sample_provenance_input, sample_config, sample_metadata, sample_finding, sample_card, sample_implicit_spell, sample_tap_mana_ability, make_entry, HEX40, HEX64_A, HEX64_B, HEX64_C, HEX64_D, HEX64_E, HEX64_F, HEX64_1,
};
use np_card_program::artifacts::AbilityDefinition;
use np_card_program::artifacts::AbilityKind;
use np_card_program::artifacts::ActivationAccess;
use np_card_program::artifacts::ActivationCost;
use np_card_program::artifacts::ActivationResult;
use np_card_program::artifacts::ActivationSpec;
use np_card_program::artifacts::ActivationTiming;
use np_card_program::artifacts::CardProvenance;
use np_card_program::artifacts::CardType;
use np_card_program::artifacts::ProgramRegistry as Catalog;
use np_card_program::artifacts::ManaColor;
use np_card_program::artifacts::ManaCost;
use np_card_program::artifacts::ManaOutput;
use np_card_program::artifacts::Operation;
use np_card_program::artifacts::activation_requirements::ActivationRequirements;
use serde_json::json;


use super::tests_capture_and_slots::{make_blocked_entry, sample_token, sample_token_spell};

#[test]
fn emit_verified_pack_round_trips_real_creature_land_and_token_card() {
    let creature_id = "00000000-0000-0000-0000-000000000001";
    let land_id = "00000000-0000-0000-0000-000000000002";
    let sorcery_id = "00000000-0000-0000-0000-000000000003";
    let land_mana_id = format!("{land_id}:mana:front");
    let sorcery_spell_id = format!("{sorcery_id}:spell:front");
    let token = sample_token(sorcery_id, &sorcery_spell_id);

    let creature = sample_card(
        creature_id,
        "Sample Soldier",
        vec![CardType::Creature],
        true,
        false,
        vec![sample_implicit_spell(creature_id, "front")],
        vec![Keyword::Flying],
    );
    let land = sample_card(
        land_id,
        "Plains",
        vec![CardType::Land],
        false,
        true,
        vec![sample_tap_mana_ability(&land_mana_id)],
        Vec::new(),
    );
    let sorcery = sample_card(
        sorcery_id,
        "Call Soldier",
        vec![CardType::Sorcery],
        false,
        false,
        vec![sample_token_spell(sorcery_id, &token.id)],
        Vec::new(),
    );

    let entries = vec![
        make_entry(
            land,
            vec![sample_finding(
                &land_mana_id,
                "front",
                Some(1),
                Some("activated"),
                vec![],
            )],
            Vec::new(),
        ),
        make_entry(
            creature,
            vec![sample_finding(
                &format!("{creature_id}:kw:flying"),
                "front",
                Some(1),
                Some("printed_keywords"),
                vec!["flying"],
            )],
            Vec::new(),
        ),
        make_entry(
            sorcery,
            vec![sample_finding(
                &sorcery_spell_id,
                "front",
                Some(1),
                Some("spell"),
                vec![],
            )],
            vec![token],
        ),
    ];

    let (bytes, receipt) =
        emit_verified_pack(entries, &sample_config()).expect("pack emission should succeed");
    assert_eq!(receipt.cards_included, 3);
    assert_eq!(receipt.tokens_included, 1);
    assert_eq!(receipt.fingerprint.len(), 64);

    let catalog = Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview)
        .expect("emitted pack must pass Catalog::from_json_for");
    assert_eq!(catalog.fingerprint(), receipt.fingerprint);
}

#[test]
fn emit_verified_pack_deduplicates_identical_tokens_and_rejects_conflicting_tokens() {
    let id = "00000000-0000-0000-0000-000000000010";
    let spell_id = format!("{id}:spell:front");
    let tok_a = sample_token(id, &spell_id);
    let mut tok_conflict = tok_a.clone();
    tok_conflict.power = Some(3);
    let card = sample_card(
        id,
        "Token Maker",
        vec![CardType::Sorcery],
        false,
        false,
        vec![sample_token_spell(id, &tok_a.id)],
        Vec::new(),
    );
    let findings = vec![sample_finding(
        &spell_id,
        "front",
        Some(1),
        Some("spell"),
        vec![],
    )];

    let (_, receipt) = emit_verified_pack(
        vec![make_entry(
            card.clone(),
            findings.clone(),
            vec![tok_a.clone(), tok_a.clone()],
        )],
        &sample_config(),
    )
    .expect("identical tokens should deduplicate");
    assert_eq!(receipt.tokens_included, 1);

    let err = emit_verified_pack(
        vec![make_entry(card, findings, vec![tok_a, tok_conflict])],
        &sample_config(),
    )
    .expect_err("conflicting duplicate tokens must fail closed");
    assert!(err.contains("conflicting duplicate token"));
}

#[test]
fn emit_verified_pack_rejects_missing_provenance_without_zero_stubs() {
    let id = "00000000-0000-0000-0000-000000000011";
    let card = sample_card(
        id,
        "Vanilla Bear",
        vec![CardType::Creature],
        false,
        false,
        vec![sample_implicit_spell(id, "front")],
        Vec::new(),
    );
    let mut config = sample_config();
    config.provenance.capability_evidence_fingerprint = None;
    let err = emit_verified_pack(vec![make_entry(card, Vec::new(), Vec::new())], &config)
        .expect_err("missing provenance field must fail closed");
    assert!(err.contains("capability_evidence_fingerprint"));
}

#[test]
fn emit_verified_pack_resolves_deck_by_name_and_oracle_id_and_rejects_off_size() {
    let cmd_id = "00000000-0000-0000-0000-000000000020";
    let land_id = "00000000-0000-0000-0000-000000000021";
    let land_mana_id = format!("{land_id}:mana:front");
    let cmd = sample_card(
        cmd_id,
        "Test Commander",
        vec![CardType::Creature],
        true,
        false,
        vec![sample_implicit_spell(cmd_id, "front")],
        Vec::new(),
    );
    let land = sample_card(
        land_id,
        "Plains",
        vec![CardType::Land],
        false,
        true,
        vec![sample_tap_mana_ability(&land_mana_id)],
        Vec::new(),
    );

    let entries = vec![
        make_entry(cmd, Vec::new(), Vec::new()),
        make_entry(
            land,
            vec![sample_finding(
                &land_mana_id,
                "front",
                Some(1),
                Some("activated"),
                vec![],
            )],
            Vec::new(),
        ),
    ];

    let mut config = sample_config();
    config.decks = vec![DeckConfigInput {
        name: "Valid Mono W".to_owned(),
        commander: "test commander".to_owned(),
        main: vec![DeckEntryInput {
            card: land_id.to_owned(),
            quantity: 99,
        }],
    }];
    let (_, receipt) =
        emit_verified_pack(entries.clone(), &config).expect("valid 100-card deck should emit");
    assert_eq!(receipt.decks_included, 1);

    config.decks[0].main[0].quantity = 98;
    let err = emit_verified_pack(entries, &config).expect_err("off-size deck must fail closed");
    assert!(err.contains("99"));
}

#[test]
fn emit_verified_pack_decks_only_scope_excludes_unrelated_lowered_cards() {
    let cmd_id = "00000000-0000-0000-0000-000000000030";
    let land_id = "00000000-0000-0000-0000-000000000031";
    let extra_id = "00000000-0000-0000-0000-000000000032";
    let land_mana_id = format!("{land_id}:mana:front");

    let entries = vec![
        make_entry(
            sample_card(
                cmd_id,
                "Deck Commander",
                vec![CardType::Creature],
                true,
                false,
                vec![sample_implicit_spell(cmd_id, "front")],
                Vec::new(),
            ),
            Vec::new(),
            Vec::new(),
        ),
        make_entry(
            sample_card(
                land_id,
                "Plains",
                vec![CardType::Land],
                false,
                true,
                vec![sample_tap_mana_ability(&land_mana_id)],
                Vec::new(),
            ),
            vec![sample_finding(
                &land_mana_id,
                "front",
                Some(1),
                Some("activated"),
                vec![],
            )],
            Vec::new(),
        ),
        make_entry(
            sample_card(
                extra_id,
                "Unrelated Extra",
                vec![CardType::Creature],
                false,
                false,
                vec![sample_implicit_spell(extra_id, "front")],
                Vec::new(),
            ),
            Vec::new(),
            Vec::new(),
        ),
    ];

    let mut config = sample_config();
    config.scope = PackScope::DecksOnly;
    config.decks = vec![DeckConfigInput {
        name: "Scoped Deck".to_owned(),
        commander: cmd_id.to_owned(),
        main: vec![DeckEntryInput {
            card: "Plains".to_owned(),
            quantity: 99,
        }],
    }];

    let (_, receipt) =
        emit_verified_pack(entries, &config).expect("decks-only scope should emit");
    assert_eq!(receipt.cards_included, 2);
    assert_eq!(receipt.cards_skipped, 1);
    assert!(!receipt.included_oracle_ids.iter().any(|id| id == extra_id));
}

#[test]
fn emit_verified_pack_rejects_blocked_cards_unless_allow_partial() {
    let id = "00000000-0000-0000-0000-000000000040";
    let blocked_id = "00000000-0000-0000-0000-000000000041";
    let card = sample_card(
        id,
        "Allowed Bear",
        vec![CardType::Creature],
        false,
        false,
        vec![sample_implicit_spell(id, "front")],
        Vec::new(),
    );
    let entries = vec![
        make_entry(card, Vec::new(), Vec::new()),
        make_blocked_entry(blocked_id, "Blocked Card", "unsupported mechanic"),
    ];

    let err = emit_verified_pack(entries.clone(), &sample_config())
        .expect_err("blocked card must fail closed without allow_partial");
    assert!(err.contains(blocked_id));

    let mut config = sample_config();
    config.allow_partial = true;
    let (_, receipt) =
        emit_verified_pack(entries, &config).expect("allow_partial should skip blocked card");
    assert_eq!(receipt.cards_included, 1);
    assert_eq!(receipt.cards_skipped, 1);
}

#[test]
fn emit_verified_pack_rejects_decks_on_non_commander_review_profile() {
    let cmd_id = "00000000-0000-0000-0000-000000000050";
    let card = sample_card(
        cmd_id,
        "Duel Commander",
        vec![CardType::Creature],
        true,
        false,
        vec![sample_implicit_spell(cmd_id, "front")],
        Vec::new(),
    );
    let mut config = sample_config();
    config.profile = CapabilityProfile::CommanderDuel;
    config.provenance.profile = Some("commander_duel".to_owned());
    config.decks = vec![DeckConfigInput {
        name: "Invalid Duel Deck".to_owned(),
        commander: cmd_id.to_owned(),
        main: vec![DeckEntryInput {
            card: cmd_id.to_owned(),
            quantity: 99,
        }],
    }];
    let mut entry = make_entry(card, Vec::new(), Vec::new());
    entry.metadata.capability_profile = Some("commander_duel".to_owned());

    let err = emit_verified_pack(vec![entry], &config)
        .expect_err("decks on commander_duel must fail closed");
    assert!(err.contains("commander_review"));
}

#[test]
fn siege_pack_binds_defense_and_reverse_spell_to_the_intrinsic_trigger() {
    use artifacts::{CardFaceDefinition, CardLayout, CardType, CounterKind, EntryRule, ObjectPredicate, TriggerEvent};
    use artifacts::entry::IntrinsicCounterType;
    use np_card_program::event_spec::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing};
    use np_game_types::object::Zone;
    use serde_json::json;

    let id = "00000000-0000-4000-8000-000000000181";
    let (front, reverse) = ("Rampart", "Lookout");
    let defense_id = format!("{id}:static:{front}:intrinsic-entry-defense");
    let trigger_id = format!("{id}:trigger:{front}:intrinsic-siege-defeat");
    let reverse_spell_id = format!("{id}:spell:{reverse}");
    let mut defense = sample_implicit_spell(id, front);
    defense.id = defense_id.clone();
    defense.kind = AbilityKind::Entry { rule: EntryRule::IntrinsicCounter {
        amount: 3, counter: CounterKind::Defense, required_type: Some(IntrinsicCounterType::Battle),
    }};
    let mut defeat = sample_implicit_spell(id, front);
    defeat.id = trigger_id.clone();
    defeat.kind = AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
        source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember,
        limit: None, intervening: None,
        timing: Timing::CounterRemoved {
            owner_only: false,
            subject: SubjectRelation::Source,
            predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
            counter: Some("defense".into()), last_only: true, exile_source: false,
        },
    })};
    defeat.instructions = vec![Operation::SiegeDefeatCast];
    let mut card = sample_card(id, "Rampart // Lookout", vec![CardType::Battle], false, false,
        vec![sample_implicit_spell(id, front), defense, defeat], vec![]);
    card.layout = CardLayout::Transform;
    card.subtypes = vec!["siege".into()];
    card.secondary_face = Some(CardFaceDefinition {
        face_id: reverse.into(), name: reverse.into(), card_types: vec![CardType::Creature],
        legendary: false, basic: false, snow: false, world: false, subtypes: vec!["soldier".into()],
        power: Some(2), toughness: Some(2), loyalty: None, defense: None, keywords: vec![],
        colors: vec![artifacts::ManaColor::White], mana_cost: None, aura_enchant: None,
        saga_final_chapter: None, abilities: vec![sample_implicit_spell(id, reverse)],
    });
    let mut source = sample_finding(&defense_id, front, Some(1), Some("entry"), vec![]);
    source.ability_id = format!("static:{front}:intrinsic-entry-defense");
    source.event = "intrinsic_entry".into();
    source.active_zone = "all".into();
    source.template_id = Some("intrinsic_entry_counter".into());
    source.capabilities = vec!["counter.producer.intrinsic_entry".into()];
    let input: ProjectionInput = serde_json::from_value(json!({
        "record":{"oracle_id":id,"name":"Rampart // Lookout","layout":"transform","faces":[
            {"name":front,"type_line":"Battle — Siege","defense":"3","mana_cost":"{1}{W}"},
            {"name":reverse,"type_line":"Creature — Soldier","mana_cost":""}
        ]},
        "program":{"oracle_id":id,"faces":[
            {"face_id":reverse,"name":reverse,"type_line":"Creature — Soldier"},
            {"face_id":front,"name":front,"type_line":"Battle — Siege"}
        ]}
    })).unwrap();
    let proof = siege::printed_source(&input, 6).unwrap();
    let emit = |card, proof| {
        let mut entry = make_entry(card, vec![source.clone()], vec![]);
        entry.metadata.printed_siege = proof;
        emit_verified_pack(vec![entry], &sample_config())
    };
    let (bytes, _) = emit(card.clone(), Some(proof.clone())).unwrap();
    Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap();
    let raw: serde_json::Value = serde_json::from_slice(&bytes).unwrap();
    let index = raw["source_slots"]["cards"][0]["slots"].as_array().unwrap().iter()
        .position(|slot| slot["key"] == trigger_id).unwrap();
    let slot = &raw["source_slots"]["cards"][0]["slots"][index];
    assert_eq!(slot["face_id"], front);
    assert!(slot["source_line"].is_null());
    assert_eq!(slot["representation"]["kind"], "intrinsic_siege_defeat");
    assert_eq!(slot["representation"]["defense_entry"], defense_id);
    assert_eq!(slot["representation"]["reverse_spell"], reverse_spell_id);
    for (field, replacement) in [
        ("printed_defense", json!(4)),
        ("reverse_spell", json!(format!("{id}:spell:{front}"))),
        ("defense_entry", json!(trigger_id)),
    ] {
        let mut wire = raw.clone();
        wire["source_slots"]["cards"][0]["slots"][index]["representation"][field] = replacement;
        let checksum = projection::canonical_json_sha256(&wire["source_slots"], "receipt_sha256").unwrap();
        wire["source_slots"]["receipt_sha256"] = json!(checksum);
        // Keep the envelope intact so the mutated proof reaches the slot verifier.
        wire["fingerprint"] = json!(projection::canonical_json_sha256(&wire, "fingerprint").unwrap());
        let bytes = serde_json::to_vec(&wire).unwrap();
        let rejected = Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview)
            .err().expect("malformed Siege proof must be denied");
        assert!(rejected.to_string().contains("Siege defeat differs"), "{rejected}");
    }
    assert!(emit(card.clone(), None).is_err());
    let mut changed_defense = card.clone();
    let AbilityKind::Entry { rule: EntryRule::IntrinsicCounter { amount, .. } }
        = &mut changed_defense.abilities[1].kind else { panic!("missing defense rule"); };
    *amount = 4;
    assert!(emit(changed_defense, Some(proof.clone())).is_err());
    let mut swapped = proof.clone();
    std::mem::swap(&mut swapped.front, &mut swapped.reverse);
    assert!(emit(card.clone(), Some(swapped)).is_err());
    let mut priced = card.clone();
    priced.secondary_face.as_mut().unwrap().mana_cost = card.mana_cost;
    assert!(emit(priced, Some(proof.clone())).is_err());
    card.secondary_face.as_mut().unwrap().abilities[0].instructions.push(Operation::Draw { amount: 1 });
    assert!(emit(card, Some(proof)).is_err());
}

#[test]
fn modal_permanent_back_spell_emits_an_exact_synthetic_slot() {
    use artifacts::{CardFaceDefinition, CardLayout};
    let id = "00000000-0000-0000-0000-000000000061";
    let (front, back) = ("Craft", "Tool");
    let mut card = sample_card(
        id, "Craft // Tool", vec![CardType::Artifact], false, false,
        vec![sample_implicit_spell(id, front)], vec![],
    );
    card.layout = CardLayout::ModalDfc;
    card.secondary_face = Some(CardFaceDefinition {
        face_id: back.into(), name: back.into(), card_types: vec![CardType::Artifact],
        legendary: false, basic: false, snow: false, world: false,
        subtypes: vec![], power: None, toughness: None, loyalty: None, defense: None,
        keywords: vec![], colors: vec![], mana_cost: card.mana_cost, aura_enchant: None,
        saga_final_chapter: None, abilities: vec![sample_implicit_spell(id, back)],
    });
    let emit = |card| emit_verified_pack(vec![make_entry(card, vec![], vec![])], &sample_config());
    let (bytes, _) = emit(card.clone()).unwrap();
    Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap();
    let raw: serde_json::Value = serde_json::from_slice(&bytes).unwrap();
    let slot = &raw["source_slots"]["cards"][0]["slots"][0];
    assert_eq!(slot["face_id"], back);
    assert_eq!(slot["key"], format!("{id}:spell:{back}"));
    assert_eq!(slot["representation"]["kind"], "secondary_permanent_spell");
    assert!(slot["source_line"].is_null());

    let mut alias = card.clone();
    alias.secondary_face.as_mut().unwrap().abilities[0].id = format!("{id}:spell:Foreign");
    assert!(emit(alias).is_err());
    let mut extra = card.clone();
    extra.secondary_face.as_mut().unwrap().abilities[0].instructions.push(Operation::Draw { amount: 1 });
    assert!(emit(extra).is_err());
    card.layout = CardLayout::Transform;
    assert!(emit(card).is_err());
}

#[test]
fn modal_primary_spell_grant_binds_its_exact_life_and_owner_return() {
    use artifacts::{CardFaceDefinition, CardLayout, GrantedAbility, ObjectPredicate, TargetRequirement, TriggerEvent};
    use artifacts::quantity::AmountExpr;
    use artifacts::recipient::{CompanionGain, LifeBatch, RecipientRef};
    use np_card_program::event_spec::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming};
    use np_card_program::layer_spec::Modifier;
    use np_game_types::object::Zone;

    let id = "00000000-0000-0000-0000-000000000062";
    let (front, back) = ("Return", "Shore");
    let local = "trigger:Return:n1:granted";
    let event = "permanent.graveyard.self";
    let mut parent = sample_implicit_spell(id, front);
    let body = AbilityDefinition {
        id: local.into(),
        kind: AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone {
                transition: ZoneTiming::PutIntoGraveyard, subject: SubjectRelation::Source,
                predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
                token: None, mana_value_at_most: None, equipped: None,
            },
            cardinality: Cardinality::EachMember, limit: None, intervening: None,
        }) },
        instructions: vec![Operation::ReturnDeathArrivalTappedToOwner],
        ..parent.clone()
    };
    parent.targets.push(TargetRequirement::Creature);
    parent.instructions = vec![
        Operation::LifeBatch { batch: LifeBatch {
            amount: AmountExpr::Fixed(2), losers: RecipientRef::Controller, gain: CompanionGain::None,
        }},
        Operation::ModifyTarget {
            target: 0, condition: None,
            modifier: Modifier {
                granted_abilities: vec![GrantedAbility::Triggered {
                    ability_id: local.into(), event: event.into(),
                    label: "Return when this creature dies".into(), body: Some(Box::new(body)),
                }],
                ..Default::default()
            },
        },
    ];
    let mut parent_slot = sample_finding(&parent.id, front, Some(1), Some("spell"), vec![]);
    parent_slot.event = "resolve".into();
    parent_slot.active_zone = "stack".into();
    parent_slot.ability_id = format!("spell:{front}");
    let mut grant = sample_finding(&format!("{id}:{local}"), front, Some(1), Some("spell_granted_triggered"), vec![]);
    grant.event = event.into();
    grant.ability_id = local.into();
    let mana = sample_tap_mana_ability(&format!("{id}:ability:ab1"));
    let mut land_slot = sample_finding(&mana.id, back, Some(1), Some("activated"), vec![]);
    land_slot.ability_id = "ability:ab1".into();
    land_slot.event = "activate".into();

    let mut card = sample_card(
        id, "Return // Shore", vec![CardType::Instant], false, false, vec![parent], vec![],
    );
    card.layout = CardLayout::ModalDfc;
    card.secondary_face = Some(CardFaceDefinition {
        face_id: back.into(), name: back.into(), card_types: vec![CardType::Land],
        legendary: false, basic: false, snow: false, world: false,
        subtypes: vec![], power: None, toughness: None, loyalty: None, defense: None,
        keywords: vec![], colors: vec![], mana_cost: None, aura_enchant: None,
        saga_final_chapter: None, abilities: vec![mana],
    });
    let rows = vec![parent_slot, grant, land_slot];
    let verify = |card: &CardDefinition, rows: &[AbilityFinding]| {
        build_card_slots_for_projection(card, rows, &sample_metadata(), 6)
    };
    assert!(verify(&card, &rows).is_ok());
    let mut foreign = rows.clone();
    foreign[1].face_id = Some(back.into());
    assert!(verify(&card, &foreign).is_err());
    let mut line = rows.clone();
    line[1].line = Some(2);
    assert!(verify(&card, &line).is_err());
    assert!(verify(&card, &[rows[0].clone(), rows[2].clone()]).is_err());
    card.abilities[0].instructions.swap(0, 1);
    assert!(verify(&card, &rows).is_err());
}

#[test]
fn named_adventure_and_split_slots_roundtrip_and_reject_cross_face_claims() {
    use np_card_program::artifacts::{CardFaceDefinition, CardLayout};
    let id = "00000000-0000-0000-0000-000000000060";
    let front = "Copper Scout";
    let back = "Trace a Path";
    let spell_finding = |face: &str| {
        let mut finding = sample_finding(
            &format!("{id}:spell:{face}"), face, Some(1), Some("spell"), vec![],
        );
        finding.ability_id = format!("spell:{face}");
        finding.event = "resolve".into();
        finding.active_zone = "stack".into();
        finding
    };
    let mut spell = sample_implicit_spell(id, back);
    spell.instructions.push(Operation::Draw { amount: 1 });
    let mut card = sample_card(
        id, &format!("{front} // {back}"), vec![CardType::Creature], false, false,
        vec![sample_implicit_spell(id, front)], vec![],
    );
    card.layout = CardLayout::Adventure;
    card.secondary_face = Some(CardFaceDefinition {
        face_id: back.into(), name: back.into(), card_types: vec![CardType::Sorcery],
        legendary: false, basic: false, snow: false, world: false,
        subtypes: vec!["adventure".into()], power: None, toughness: None,
        loyalty: None, defense: None, keywords: vec![], colors: vec![ManaColor::White],
        mana_cost: card.mana_cost, aura_enchant: None, saga_final_chapter: None,
        abilities: vec![spell],
    });
    let emit = |card: CardDefinition, findings| {
        emit_verified_pack(vec![make_entry(card, findings, vec![])], &sample_config())
    };
    assert_eq!(projection::primary_slot_face(&card, 6).unwrap(), front);
    assert!(projection::primary_slot_face(&card, 5).is_err());
    assert_eq!(projection::implicit_spell_id(&card, 6).unwrap(), card.abilities[0].id);
    let (bytes, _) = emit(card.clone(), vec![spell_finding(back)]).unwrap();
    Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap();
    let raw: serde_json::Value = serde_json::from_slice(&bytes).unwrap();
    let slots = &raw["source_slots"]["cards"][0];
    assert_eq!(slots["implicit_permanent_spell"], true);
    assert_eq!(slots["slots"][0]["face_id"], back);
    let ability_wire = &raw["cards"][0]["secondary_face"]["abilities"][0];
    assert_eq!(slots["slots"][0]["representation"]["wire_sha256"],
        projection::canonical_json_sha256(ability_wire, "").unwrap());

    let mut wrong = spell_finding(back);
    wrong.face_id = Some(front.into());
    assert!(emit(card.clone(), vec![wrong]).is_err());
    let mut forged = card.clone();
    forged.abilities[0].id = format!("{id}:spell:front");
    assert!(emit(forged, vec![spell_finding(back)]).is_err());
    let mut alias = card.clone();
    alias.secondary_face.as_mut().unwrap().face_id = "foreign".into();
    assert!(projection::primary_slot_face(&alias, 6).is_err());
    alias.secondary_face.as_mut().unwrap().face_id = "back".into();
    assert_eq!(projection::primary_slot_face(&alias, 6).unwrap(), "front");
    assert!(emit(alias, vec![spell_finding(back)]).is_err());
    let mut empty = card.clone();
    empty.secondary_face.as_mut().unwrap().abilities[0].instructions.clear();
    assert!(emit(empty, vec![spell_finding(back)]).is_err());
    let mut orphan = card.clone();
    orphan.secondary_face.as_mut().unwrap().abilities[0].id = format!("{id}:spell:other");
    assert!(emit(orphan, vec![spell_finding(back)]).is_err());

    card.layout = CardLayout::Split;
    card.card_types = vec![CardType::Instant];
    card.subtypes.clear();
    card.power = None;
    card.toughness = None;
    card.abilities[0].instructions.push(Operation::GainLife { amount: 2 });
    card.secondary_face.as_mut().unwrap().subtypes.clear();
    let mut swapped = card.clone();
    std::mem::swap(
        &mut swapped.abilities[0].id,
        &mut swapped.secondary_face.as_mut().unwrap().abilities[0].id,
    );
    assert!(projection::primary_slot_face(&swapped, 6).is_err());
    // Captures need not put the left spell first.
    let (bytes, _) = emit(card.clone(), vec![spell_finding(back), spell_finding(front)]).unwrap();
    Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap();
    let raw: serde_json::Value = serde_json::from_slice(&bytes).unwrap();
    assert_eq!(raw["source_slots"]["cards"][0]["implicit_permanent_spell"], false);
    assert!(emit(card.clone(), vec![spell_finding(front)]).is_err());
    assert!(emit(card.clone(), vec![spell_finding(back)]).is_err());
    assert!(emit(card, vec![spell_finding(front), spell_finding(front)]).is_err());
}

#[test]
fn delayed_spell_receipts_require_the_schedule_and_exact_child() {
    use artifacts::instruction::{
        CastPermissionGrant, DelayedScheduleTiming, NextCastSpellScope,
        StackCopySource, StackCopyTargetMode, TemporaryCastTimingScope,
    };
    use artifacts::quantity::AmountExpr;
    let id = "40000000-0000-0000-0000-000000000001";
    let parent = sample_implicit_spell(id, "front");
    let mut finding = sample_finding(&parent.id, "front", Some(2), Some("spell"), vec![]);
    finding.ability_id = "spell:front".into();
    finding.event = "resolve".into();
    finding.active_zone = "stack".into();
    let copy = Operation::CopyStackItem {
        source: StackCopySource::EventSpellCopySource,
        target_mode: StackCopyTargetMode::Retarget,
    };
    for (effect, prelude, timing, body) in [
        ("modify_stats_until_end_of_turn", Operation::ModifyTargetDynamic {
            target: 0, power: AmountExpr::Fixed(2), toughness: AmountExpr::Fixed(0),
            keywords: vec![], up_to: None, condition: None,
        }, DelayedScheduleTiming::NextAnyUpkeep, vec![Operation::Draw { amount: 1 }]),
        ("resolve_fixed_object_action", Operation::BecomeBlocked { target: 0 },
            DelayedScheduleTiming::NextAnyUpkeep, vec![Operation::Draw { amount: 1 }]),
        ("counter_stack_target", Operation::CounterStackTarget {
            target: 0, destination: artifacts::instruction::CounterTargetDestination::Graveyard,
        }, DelayedScheduleTiming::NextOwnUpkeep, vec![Operation::OfferOptionalManaPayment {
            payer: artifacts::RecipientRef::Controller,
            price: artifacts::ManaCost { generic: 3, colored: [0, 2, 0, 0, 0, 0] },
            then_body: vec![], else_body: vec![Operation::LoseOnUnpaidUpkeep],
        }]),
        ("grant_cast_permission", Operation::GrantCastPermission {
            grant: CastPermissionGrant::TemporaryTiming {
                scope: TemporaryCastTimingScope::SorcerySpells, until_controller_next_turn: false,
            },
        }, DelayedScheduleTiming::SameTurnNextSpellCast {
            scope: NextCastSpellScope::InstantOrSorcery, maximum_mana_value: None,
        }, vec![copy.clone(), copy.clone()]),
    ] {
        let mut spell = parent.clone();
        if matches!(timing, DelayedScheduleTiming::NextAnyUpkeep) {
            spell.targets.push(artifacts::TargetRequirement::Creature);
        } else if matches!(timing, DelayedScheduleTiming::NextOwnUpkeep) {
            spell.targets.push(artifacts::TargetRequirement::StackSpell {
                exclude_self: true, predicate: None,
            });
        }
        let child = AbilityDefinition {
            id: format!("{}:delayed:1", parent.id),
            kind: AbilityKind::Triggered { event: artifacts::TriggerEvent::DelayedBoundary },
            instructions: body,
            ..parent.clone()
        };
        spell.instructions = vec![prelude, Operation::ScheduleDelayedTrigger {
            timing, ability_id: child.id.clone(), bind_source: false, object_binding: None,
        }];
        finding.effect_ops = vec![effect.into(), "delayed_trigger".into()];
        let card = sample_card(id, "Delayed spell", vec![CardType::Instant],
            false, false, vec![spell, child.clone()], vec![]);
        let verify = |card, finding, version| build_card_slots_for_projection(
            card, std::slice::from_ref(finding), &sample_metadata(), version,
        );
        assert!(verify(&card, &finding, 6).is_ok());
        assert!(verify(&card, &finding, 5).is_err());
        let mut wrong = finding.clone();
        wrong.face_id = Some("back".into());
        assert!(verify(&card, &wrong, 6).is_err());
        let mut altered = card.clone();
        altered.abilities[1].instructions.push(Operation::Draw { amount: 1 });
        assert!(verify(&altered, &finding, 6).is_err());
        let mut missing_schedule = card.clone();
        missing_schedule.abilities[0].instructions.pop();
        assert!(verify(&missing_schedule, &finding, 6).is_err());
        let mut missing = card.clone();
        missing.abilities.pop();
        assert!(verify(&missing, &finding, 6).is_err());
    }
}

#[test]
fn miracle_projector_emits_reveal_and_paid_trigger_as_distinct_bound_slots() {
    use np_lowering::lowering::miracle::{CAST, REVEAL};
    use np_card_program::artifacts::{AbilityKind, CastPermission, ManaCost};
    let id = "3db95f82-fa08-4c98-91c0-e97c9399f84b";
    let spell = sample_implicit_spell(id, "front");
    let mut trigger = spell.clone();
    trigger.id = format!("{id}:trigger:front:n2");
    trigger.kind = AbilityKind::CastPermission { permission: CastPermission::Miracle {
        mana: ManaCost { generic: 0, colored: [1, 0, 0, 0, 0, 0] }, x_units: 0,
    } };
    let card = sample_card(id, "Miracle proof fixture", vec![CardType::Sorcery], false, false,
        vec![spell.clone(), trigger.clone()], vec![]);
    let mut reveal = sample_finding(&format!("{id}:static:front:n2"), "front", Some(2), None, vec![]);
    reveal.ability_id = "static:front:n2".into();
    reveal.template_id = Some("miracle-fixed-mana-reveal-v1".into());
    reveal.event = REVEAL.into();
    reveal.active_zone = "all".into();
    reveal.handler_ids = vec!["action.draw.miracle-reveal.v1".into()];
    reveal.capabilities = [
        "casting.miracle.fixed_mana", "trigger.placement.apnap",
        "zone.draw.library_to_hand", "zone.draw.reveal_as_drawn",
    ].into_iter().map(str::to_owned).collect();
    let mut cast = sample_finding(&trigger.id, "front", Some(2), Some("cast_permission"), vec![]);
    cast.ability_id = "trigger:front:n2".into();
    cast.template_id = Some("miracle-linked-cast-trigger-v1".into());
    cast.event = CAST.into();
    cast.active_zone = "hand".into();
    cast.handler_ids = vec!["casting.miracle.trigger.v1".into()];
    cast.effect_ops = vec!["miracle_cast_choice".into()];
    cast.capabilities = reveal.capabilities.clone();
    let ordinary = sample_finding(&spell.id, "front", Some(1), Some("spell"), vec![]);
    let check = |reveal: AbilityFinding, cast: AbilityFinding| build_card_slots_for_projection(
        &card, &[ordinary.clone(), reveal, cast], &sample_metadata(), 6,
    );
    check(reveal.clone(), cast.clone()).unwrap();
    let projected = np_lowering::lowering::miracle::reveal_source_slot(
        &card, &reveal, &[ordinary.clone(), reveal.clone(), cast.clone()], 6,
    ).unwrap();
    assert_eq!(projected.key, reveal.key);
    assert!(matches!(projected.representation,
        ProjectionSlotRepresentation::MiracleAsDrawnReveal { trigger: linked, .. }
            if linked == trigger.id));
    let mut bad_cast = cast.clone();
    bad_cast.active_zone = "stack".into();
    assert!(check(reveal.clone(), bad_cast).is_err());
    let mut bad_cast = cast.clone();
    bad_cast.effect_ops.clear();
    assert!(check(reveal.clone(), bad_cast).is_err());
    let mut bad_reveal = reveal;
    bad_reveal.template_id = Some("miracle-announced-x-reveal-v1".into());
    assert!(check(bad_reveal, cast).is_err());
}

#[test]
fn triggered_delayed_source_slots_bind_printed_owner_and_exact_child() {
    use artifacts::instruction::{
        DelayedFixedObjectAction, DelayedObjectBinding, DelayedScheduleTiming, NextCastSpellScope,
        StackCopySource, StackCopyTargetMode,
    };
    use np_card_program::event_spec::{
        Cardinality, SelfCombatDamageRecipient, SourceRoster, Subscription, Timing,
        death_observers::{DiesObserverFilter, DiesSubjectFilter},
    };
    let id = "40000000-0000-0000-0000-000000000026";
    let parent_key = format!("{id}:trigger:front:n2");
    let child_key = format!("{parent_key}:delayed:0");
    for equipped in [false, true] {
        let (event, source_event, effect, template, caps, timing, binding, instruction) =
            if equipped {
                (artifacts::TriggerEvent::DiesObserverFiltered {
                    source: SourceRoster::Battlefield,
                    filter: DiesObserverFilter { subject: DiesSubjectFilter::AttachedToSource,
                        ..DiesObserverFilter::default() },
                    intervening: None,
                }, "creature.dies", "reanimate", "fixed-typed-effect-public-zone-trigger-v1",
                vec!["attachment.reference.current_or_lki", "trigger.delayed.fixed_object_action",
                    "trigger.effect.fixed_event", "trigger.event.normalized_zone_change", "trigger.placement.apnap",
                    "zone.change.destination_replacement", "zone.composition.destination_result",
                    "zone.return.equipped_death_owner_next_end_step"],
                DelayedScheduleTiming::NextEndStep, Some(DelayedObjectBinding::EquippedCreatureDeathArrival),
                Operation::ApplyDelayedReferredObject {
                    action: DelayedFixedObjectAction::ReturnDeathArrivalToOwnerBattlefield,
                })
            } else {
                (artifacts::TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield,
                    timing: Timing::SelfCombatDamage {
                        recipient: SelfCombatDamageRecipient::Player, opponents_only: false,
                    },
                    cardinality: Cardinality::EachMember, limit: None, intervening: None,
                }), "damage.dealt.self", "delayed_trigger", "fixed-typed-effect-source-combat-damage-player-trigger-v1",
                vec!["trigger.delayed.next_cast_spell_copy", "trigger.effect.fixed_event",
                    "trigger.event.normalized_damage", "trigger.placement.apnap"],
                DelayedScheduleTiming::SameTurnNextSpellCast {
                    scope: NextCastSpellScope::InstantOrSorcery, maximum_mana_value: None,
                }, None,
                Operation::CopyStackItem {
                    source: StackCopySource::EventSpellCopySource, target_mode: StackCopyTargetMode::Retarget,
                })
            };
        let base = sample_implicit_spell(id, "front");
        let parent = AbilityDefinition {
            id: parent_key.clone(), kind: AbilityKind::Triggered { event },
            instructions: vec![Operation::ScheduleDelayedTrigger {
                timing, ability_id: child_key.clone(), bind_source: false, object_binding: binding,
            }],
            ..base.clone()
        };
        let child = AbilityDefinition {
            id: child_key.clone(), kind: AbilityKind::Triggered { event: artifacts::TriggerEvent::DelayedBoundary },
            instructions: vec![instruction], ..base.clone()
        };
        let mut card = sample_card(id, "Fixture", vec![if equipped { CardType::Artifact } else { CardType::Creature }],
            false, false, vec![base, parent, child], vec![]);
        if equipped { card.subtypes = vec!["equipment".into()]; }
        let mut finding = sample_finding(&parent_key, "front", Some(2), Some("triggered"), vec![]);
        finding.ability_id = "trigger:front:n2".into();
        finding.event = source_event.into();
        finding.active_zone = "battlefield".into();
        finding.effect_ops = vec![effect.into()];
        finding.template_id = Some(template.into());
        finding.capabilities = caps.into_iter().map(str::to_owned).collect();
        let verify = |card, source: &AbilityFinding| build_card_slots_for_projection(
            card, std::slice::from_ref(source), &sample_metadata(), 6,
        );
        assert!(verify(&card, &finding).is_ok());
        let mut wrongly_bound = card.clone();
        let Operation::ScheduleDelayedTrigger { bind_source, .. } =
            &mut wrongly_bound.abilities[1].instructions[0] else { panic!("missing schedule"); };
        *bind_source = true;
        assert!(verify(&wrongly_bound, &finding).is_err());
        let mut wrong_child = card.clone();
        wrong_child.abilities[2].instructions.push(Operation::Draw { amount: 1 });
        assert!(verify(&wrong_child, &finding).is_err());
        let mut wrong_proof = finding.clone();
        wrong_proof.capabilities.remove(0);
        assert!(verify(&card, &wrong_proof).is_err());
    }
}

#[test]
fn source_bound_graveyard_delay_requires_exact_trigger_and_optional_return() {
    use artifacts::instruction::{DelayedFixedObjectAction, DelayedObjectBinding, DelayedScheduleTiming};
    use artifacts::object_predicate::{PowerBound, SeatRelation};
    use artifacts::recipient::OptionalControlled;
    use artifacts::{ObjectPredicate, RecipientRef, TriggerEvent};
    use np_card_program::event_spec::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming};
    use np_game_types::object::Zone;

    let id = "40000000-0000-0000-0000-000000000015";
    let spell = sample_implicit_spell(id, "front");
    let parent_key = format!("{id}:trigger:front:n1");
    let child_key = format!("{parent_key}:delayed:0");
    let make_card = |power, actor, bind_source, use_union| {
        let creature_type = vec![CardType::Creature];
        let (types_all, types_any) = if use_union { (vec![], creature_type) } else { (creature_type, vec![]) };
        let parent = AbilityDefinition {
            id: parent_key.clone(),
            kind: AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield,
                timing: Timing::Zone {
                    transition: ZoneTiming::PutIntoGraveyard, subject: SubjectRelation::Any,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield], types_all, types_any,
                        owner: Some(SeatRelation::ContextController), power: Some(PowerBound::AtMost(power)),
                        ..Default::default()
                    },
                    token: None, mana_value_at_most: None, equipped: None,
                },
                cardinality: Cardinality::EachMember, limit: None, intervening: None,
            }) },
            instructions: vec![Operation::ScheduleDelayedTrigger {
                timing: DelayedScheduleTiming::NextEndStep, ability_id: child_key.clone(), bind_source,
                object_binding: Some(DelayedObjectBinding::SmallOwnedDeathArrival),
            }],
            ..spell.clone()
        };
        let child = AbilityDefinition {
            id: child_key.clone(),
            kind: AbilityKind::Triggered { event: TriggerEvent::DelayedBoundary },
            instructions: vec![Operation::OptionalControlled { optional: OptionalControlled {
                actor, body: vec![Operation::ApplyDelayedReferredObject {
                    action: DelayedFixedObjectAction::ReturnWhileSourcePresent,
                }],
            } }],
            ..spell.clone()
        };
        sample_card(id, "Delayed return", vec![CardType::Creature], false, false,
            vec![spell.clone(), parent, child], vec![])
    };
    let mut finding = sample_finding(&parent_key, "front", Some(1), Some("triggered"), vec![]);
    finding.ability_id = "trigger:front:n1".into();
    finding.event = "permanent.graveyard".into();
    finding.active_zone = "battlefield".into();
    finding.effect_ops = vec!["schedule_fixed_object_action".into()];
    finding.native_ops = vec!["schedule_delayed_trigger".into(), "optional_controlled".into()];
    finding.capabilities = ["effect.choice.optional_fixed", "trigger.delayed.fixed_object_action",
        "trigger.delayed.source_bound_graveyard_return"].into_iter().map(str::to_owned).collect();
    let verify = |card: &CardDefinition, finding: &AbilityFinding| build_card_slots_for_projection(
        card, std::slice::from_ref(finding), &sample_metadata(), 6,
    );
    for use_union in [false, true] {
        assert!(verify(&make_card(1, RecipientRef::Controller, true, use_union), &finding).is_ok());
    }
    for card in [make_card(2, RecipientRef::Controller, true, false),
        make_card(1, RecipientRef::ContextPlayer, true, false),
        make_card(1, RecipientRef::Controller, false, false)] {
        assert!(verify(&card, &finding).is_err());
    }
    let good = make_card(1, RecipientRef::Controller, true, false);
    let mut wrong_line = finding.clone();
    wrong_line.line = Some(2);
    assert!(verify(&good, &wrong_line).is_err());
    let mut wrong_event = finding.clone();
    wrong_event.event = "permanent.graveyard.self".into();
    assert!(verify(&good, &wrong_event).is_err());
    finding.capabilities.pop();
    assert!(verify(&good, &finding).is_err());
}


#[test]
fn pinned_top_library_land_and_mayhem_bind_their_strict_source_slots() {
    use np_card_program::permission_spec::static_permissions::StaticActionPermission;
    let options = ProjectionOptions {
        schema_version: 6, profile: CapabilityProfile::CommanderReview, threads: 1,
    };
    for (raw, block, row, permission) in [
        (include_str!("fixtures/radha_top_lands_capture.json"), "block-00043.jsonl", 437,
            StaticActionPermission::LookAndPlayOwnLibraryTopLands),
        (include_str!("fixtures/oscorp_mayhem_land_capture.json"), "block-00073.jsonl", 205,
            StaticActionPermission::MayhemOwnLand),
    ] {
        let (input, metadata) = decode_capture_value_with_metadata(
            serde_json::from_str(raw).unwrap(), Path::new(block), row,
        ).unwrap();
        let projected = project_one_full(&input, metadata, &options);
        assert_eq!(projected.row.status, CardStatus::Lowered, "{:?}", projected.row);
        let card = projected.card.as_ref().unwrap();
        assert!(card.abilities.iter().any(|ability|
            ability.kind == AbilityKind::StaticActionPermission { permission }));
        build_card_slots_for_projection(card, &projected.row.findings, &projected.metadata, 6).unwrap();

        if permission == StaticActionPermission::LookAndPlayOwnLibraryTopLands {
            let mut altered = input.clone();
            let source = altered.program.abilities.iter_mut()
                .find(|ability| ability.event == "action.permission").unwrap();
            source.handlers.iter_mut().find(|handler|
                handler["handler_id"] == "permission.action.library-top-visibility.v1")
                .unwrap()["visibility"] = json!("public");
            assert_eq!(lower_card_record(&altered.record,&altered.program,6).status,
                CardStatus::BlockedNative);
        }

        let mut config = sample_config();
        config.provenance.capability_registry_fingerprint =
            projected.metadata.capability_registry_fingerprint.clone();
        let (bytes, receipt) = emit_verified_pack(vec![projected], &config).unwrap();
        assert_eq!(receipt.cards_included, 1);
        assert!(Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).is_ok());
    }
}

#[test]
fn pinned_charge_activation_issues_only_its_exact_delayed_copy() {
    // Pinned Commander capture block-00058.jsonl, row 232.
    let (input, captured_metadata) = decode_capture_value_with_metadata(
        serde_json::from_str(include_str!("fixtures/rimefire_torque_capture.json")).unwrap(),
        Path::new("block-00058.jsonl"), 232,
    ).unwrap();
    let options = ProjectionOptions {
        schema_version: 6, profile: CapabilityProfile::CommanderReview, threads: 1,
    };
    let projected = project_one_full(&input, captured_metadata, &options);
    assert_eq!(projected.row.status, CardStatus::Lowered, "{:?}", projected.row);
    let mut config = sample_config();
    config.provenance.capability_registry_fingerprint =
        projected.metadata.capability_registry_fingerprint.clone();
    let (bytes, receipt) = emit_verified_pack(vec![projected.clone()], &config).unwrap();
    assert_eq!(receipt.cards_included, 1);
    let catalog = Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap();
    let source_id = format!("{}:ability:ab3", input.record.oracle_id);
    let child_id = format!("{source_id}:delayed:0");
    assert!(artifacts::cast_watch::charge_next_cast_copy_pair(
        catalog.ability(&source_id).unwrap(), catalog.ability(&child_id).unwrap(),
    ));

    let mut wrong_line = projected.clone();
    wrong_line.row.findings.iter_mut().find(|row| row.key == source_id).unwrap().line = Some(2);
    assert!(emit_verified_pack(vec![wrong_line], &config).is_err());

    let mut wrong_price = projected.clone();
    let parent = wrong_price.card.as_mut().unwrap().abilities.iter_mut()
        .find(|ability| ability.id == source_id).unwrap();
    let AbilityKind::Activated { activation } = &mut parent.kind else { panic!("missing activated parent"); };
    activation.requirements.source_counter.as_mut().unwrap().amount = 2;
    assert!(emit_verified_pack(vec![wrong_price], &config).is_err());

    let mut wrong_child = projected.clone();
    let child = wrong_child.card.as_mut().unwrap().abilities.iter_mut()
        .find(|ability| ability.id == child_id).unwrap();
    child.instructions.push(child.instructions[0].clone());
    assert!(emit_verified_pack(vec![wrong_child], &config).is_err());
}

#[test]
fn pinned_targeted_kicked_arrivals_bind_price_to_their_exact_result() {
    let options = ProjectionOptions {
        schema_version: 6, profile: CapabilityProfile::CommanderReview, threads: 1,
    };
    for (raw, shard, row, trigger_line) in [
        (include_str!("fixtures/tide_shaper_capture.json"), "block-00062.jsonl", 58, 2),
        (include_str!("fixtures/balduvian_atrocity_capture.json"), "block-00004.jsonl", 75, 3),
    ] {
        let (input, metadata) = decode_capture_value_with_metadata(
            serde_json::from_str(raw).unwrap(), Path::new(shard), row,
        ).unwrap();
        let projected = project_one_full(&input, metadata, &options);
        assert_eq!(projected.row.status, CardStatus::Lowered, "{:?}", projected.row);
        let mut config = sample_config();
        config.provenance.capability_registry_fingerprint =
            projected.metadata.capability_registry_fingerprint.clone();
        let (bytes, receipt) = emit_verified_pack(vec![projected.clone()], &config).unwrap();
        assert_eq!(receipt.cards_included, 1);
        let catalog = Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap();
        let result_id = format!("{}:trigger:front:n{trigger_line}", input.record.oracle_id);
        assert!(projection::is_kicked_targeted_entry_result(catalog.ability(&result_id).unwrap()));
        let price = catalog.ability(&format!("{}:spell:front", input.record.oracle_id))
            .unwrap().costs.as_ref().unwrap();
        assert_eq!(Some(price), projected.metadata.authored_spell_price.as_ref().map(|proof| &proof.2));

        let mut wrong_line = projected.clone();
        wrong_line.row.findings.iter_mut().find(|row| row.key == result_id).unwrap().line = Some(1);
        assert!(emit_verified_pack(vec![wrong_line], &config).is_err());

        // Neighboring runtime-legal target shapes still cannot support this exact receipt.
        let mut wrong_target = projected.clone();
        let result = wrong_target.card.as_mut().unwrap().abilities.iter_mut()
            .find(|ability| ability.id == result_id).unwrap();
        match &mut result.targets[0] {
            artifacts::TargetRequirement::OwnGraveyard { maximum_mana_value, .. } =>
                *maximum_mana_value = Some(4),
            artifacts::TargetRequirement::Object { predicate } =>
                predicate.controller = artifacts::ControllerRelation::ContextController,
            _ => panic!("unexpected kicked trigger target"),
        }
        assert!(!projection::is_kicked_targeted_entry_result(result));
        assert!(emit_verified_pack(vec![wrong_target], &config).is_err());
    }
}

#[test]
fn pinned_warping_wail_issues_its_modal_sacrifice_mana_source() {
    use artifacts::ActivationResult;
    let options = ProjectionOptions {
        schema_version: 6, profile: CapabilityProfile::CommanderReview, threads: 1,
    };
    // Pinned Commander capture block-00060.jsonl, row 56.
    let (input, captured_metadata) = decode_capture_value_with_metadata(
        serde_json::from_str(include_str!("fixtures/warping_wail_capture.json")).unwrap(),
        Path::new("block-00060.jsonl"), 56,
    ).unwrap();

    let projected = project_one_full(&input, captured_metadata, &options);
    assert_eq!(projected.row.status, CardStatus::Lowered, "{:?}", projected.row);
    let card = projected.card.as_ref().unwrap();
    let creator = card.spell_ability().unwrap();
    assert_eq!(creator.mode_count, None);
    assert_eq!(creator.effective_mode_bounds(), Some((1, 1)));

    let [token] = projected.derivatives.as_slice() else {
        panic!("expected the one authored modal derivative");
    };
    assert_eq!(
        DerivativeAbilityKind::modal_sacrifice_mana_address(creator, &token.id),
        Some((2, 0)),
    );
    let [proof] = projected.metadata.derivative_abilities.as_slice() else {
        panic!("the exact modal derivative must receive its source proof");
    };
    assert_eq!(proof.line, 5);
    assert_eq!(proof.parent, creator.id);
    assert_eq!(proof.token, token.id);
    assert_eq!(proof.child, DerivativeAbilityKind::SacrificeMana);
    build_card_slots_for_projection(card, &projected.row.findings, &projected.metadata, 6)
        .unwrap();

    // A shifted span cannot borrow the successfully lowered token as proof.
    let mut altered = input.clone();
    altered.program.abilities.iter_mut().find(|ability| ability.key == proof.key)
        .unwrap().provenance["source_span"]["start"] = serde_json::json!(138);
    let original_lowering = lower_card_record(&input.record, &input.program, 6);
    assert!(derivative_ability_sources(&altered, &original_lowering, 6).is_empty());

    let mut config = sample_config();
    config.provenance.capability_registry_fingerprint =
        projected.metadata.capability_registry_fingerprint.clone();
    let (bytes, receipt) = emit_verified_pack(vec![projected.clone()], &config).unwrap();
    assert_eq!((receipt.cards_included, receipt.tokens_included), (1, 1));
    let catalog = Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap();
    let [child] = catalog.token(&token.id).unwrap().abilities.as_slice() else {
        panic!("the emitted token must keep its lone mana activation");
    };
    assert!(matches!(&child.kind, AbilityKind::Activated { activation }
        if activation.cost.sacrifice_source && !activation.cost.tap_source
            && activation.result == ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1]))));

    let mut missing_proof = projected.metadata.clone();
    missing_proof.derivative_abilities.clear();
    assert!(build_card_slots_for_projection(card, &projected.row.findings, &missing_proof, 6)
        .is_err());
}

#[test]
fn temporary_bounce_receipt_requires_printed_child_and_exact_tap_cost() {
    use np_lowering::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    let oracle_id = "00000000-0000-0000-0000-000000000001";
    let hash_64 = |ch: char| std::iter::repeat_n(ch, 64).collect::<String>();
    let base_record = |name: &str, type_line: &str, mana_cost: Option<&str>| CardRecord {
        oracle_id: oracle_id.to_string(),
        name: name.to_string(),
        layout: "normal".to_string(),
        type_line: type_line.to_string(),
        mana_cost: mana_cost.map(str::to_string),
        colors: vec![],
        color_identity: vec![],
        keywords: vec![],
        power: None,
        toughness: None,
        loyalty: None,
        defense: None,
        commander_legal: true,
        faces: vec![],
        oracle_text: String::new(),
        ..CardRecord::default()
    };
    let base_program = || CardProgram {
        oracle_id: oracle_id.to_string(),
        compiler_version: "oracle-ir-v2".to_string(),
        trust_level: "trusted".to_string(),
        requires_arbiter: false,
        abilities: vec![],
        residuals: vec![],
        faces: vec![FaceIR {
            face_id: "front".to_string(),
            name: "Test".to_string(),
            type_line: "Artifact".to_string(),
            ..FaceIR::default()
        }],
        oracle_source_hash: hash_64('a'),
        rulings_source_hash: hash_64('b'),
        fingerprint: hash_64('c'),
    };

    let mut record = base_record("Temporary Bounce Fixture", "Instant", Some("{U}"));
    let effect = "Return target nonland permanent to its owner's hand.";
    record.oracle_text = format!("Until end of turn, target creature gains \"{{T}}: {effect}\"");
    let mut program = base_program();
    program.faces[0].oracle_text = record.oracle_text.clone();
    program.faces[0].type_line = record.type_line.clone();
    program.faces[0].mana_cost = record.mana_cost.clone();
    let local = "ability:granted:front:n1";
    let key = format!("{}:{local}", record.oracle_id);
    let caps = ["permanent.return.owner_hand", "target.permanent.characteristic_predicate",
        "target.revalidate_resolution"];
    program.abilities = vec![
        AbilityIR {
            key: key.clone(), ability_id: local.into(), face_id: Some("front".into()),
            event: "activate".into(), active_zone: "battlefield".into(),
            trust_level: "trusted".into(), coverage: vec!["granted_activated_ability".into()],
            provenance: json!({"granted_only":true,"source_span":{"line":1}}),
            target_schema: Some(json!({"categories":["permanent"],"count":1,
                "types_none":["land"],"zones":["battlefield"]})),
            cost_schema: Some(json!({"mana":{"GENERIC":0,"W":0,"U":0,"B":0,"R":0,"G":0,"C":0},
                "tap_source":true,"sacrifice_source":false,"text":"{T}"})),
            capability_dependencies: caps.into_iter().map(str::to_owned).collect(),
            effects: vec![json!({"op":"bounce","card":"$target.0"})],
            ..AbilityIR::default()
        },
        AbilityIR {
            key: format!("{}:spell:front", record.oracle_id), ability_id: "spell:front".into(),
            face_id: Some("front".into()), event: "resolve".into(), active_zone: "stack".into(),
            trust_level: "trusted".into(), destination: Some("graveyard".into()),
            provenance: json!({"source_span":{"line":1}}),
            target_schema: Some(json!({"categories":["permanent"],"count":1,
                "types_any":["creature"],"zones":["battlefield"]})),
            capability_dependencies: std::iter::once("continuous.ability.temporary_quoted_grant")
                .chain(caps).map(str::to_owned).collect(),
            effects: vec![json!({
                "op":"apply_source_characteristics_until_end_of_turn","schema_version":7,
                "card":"$target.0","exclude_source":false,"keywords":[],"printed_only":false,
                "ability_fragments":[{"kind":"granted_activated","value":{
                    "ability_id":local,"semantic_key":key,"schema_version":1,"cost_text":"{T}",
                    "effect_text":effect,"mana":{},"fixed_mana_outputs":[],"mana_ability":false,
                    "sorcery_speed":false,"tap_source":true
                }}],
            })],
            ..AbilityIR::default()
        },
    ];
    let projection = lower_card_record(&record, &program, 6);
    assert_eq!(projection.status, CardStatus::Lowered, "{:?}", projection.card_issue);
    let card = projection.card.unwrap();
    let verify = |rows: &[AbilityFinding]| build_card_slots_for_projection(
        &card, rows, &sample_metadata(), 6,
    );
    let mut findings = projection.findings;
    assert!(verify(&findings).is_ok());
    findings.retain(|finding| finding.key != key);
    assert!(verify(&findings).is_err());

    program.abilities[0].cost_schema.as_mut().unwrap()["tap_source"] = json!(false);
    assert_eq!(lower_card_record(&record, &program, 6).status, CardStatus::BlockedNative);
}

#[test]
#[ignore = "temporary_mana::tests::temporary_land_mana_cases was moved out of np-lowering"]
fn temporary_land_mana_receipt_binds_the_pinned_spell_and_child() {
    let _ = (lower_card_record, build_card_slots_for_projection, sample_metadata);
}
