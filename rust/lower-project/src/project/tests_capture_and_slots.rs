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




#[test]
fn captured_fixed_kicker_land_spell_issues_both_cast_results() {
    let raw = include_str!("kicked_self_cast_land_search.json");
    let (input, metadata) = decode_capture_value_with_metadata(
        serde_json::from_str(raw).unwrap(),
        std::path::Path::new("kicked_self_cast_land_search.json"), 1,
    ).unwrap();
    let options = ProjectionOptions {
        schema_version: 6, profile: CapabilityProfile::CommanderReview, threads: 1,
    };
    let projected = project_one_full(&input, metadata, &options);
    assert_eq!(projected.row.status, CardStatus::Lowered,
        "{:?} {:?}", projected.row.card_issue, projected.row.strict_issues);
    let card = projected.card.as_ref().unwrap();
    assert!(card.abilities.iter().any(|ability| matches!(ability.kind,
        AbilityKind::Triggered { event: artifacts::TriggerEvent::SelfSpellCast })
        && matches!(ability.instructions.as_slice(), [Operation::Library { .. }])));
    assert!(card.abilities.iter().any(|ability| matches!(ability.kind,
        AbilityKind::Triggered { event: artifacts::TriggerEvent::SelfKickedSpellCast })
        && ability.instructions == [Operation::Exile { target: 0 }]));
    let (bytes, _) = emit_verified_pack(vec![projected], &sample_config()).unwrap();
    Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap();

    let mut changed = input;
    let cast = changed.program.abilities.iter_mut().find(|ability| {
        np_lowering::lowering::triggers::self_kicked_cast_land_exile(ability)
    }).unwrap();
    cast.target_schema.as_mut().unwrap()["types_any"] = json!(["creature"]);
    assert!(lower_card_record(&changed.record, &changed.program, 6).card.is_none());
}

#[test]
fn captured_bargain_prices_issue_only_when_the_declaration_and_reduction_agree() {
    let options = ProjectionOptions {
        schema_version: 6, profile: CapabilityProfile::CommanderReview, threads: 1,
    };
    let captures = include_str!("bargain_price_cases.jsonl");
    let mut entries = Vec::new();
    for (index, line) in captures.lines().enumerate() {
        let (input, metadata) = decode_capture_value_with_metadata(
            serde_json::from_str(line).unwrap(),
            std::path::Path::new("bargain_price_cases.jsonl"), index + 1,
        ).unwrap();
        let entry = project_one_full(&input, metadata, &options);
        assert_eq!(entry.row.status, CardStatus::Lowered,
            "{}: {:?} {:?}", entry.row.name, entry.row.card_issue, entry.row.strict_issues);
        let mut forged = input.clone();
        let reduction = forged.program.abilities.iter_mut().find(|ability|
            ability.template_id() == Some("linked-declared-cost-generic-reduction-v1")).unwrap();
        reduction.handlers[0]["reduction"]["condition"]["instance_id"] = json!("front:bargain:2");
        assert!(lower_card_record(&forged.record, &forged.program, 6).card.is_none());
        entries.push(entry);
    }
    assert_eq!(entries.len(), 3);
    let (bytes, _) = emit_verified_pack(entries, &sample_config()).unwrap();
    Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap();
}

#[test]
fn captured_cast_results_issue_with_exact_operand_and_reject_mutations() {
    let options = ProjectionOptions { schema_version: 6, profile: CapabilityProfile::CommanderReview, threads: 1 };
    let captures = include_str!("committed_cast_result_cases.jsonl");
    let mut entries = Vec::new();
    for (index, line) in captures.lines().enumerate() {
        let (mut input, metadata) = decode_capture_value_with_metadata(
            serde_json::from_str(line).unwrap(),
            std::path::Path::new("committed_cast_result_cases.jsonl"), index + 1,
        ).unwrap();
        let proof = project_one_full(&input, metadata, &options);
        assert_eq!(proof.row.status, CardStatus::Lowered,
            "{}: {:?} {:?}", proof.row.name, proof.row.card_issue, proof.row.strict_issues);
        entries.push(proof);
        let ability = &mut input.program.abilities[0];
        let effect = &mut ability.effects[0];
        match effect["op"].as_str().unwrap() {
            "apply_if_public_condition" => effect["named_cast_win"]["name"] = json!("Unrelated name"),
            "p2_b5_58_sahagin_trigger" => effect["player"] = json!("$opponent"),
            "p2_b6_38_tiller_of_flesh" => effect["amount"] = json!(3),
            _ => unreachable!(),
        }
        assert!(lower_card_record(&input.record, &input.program, 6).card.is_none());
    }
    assert_eq!(entries.len(), 3);
    let (bytes, _) = emit_verified_pack(entries, &sample_config()).unwrap();
    Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap();
}

#[test]
fn captured_convoke_grants_preserve_the_exact_printed_face_and_origin() {
    let options = ProjectionOptions { schema_version: 6, profile: CapabilityProfile::CommanderReview, threads: 1 };
    let captures = include_str!("static_colored_convoke.jsonl");
    let mut entries = Vec::new();
    for (index, line) in captures.lines().enumerate() {
        let (input, metadata) = decode_capture_value_with_metadata(
            serde_json::from_str(line).unwrap(),
            std::path::Path::new("static_colored_convoke.jsonl"), index + 1,
        ).unwrap();
        let entry = project_one_full(&input, metadata, &options);
        assert_eq!(entry.row.status, CardStatus::Lowered, "{}: {:?} {:?}",
            entry.row.name, entry.row.card_issue, entry.row.strict_issues);
        entries.push(entry);
        let mut mutated = input;
        let grant = mutated.program.abilities.iter_mut()
            .find(|ability| ability.event == "cast.payment.grant").unwrap();
        grant.handlers[0]["grant"]["predicate"]["types_all"] = json!(["land"]);
        assert!(lower_card_record(&mutated.record, &mutated.program, 6).card.is_none());
    }
    assert_eq!(entries.len(), 3);
    let (bytes, _) = emit_verified_pack(entries, &sample_config()).unwrap();
    Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap();
}

#[test]
fn captured_protection_animation_issues_with_all_characteristics() {
    let raw = include_str!("persistent_source_protection.json");
    let (input, metadata) = decode_capture_value_with_metadata(
        serde_json::from_str(raw).unwrap(),
        std::path::Path::new("persistent_source_protection.json"), 1,
    ).unwrap();
    let options = ProjectionOptions { schema_version: 6, profile: CapabilityProfile::CommanderReview, threads: 1 };
    let entry = project_one_full(&input, metadata, &options);
    assert_eq!(entry.row.status, CardStatus::Lowered, "{:?} {:?}", entry.row.card_issue, entry.row.strict_issues);
    let card = entry.card.as_ref().unwrap();
    assert!(card.abilities.iter().any(|ability| matches!(ability.instructions.as_slice(),
        [Operation::ModifySourceCharacteristics { persistent: true, protection_color: Some(ManaColor::Red), .. }])));
    let (bytes, _) = emit_verified_pack(vec![entry], &sample_config()).unwrap();
    Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap();

    let mut mutated = input;
    mutated.program.abilities[0].effects[0]["characteristics"]["protection_color"] = json!("C");
    assert!(lower_card_record(&mutated.record, &mutated.program, 6).card.is_none());
}

#[test]
fn captured_grant_repairs_issue_complete_packs_and_reject_changed_authority() {
    let options = ProjectionOptions {
        schema_version: 6, profile: CapabilityProfile::CommanderReview, threads: 1,
    };
    let cases = include_str!("verified_grants_cast_results.jsonl");
    let mut entries = Vec::new();
    for (index, line) in cases.lines().enumerate() {
        let (input, metadata) = decode_capture_value_with_metadata(
            serde_json::from_str(line).unwrap(),
            std::path::Path::new("verified_grants_cast_results.jsonl"), index + 1,
        ).unwrap();
        let projected = project_one_full(&input, metadata, &options);
        assert_eq!(projected.row.status, CardStatus::Lowered,
            "{}: {:?} {:?}", projected.row.name, projected.row.card_issue, projected.row.strict_issues);
        let card_name = projected.row.name.clone();
        let (bytes, _) = emit_verified_pack(vec![projected.clone()], &sample_config())
            .unwrap_or_else(|error| panic!("{card_name}: {error}"));
        Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap();
        entries.push(projected);

        let mut wrong = input;
        let parser = &mut wrong.program.abilities;
        let template = match index {
            0 => "fixed-typed-effect-public-attack-trigger-v1",
            2 => "fixed-typed-effect-source-attacks-trigger-v1",
            3 => "fixed-typed-effect-direct-player-attack-v1",
            4 => "p2-b6-38-tiller-of-flesh-v1",
            5 => "attacking-creature-count-bushido-v1",
            6 => "fixed-public-cast-lifecycle-v1",
            _ => "",
        };
        let source = if index == 1 {
            parser.iter_mut().find(|ability| ability.has_capability("library.discover.controller"))
        } else {
            parser.iter_mut().find(|ability| ability.template_id() == Some(template))
        }.unwrap();
        match index {
            0 => source.event_condition.as_mut().unwrap()["value"] = json!("$source.ref"),
            1 => source.effects[0]["effects"][0]["amount"]["characteristic"] = json!("power"),
            2 => source.event_condition.as_mut().unwrap()["value"] = json!("$context.defender"),
            3 => source.effects[0]["set"]["query"]["subtypes_any"] = json!(["forest"]),
            4 => source.effects[0]["amount"] = json!(3),
            5 => source.handlers[0]["fragment"]["value"]["amount"] = json!(2),
            6 => source.handlers[0]["lifecycle"]["mana_cost"] = json!({"GENERIC":1}),
            _ => unreachable!(),
        }
        assert!(lower_card_record(&wrong.record, &wrong.program, 6).card.is_none(),
            "{card_name} authorized a changed operand");
    }
    assert_eq!(entries.len(), 7);
    let (bytes, _) = emit_verified_pack(entries, &sample_config()).unwrap();
    Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap();
}




#[test]
fn captured_self_entry_role_and_optional_spell_prove_derivative_slots() {
    use np_card_program::artifacts::projection::DerivativeAbilityKind;

    const COURTIER: &str = r#"{"record":{"color_identity":["W"],"colors":["W"],"defense":null,"faces":[],"keywords":["Lifelink","Role token"],"layout":"normal","loyalty":null,"mana_cost":"{2}{W}","mana_value":3.0,"power":"3","produced_mana":[],"toughness":"3","type_line":"Creature — Human Noble","oracle_id":"17916cf9-1e6c-41bd-96ce-2b050d828838","name":"Cursed Courtier","oracle_text":"Lifelink\nWhen this creature enters, create a Cursed Role token attached to it. (Enchanted creature is 1/1.)","commander_legal":true},"program":{"oracle_id":"17916cf9-1e6c-41bd-96ce-2b050d828838","compiler_version":"oracle-ir-v1301","faces":[{"face_id":"front","name":"Cursed Courtier","oracle_text_hash":"46e5308c53f8b700ab2883cbfa38f1c4b0598d8884a808113dd413a4b295e0c3","type_line":"Creature — Human Noble"}],"residuals":[],"oracle_source_hash":"46e5308c53f8b700ab2883cbfa38f1c4b0598d8884a808113dd413a4b295e0c3","rulings_source_hash":"75dc8c7592da33a4039606c4bade73e9fbeff8824d9069c066fe6f27cca9155e","fingerprint":"6dcc170657ec0e55e2935c04a1e96495697f772e50fc8f1d15e619e2b2fe063e","trust_level":"trusted","abilities":[{"key":"17916cf9-1e6c-41bd-96ce-2b050d828838:static:front:n1","ability_id":"static:front:n1","face_id":"front","event":"continuous","active_zone":"battlefield","trust_level":"trusted","coverage":["generated_oracle_ir","activated_ability","lifelink"],"provenance":{"face_id":"front","source_span":{"end":8,"line":1,"start":0},"template_id":"printed-keyword-list-v1"},"capability_dependencies":["damage.result.lifelink"]},{"key":"17916cf9-1e6c-41bd-96ce-2b050d828838:static:front:n2:role:1","ability_id":"static:front:n2:role:1","face_id":"front","event":"characteristics.evaluate","active_zone":"battlefield","trust_level":"trusted","coverage":["generated_oracle_ir","runtime_static_handler"],"provenance":{"face_id":"front","granted_only":true,"source_span":{"end":107,"line":2,"start":9},"template_id":"continuous-attached-fixed-characteristics-v1"},"capability_dependencies":["continuous.attached.fixed_characteristics"],"handlers":[{"condition":{"relation":"source_attached_object","types_all":["creature"]},"event":"characteristics.evaluate","handler_id":"continuous.attached.fixed-characteristics.v1","modifier":{"add_abilities":[],"add_ability_fragments":[],"add_rules_text":[],"base_power":1,"base_toughness":1,"color_operations":[],"power":0,"quantity":null,"quantity_power":0,"quantity_toughness":0,"remove_abilities":[],"remove_all_abilities":false,"toughness":0,"type_operations":[]},"schema_version":1}]},{"key":"17916cf9-1e6c-41bd-96ce-2b050d828838:trigger:front:n2","ability_id":"trigger:front:n2","face_id":"front","event":"permanent.enter.self","active_zone":"battlefield","trust_level":"trusted","coverage":["generated_oracle_ir","triggered_ability","current_ability_fragment_required","cr-603-handling-triggered-abilities","trigger-event-normalized-zone-change","predefined-role-token","cr-111-tokens"],"provenance":{"face_id":"front","source_span":{"end":107,"line":2,"start":9},"template_id":"create-predefined-role-v1"},"capability_dependencies":["attachment.aura.simple_object","continuous.attached.fixed_characteristics","state_based.role_attachment.uniqueness","token.creation.fixed_definition","token.creation.predefined_role","trigger.event.normalized_zone_change","trigger.placement.apnap"],"effects":[{"aura_target_ref":"$source.zone_object","characteristics":{"ability_fragments":[{"kind":"enchant","value":{"controller_relation":"any","object_kind":"creature","schema_version":1}},{"kind":"static_component","value":{"schema_version":1,"semantic_key":"17916cf9-1e6c-41bd-96ce-2b050d828838:static:front:n2:role:1"}}],"colors":[],"type_line":"Token Enchantment — Aura Role"},"controller":"$controller","name":"Cursed","op":"create_role_token","quantity":1}]}]}}"#;
    const MARK: &str = r#"{"record":{"color_identity":["R"],"colors":["R"],"defense":null,"faces":[],"keywords":["Role token"],"layout":"normal","loyalty":null,"mana_cost":"{1}{R}","mana_value":2.0,"power":null,"produced_mana":[],"toughness":null,"type_line":"Sorcery","oracle_id":"00807825-88e5-4b88-8527-a49f553a91be","name":"Witch's Mark","oracle_text":"You may discard a card. If you do, draw two cards.\nCreate a Wicked Role token attached to up to one target creature you control. (If you control another Role on it, put that one into the graveyard. Enchanted creature gets +1/+1. When this token is put into a graveyard, each opponent loses 1 life.)","commander_legal":true},"program":{"oracle_id":"00807825-88e5-4b88-8527-a49f553a91be","compiler_version":"oracle-ir-v1301","faces":[{"face_id":"front","name":"Witch's Mark","oracle_text_hash":"a9216571cfc9f7b5e3f3c4e5a53b0f5368ce3fb9a7961ae5a00abf082f61bcbe","type_line":"Sorcery"}],"residuals":[],"oracle_source_hash":"a9216571cfc9f7b5e3f3c4e5a53b0f5368ce3fb9a7961ae5a00abf082f61bcbe","rulings_source_hash":"5b4cca15d9ac570246d1891d23057a3b8febb302709139104fe5df4ea71eea56","fingerprint":"05e7078fe9a3deaa2ab07274188a2817efd9ee53114ca388fb126ffe5f04e4e8","trust_level":"trusted","abilities":[{"key":"00807825-88e5-4b88-8527-a49f553a91be:spell:front","ability_id":"spell:front","face_id":"front","event":"resolve","active_zone":"stack","trust_level":"trusted","coverage":["generated_oracle_ir","spell_resolution","fixed-optional-mana-payment","cr-121-drawing-a-card","predefined-role-token","cr-111-tokens","cr-115-targets"],"provenance":{"face_id":"front","source_span":{"end":298,"line":1,"start":0},"template_id":"composed-spell-effect-sequence-v1"},"capability_dependencies":["choice.affected_player.fixed_discard","effect.choice.optional_fixed_mana_payment","zone.change.destination_replacement","zone.draw.library_to_hand","attachment.aura.simple_object","continuous.attached.fixed_characteristics","life.change.effect","state_based.role_attachment.uniqueness","target.revalidate_resolution","token.creation.fixed_definition","token.creation.predefined_role","trigger.effect.fixed_event","trigger.event.normalized_zone_change","trigger.placement.apnap"],"effects":[{"effects":[{"count":2,"op":"draw","player":"$controller","private":true}],"op":"offer_optional_mana_payment","payment":{"amount":1,"kind":"discard","predicate":{"colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,"excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":true,"owner":"$controller","subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,"types_all":[],"types_any":[],"zones":["hand"]},"requirements":null,"schema_version":2},"player":"$controller","schema_version":2},{"aura_target_ref":"$target.0","characteristics":{"ability_fragments":[{"kind":"enchant","value":{"controller_relation":"any","object_kind":"creature","schema_version":1}},{"kind":"static_component","value":{"schema_version":1,"semantic_key":"00807825-88e5-4b88-8527-a49f553a91be:static:front:n2:role:1"}},{"kind":"granted_triggered","value":{"ability_id":"trigger:front:n2:granted:token:2","event":"permanent.graveyard.self","label":"When this enchantment is put into a graveyard from the battlefield, each opponent loses 1 life.","schema_version":1,"semantic_key":"00807825-88e5-4b88-8527-a49f553a91be:trigger:front:n2:granted:token:2"}}],"colors":[],"type_line":"Token Enchantment — Aura Role"},"controller":"$controller","name":"Wicked","op":"create_role_token","quantity":1}],"target_schema":{"categories":["permanent"],"controller_relation":"you","max":1,"min":0,"types_any":["creature"],"zones":["battlefield"]},"destination":"graveyard"},{"key":"00807825-88e5-4b88-8527-a49f553a91be:static:front:n2:role:1","ability_id":"static:front:n2:role:1","face_id":"front","event":"characteristics.evaluate","active_zone":"battlefield","trust_level":"trusted","coverage":["generated_oracle_ir","runtime_static_handler"],"provenance":{"face_id":"front","granted_only":true,"source_span":{"end":298,"line":2,"start":51},"template_id":"continuous-attached-fixed-characteristics-v1"},"capability_dependencies":["continuous.attached.fixed_characteristics"],"handlers":[{"condition":{"relation":"source_attached_object","types_all":["creature"]},"event":"characteristics.evaluate","handler_id":"continuous.attached.fixed-characteristics.v1","modifier":{"add_abilities":[],"add_ability_fragments":[],"add_rules_text":[],"base_power":null,"base_toughness":null,"color_operations":[],"power":1,"quantity":null,"quantity_power":0,"quantity_toughness":0,"remove_abilities":[],"remove_all_abilities":false,"toughness":1,"type_operations":[]},"schema_version":1}]},{"key":"00807825-88e5-4b88-8527-a49f553a91be:trigger:front:n2:granted:token:2","ability_id":"trigger:front:n2:granted:token:2","face_id":"front","event":"permanent.graveyard.self","active_zone":"battlefield","trust_level":"trusted","coverage":["generated_oracle_ir","granted_triggered_ability","cr-603-handling-triggered-abilities","fixed-typed-event-effect-trigger","trigger-event-normalized-zone-change","cr-119-life","cr-101-the-magic-golden-rules"],"provenance":{"face_id":"front","granted_only":true,"source_span":{"end":298,"line":2,"start":51},"template_id":"fixed-typed-effect-source-graveyard-trigger-v1"},"capability_dependencies":["life.change.effect","trigger.effect.fixed_event","trigger.event.normalized_zone_change","trigger.placement.apnap"],"effects":[{"amount":1,"op":"lose_life_each_opponent"}]}]}}"#;
    for (fixture, root, children) in [(COURTIER, 0, 1), (MARK, 1, 2)] {
        let input: ProjectionInput = serde_json::from_str(fixture).unwrap();
        let projected = np_lowering::lowering::lower_card_record(&input.record, &input.program, 6);
        let card = projected.card.as_ref().unwrap_or_else(|| panic!("{:?}", projected.card_issue));
        let [token] = projected.derivatives.as_slice() else { panic!("expected exactly one Role"); };
        let creator = card.abilities.iter().find(|ability| ability.id == token.parent_ability).unwrap();
        assert_eq!(DerivativeAbilityKind::role_creator_address(creator, &token.id), Some((None, root)));
        let context = np_lowering::lowering::context::LoweringContext::new(&input.record, &input.program, 6);
        let proofs = role_derivative_sources(&input, card, &context, token).unwrap();
        assert_eq!(proofs.len(), children);
        assert!(proofs.iter().all(|proof| proof.line == 2 && proof.parent == creator.id));
        assert!(matches!(&creator.instructions[root],
            Operation::CreateRoleOnSource { .. } if root == 0) || matches!(&creator.instructions[root],
            Operation::CreateAttachedRoleToken { target: 0, .. } if root == 1));

        if root == 1 {
            let mut wrong_destination = input.clone();
            let authored = wrong_destination.program.abilities.iter_mut()
                .find(|ability| ability.key == token.parent_ability).unwrap();
            assert_eq!(authored.destination.as_deref(), Some("graveyard"));
            authored.destination = Some("exile".into());
            assert!(!np_lowering::lowering::tokens::roles::has_optional_wicked_role(authored));
            assert!(np_lowering::lowering::lower_card_record(
                &wrong_destination.record, &wrong_destination.program, 6,
            ).card.is_none());
        }

        let mut wrong = input.clone();
        let creator = wrong.program.abilities.iter_mut().find(|ability| ability.key == token.parent_ability).unwrap();
        if root == 0 {
            creator.effects[0]["aura_target_ref"] = json!("$event.entry_object");
        } else {
            creator.effects[0]["effects"][0]["count"] = json!(3);
        }
        assert!(np_lowering::lowering::lower_card_record(&wrong.record, &wrong.program, 6).card.is_none());
    }
}

#[test]
fn captured_static_source_cases_issue_verified_receipts_and_reject_changed_bindings() {
    use artifacts::quantity::{OpponentCharacteristicMetric, QueryDomain};
    use artifacts::{CounterKind, EntryRule};

    let options = ProjectionOptions {
        schema_version: 6, profile: CapabilityProfile::CommanderReview, threads: 1,
    };
    let captures = include_str!("static_source_cases.jsonl");
    let mut entries = Vec::new();
    for (index, line) in captures.lines().enumerate() {
        let (input, metadata) = decode_capture_value_with_metadata(
            serde_json::from_str(line).unwrap(),
            std::path::Path::new("static_source_cases.jsonl"), index + 1,
        ).unwrap();
        let entry = project_one_full(&input, metadata, &options);
        assert_eq!(entry.row.status, CardStatus::Lowered,
            "{}: {:?} {:?}", entry.row.name, entry.row.card_issue, entry.row.strict_issues);
        let card = entry.card.as_ref().unwrap();
        let issue = |card: &CardDefinition, rows: &[AbilityFinding]| {
            build_card_slots_for_projection(card, rows, &entry.metadata, 6)
        };
        let rows = &entry.row.findings;
        assert!(issue(card, rows).is_ok(), "{}", card.name);

        let mut wrong = card.clone();
        let mut forged = rows.clone();
        let row = match index {
            0 => {
                let trigger = wrong.abilities.iter_mut().find(|ability|
                    matches!(ability.instructions.as_slice(), [Operation::CreatePromisedToken { .. }])).unwrap();
                trigger.instructions.clear();
                forged.iter_mut().find(|row| row.template_id.as_deref() == Some("gift-permanent-etb-conditional-v1"))
            }
            1 => {
                wrong.abilities.iter_mut().find_map(|ability| ability.costs.as_mut())
                    .unwrap().conspire[0].instance_id = "front:conspire:line:3".into();
                forged.iter_mut().find(|row| row.native_kind.as_deref() == Some("conspire_cost"))
            }
            2 => {
                let ability = wrong.abilities.iter_mut().find(|ability|
                    matches!(ability.kind, AbilityKind::Entry { rule: EntryRule::ChooseColor })).unwrap();
                ability.kind = AbilityKind::Entry { rule: EntryRule::Tapped };
                forged.iter_mut().find(|row| row.template_id.as_deref() == Some("continuous-opponent-chosen-color-definition-v1"))
            }
            4 => {
                let ability = wrong.abilities.iter_mut().find(|ability| matches!(ability.kind,
                    AbilityKind::Entry { rule: EntryRule::Counters { counter: CounterKind::Time, .. } })).unwrap();
                ability.kind = AbilityKind::Entry { rule: EntryRule::Counters { counter: CounterKind::Time, amount: 2 } };
                forged.iter_mut().find(|row| row.template_id.as_deref() == Some("fixed-self-tapped-counter-entry-v2"))
            }
            3 => {
                let ability = wrong.abilities.iter_mut().find(|ability|
                    matches!(ability.kind, AbilityKind::StatDefinition { .. })).unwrap();
                let AbilityKind::StatDefinition { definition } = &mut ability.kind else { unreachable!() };
                definition.quantity.domain = QueryDomain::OpponentCharacteristicValue(OpponentCharacteristicMetric::LargestHand);
                forged.iter_mut().find(|row| row.template_id.as_deref() == Some("continuous-query-life-power-toughness-definition-v1"))
            }
            5 => {
                wrong.secondary_face.as_mut().unwrap().abilities.iter_mut().find(|ability|
                    matches!(ability.kind, AbilityKind::Spell)).unwrap().targets.clear();
                forged.iter_mut().find(|row| row.handler_ids == ["ability.static.enchant.v1"])
            }
            _ => unreachable!(),
        }.unwrap();
        row.line = row.line.map(|line| line + 20);
        assert!(issue(&wrong, rows).is_err(), "altered native authority: {}", card.name);
        assert!(issue(card, &forged).is_err(), "altered source authority: {}", card.name);
        entries.push(entry);
    }
    assert_eq!(entries.len(), 6);
    let (bytes, _) = emit_verified_pack(entries, &sample_config()).unwrap();
    Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap();
}

#[test]
fn station_projection_binds_checked_keyword_to_its_exact_symbol() {
    let mut input = ProjectionInput { record: CardRecord::default(), program: CardProgram::default() };
    input.record.oracle_text = "Station (Tap another creature.)
4+ | Other creatures have vigilance.
8+ | Flying, lifelink".into();
    let lines = printed_station_keyword_lines(&input, 6);
    assert_eq!(lines, BTreeMap::from([(3, (8, BTreeSet::from([Keyword::Flying, Keyword::Lifelink])))]));
    assert!(printed_station_keyword_lines(&input, 5).is_empty());
    input.record.oracle_text = "Station (Tap another creature.)
8+ | Flying, flying
0+ | Lifelink".into();
    assert!(printed_station_keyword_lines(&input, 6).is_empty());
}

#[test]
fn static_composition_requires_the_checked_template_handlers_and_capabilities() {
    let mut finding = sample_finding(
        "a:static:front:n1", "front", Some(1), Some("entry"), vec![],
    );
    finding.ability_id = "static:front:n1".into();
    finding.active_zone = "all".into();
    finding.event = "zone.change".into();
    finding.template_id = Some("read-ahead-saga-entry-choice-v1".into());
    finding.handler_ids = vec!["replacement.entry.read-ahead.v1".into()];
    finding.capabilities = vec!["counter.producer.saga_lore".into(),
        "state_based.saga_final_chapter".into()];
    assert_eq!(checked_static_composition(&finding), Some(projection::StaticComposition::ReadAheadLore));
    let mut wrong_kind = finding.clone();
    wrong_kind.native_kind = Some("continuous".into());
    assert_eq!(checked_static_composition(&wrong_kind), None);
    let mut wrong_handler = finding.clone();
    wrong_handler.handler_ids.push("replacement.entry.read-ahead.v1".into());
    assert_eq!(checked_static_composition(&wrong_handler), None);
    finding.capabilities.pop();
    assert_eq!(checked_static_composition(&finding), None);
}



#[test]
fn selected_copy_batch_cards_preserve_their_exact_declarations_in_the_verified_pack() {
    use np_card_program::artifacts::instruction::TokenCopyBatchSubjects;
    use np_lowering::lowering::input::{AbilityIR, CardProgram, CardRecord, FaceIR};
    use serde_json::json;

    let id = "42000000-0000-0000-0000-000000000026";
    for (subjects, kind, version, price, x_units, schema, extra_caps) in [
        (TokenCopyBatchSubjects::BoundedOpposingTemporaryCopies, "bounded_opposing_copies", 9,
            "{3}{R}", 0, json!({"categories":["permanent"],"controller_relation":"opponent",
                "types_any":["creature"],"up_to":2,"zones":["battlefield"]}),
            &["activation.tap_untap_cost.haste","combat.attack.haste",
                "continuous.resolution.fixed_keyword_zone_object","trigger.delayed.fixed_object_action",
                "zone.move.fixed_public_set"][..]),
        (TokenCopyBatchSubjects::AnnouncedPermanentMulticopies, "announced_permanent_multicopies", 8,
            "{X}{X}{X}{G}{U}", 3, json!({"categories":["permanent"],"zones":["battlefield"],
                "count_parameter":{"parameter":"x","schema_version":1,"selection":"exact"}}),
            &["target.cardinality.mana_announced_x","token.creation.announced_permanent_multicopy"][..]),
    ] {
        let record = CardRecord {
            oracle_id:id.into(), name:"Copy batch fixture".into(), layout:"normal".into(),
            colors: if x_units == 0 { vec!["R".into()] } else { vec!["G".into(), "U".into()] },
            color_identity: if x_units == 0 { vec!["R".into()] } else { vec!["G".into(), "U".into()] },
            type_line:"Sorcery".into(), mana_cost:Some(price.into()), commander_legal:true,
            ..Default::default()
        };
        let spell = AbilityIR {
            key:format!("{id}:spell:front"), ability_id:"spell:front".into(),
            face_id:Some("front".into()), event:"resolve".into(), active_zone:"stack".into(),
            destination:Some("graveyard".into()), trust_level:"trusted".into(),
            coverage:vec!["generated_oracle_ir".into(),"spell_resolution".into()],
            capability_dependencies:["target.revalidate_resolution",
                "token.creation.current_battlefield_copy_batch","token.creation.fixed_copy"]
                .into_iter().chain(extra_caps.iter().copied()).map(str::to_owned).collect(),
            effects:vec![json!({"op":"create_token_batch","controller":"$controller",
                "copy_batch":{"kind":kind,"schema_version":version}})],
            target_schema:Some(schema.clone()), provenance:json!({"source_span":{"line":1}}),
            ..Default::default()
        };
        let mut program = CardProgram {
            oracle_id:id.into(), trust_level:"trusted".into(),
            faces:vec![FaceIR {
                face_id:"front".into(), name:record.name.clone(), type_line:record.type_line.clone(),
                mana_cost:record.mana_cost.clone(), ..Default::default()
            }],
            oracle_source_hash:HEX64_B.into(), rulings_source_hash:HEX64_C.into(),
            fingerprint:HEX64_A.into(), abilities:vec![spell], ..Default::default()
        };
        let lowered = lower_card_record(&record, &program, 6);
        assert_eq!(lowered.status, CardStatus::Lowered, "{:?}", lowered.card_issue);
        let card = lowered.card.unwrap();
        let spell = card.spell_ability().unwrap();
        assert!(spell.targets.is_empty());
        assert_eq!(spell.target_groups, [subjects.announced_group().unwrap()]);
        assert_eq!(spell.costs.as_ref().map_or(0, |cost| cost.x_units), x_units);
        assert_eq!(spell.instructions, [artifacts::Operation::CreateTokenCopyBatch { subjects }]);
        let (bytes, _) = emit_verified_pack(
            vec![make_entry(card, lowered.findings, lowered.derivatives)], &sample_config(),
        ).unwrap();
        Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap();

        program.abilities[0].target_schema.as_mut().unwrap()["controller_relation"] = json!("you");
        assert_eq!(lower_card_record(&record, &program, 6).status, CardStatus::BlockedNative);
        program.abilities[0].target_schema = Some(schema);
        program.abilities[0].capability_dependencies.retain(|cap| cap != "target.revalidate_resolution");
        assert_eq!(lower_card_record(&record, &program, 6).status, CardStatus::BlockedNative);
    }
}




#[test]
fn printed_combat_keyword_binds_kind_source_line_and_digest() {
    use artifacts::{CounterKind, TriggerEvent};
    use np_card_program::event_spec::{AttackSubject, Cardinality, SourceRoster, Subscription, Timing};
    let id = "4a6b254e-76fb-4712-ac34-5e26c311b2e4";
    let key = format!("{id}:static:front:n2");
    let mut finding = sample_finding(&key, "front", Some(2), Some("triggered"), vec![]);
    finding.ability_id = "static:front:n2".into();
    finding.event = "continuous".into();
    finding.template_id = Some("printed-keyword-list-v1".into());
    finding.capabilities = vec!["counter.producer.training".into()];
    finding.handler_ids = vec!["ability.trigger.training.v1".into()];
    finding.qualified_keyword_tags = vec!["training".into()];
    finding.native_ops = vec!["add_source_counters".into()];

    let mut child = sample_implicit_spell(id, "front");
    child.id = format!("{key}:training");
    child.kind = AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
        source: SourceRoster::Battlefield,
        timing: Timing::Attack { subject: AttackSubject::SourceWithStrongerCoAttacker },
        cardinality: Cardinality::EachMember,
        limit: None,
        intervening: None,
    }) };
    child.instructions = vec![Operation::AddSourceCounters {
        kind: CounterKind::PlusOnePlusOne,
        count: 1,
    }];
    let make = |child| sample_card(id, "Printed training", vec![CardType::Creature], false, false, vec![child], vec![]);
    let card = make(child.clone());
    let issue = |card: &CardDefinition, source: &AbilityFinding| {
        build_card_slots_for_projection(card, std::slice::from_ref(source), &sample_metadata(), 6)
    };
    issue(&card, &finding).unwrap();
    let mut wrong = finding.clone();
    wrong.line = Some(3);
    assert!(issue(&card, &wrong).is_err());
    wrong = finding.clone();
    wrong.face_id = Some("back".into());
    assert!(issue(&card, &wrong).is_err());
    wrong = finding.clone();
    wrong.handler_ids = vec!["ability.trigger.dethrone.v1".into()];
    assert!(issue(&card, &wrong).is_err());

    let slot = ProjectionSourceSlot {
        key, face_id: "front".into(), source_line: Some(2),
        representation: ProjectionSlotRepresentation::PrintedCombatTrigger {
            keyword: projection::PrintedCombatKeyword::Training, wire_sha256: HEX64_A.into(),
        },
    };
    assert!(projection::build_card_source_slots(&card, HEX64_B.into(), false, vec![slot], 6).is_err());
    child.kind = AbilityKind::Triggered { event: TriggerEvent::SelfAttacked };
    assert!(issue(&make(child), &finding).is_err());
}

#[test]
fn linked_opponent_static_slot_requires_its_exact_entry_and_axes() {
    use artifacts::{DefinedStat, EffectiveStat, EntryRule};
    use artifacts::quantity::{LinkedOpponentMetric, QueryDomain, QueryQuantity, QueryReduction};
    let id = "4a6b254e-76fb-4712-ac34-5e26c311b2e4";
    let entry_key = format!("{id}:static:front:n1");
    let stat_key = format!("{id}:static:front:n2");
    let mut entry_finding = sample_finding(&entry_key, "front", Some(1), Some("entry"), vec![]);
    entry_finding.ability_id = "static:front:n1".into();
    entry_finding.event = "zone.change".into();
    entry_finding.active_zone = "all".into();
    entry_finding.template_id = Some("linked-entry-opponent-v1".into());
    entry_finding.capabilities = vec!["zone.entry.public_designation".into()];
    entry_finding.handler_ids = vec!["replacement.zone.linked-entry-opponent.v1".into()];
    let mut stat_finding = sample_finding(&stat_key, "front", Some(2), Some("stat_definition"), vec![]);
    stat_finding.ability_id = "static:front:n2".into();
    stat_finding.event = "continuous".into();
    stat_finding.active_zone = "all".into();
    stat_finding.template_id = Some("continuous-linked-opponent-characteristic-definition-v1".into());
    stat_finding.capabilities = vec!["continuous.characteristics.query_power_toughness_definition".into(),
        "zone.entry.public_designation".into()];
    stat_finding.handler_ids = vec!["ability.static.query-power-toughness-definition.v1".into()];

    let mut entry = sample_implicit_spell(id, "front");
    entry.id = entry_key;
    entry.kind = AbilityKind::Entry { rule: EntryRule::ChooseOpponent {
        changes_entry_controller: false, counter_per_controlled_creature: None,
    } };
    let axis = |suffix, characteristic| {
        let mut child = sample_implicit_spell(id, "front");
        child.id = format!("{stat_key}:{suffix}");
        child.kind = AbilityKind::StatDefinition { definition: DefinedStat {
            characteristic, offset: 1,
            quantity: QueryQuantity {
                domain: QueryDomain::LinkedOpponentDefinition(LinkedOpponentMetric::Creatures),
                predicate: Default::default(), reduction: QueryReduction::Count,
            },
        } };
        child
    };
    let axes = [axis("power", EffectiveStat::Power), axis("toughness", EffectiveStat::Toughness)];
    let mut card = sample_card(id, "Chosen-opponent statistic", vec![CardType::Creature],
        false, false, vec![entry, axes[0].clone(), axes[1].clone()], vec![]);
    card.power = None;
    card.toughness = None;
    let findings = vec![entry_finding, stat_finding];
    let check = |card: &CardDefinition, findings: &[AbilityFinding]| build_card_slots_for_projection(card, findings, &sample_metadata(), 6);
    check(&card, &findings).unwrap();
    assert!(check(&card, &findings[1..]).is_err());
    card.abilities[0].kind = AbilityKind::Entry { rule: EntryRule::Tapped };
    assert!(check(&card, &findings).is_err());
    card.abilities[0].kind = AbilityKind::Entry { rule: EntryRule::ChooseOpponent {
        changes_entry_controller: false, counter_per_controlled_creature: None,
    } };
    card.abilities.pop();
    assert!(check(&card, &findings).is_err());
}

#[test]
fn projection_binds_tapped_depletion_entry_and_its_paid_mana_sibling() {
    use artifacts::activation_requirements::{ManaAftermath, SourceCounterCost};
    use artifacts::entry::EntryRule;
    use artifacts::CounterKind;
    let id = "b596738f-b4a2-4fe3-a7be-f83e8ec931d4";
    let key = format!("{id}:static:front:n1");
    let mana_key = format!("{id}:ability:ab2");
    let mut entry = sample_finding(&key, "front", Some(1), Some("entry"), vec![]);
    entry.ability_id = "static:front:n1".into();
    entry.event = "zone.change".into();
    entry.active_zone = "all".into();
    entry.template_id = Some("fixed-self-tapped-counter-entry-v2".into());
    entry.capabilities = ["counter.placement.quantity_replacement",
        "counter.producer.fixed_self_entry", "zone.entry.tapped_state"]
        .into_iter().map(str::to_owned).collect();
    entry.handler_ids = vec!["replacement.zone.self-tapped-counter-entry.v2".into()];
    let mut mana = sample_finding(&mana_key, "front", Some(2), Some("activated"), vec![]);
    mana.ability_id = "ability:ab2".into();
    mana.event = "activate".into();
    mana.template_id = Some("activated-mana-fixed-result-v2".into());
    mana.handler_ids = vec!["ability.activated.mana.fixed-result.v2".into(), "activation.catalog.pinned.v1".into()];
    mana.capabilities = ["activation.source_counter_removal.fixed",
        "mana.activated.counter_depletion_result", "mana.activated.fixed_output",
        "mana.activated.fixed_result", "mana.activated.restricted_fixed_output"]
        .into_iter().map(str::to_owned).collect();
    let child = |suffix, rule| {
        let mut ability = sample_implicit_spell(id, "front");
        ability.id = format!("{key}:{suffix}");
        ability.kind = AbilityKind::Entry { rule };
        ability
    };
    let mut activated = sample_tap_mana_ability(&mana_key);
    let AbilityKind::Activated { activation } = &mut activated.kind else { unreachable!() };
    activation.result = ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 2, 0]));
    activation.requirements.source_counter = Some(SourceCounterCost {
        counter: CounterKind::Depletion, amount: 1, any_kind: false,
    });
    activation.requirements.mana_aftermath =
        Some(ManaAftermath::SacrificeWhenCounterEmpty(CounterKind::Depletion));
    let card = sample_card(id, "Depletion fixture", vec![CardType::Land], false, false,
        vec![child("tapped", EntryRule::Tapped), child("counters", EntryRule::Counters {
            counter: CounterKind::Depletion, amount: 2,
        }), activated], vec![]);
    let rows = vec![mana, entry];
    let check = |card: &CardDefinition, findings: &[AbilityFinding]| {
        build_card_slots_for_projection(card, findings, &sample_metadata(), 6)
    };
    for color in &ManaColor::ALL[..5] {
        let mut colored = card.clone();
        let AbilityKind::Activated { activation } = &mut colored.abilities[2].kind
            else { unreachable!() };
        let mut bundle = [0; 6];
        bundle[color.index()] = 2;
        activation.result = ActivationResult::Mana(ManaOutput::FixedBundle(bundle));
        assert!(check(&colored, &rows).is_ok());
    }
    assert!(check(&card, &rows[1..]).is_err());
    let mut wrong = rows.clone();
    wrong[0].line = Some(3);
    assert!(check(&card, &wrong).is_err());
    let mut wrong = card.clone();
    wrong.abilities[1].kind = AbilityKind::Entry { rule: EntryRule::Counters {
        counter: CounterKind::Depletion, amount: 3,
    }};
    assert!(check(&wrong, &rows).is_err());
    let mut wrong = card.clone();
    wrong.abilities[2] = sample_tap_mana_ability(&mana_key);
    assert!(check(&wrong, &rows).is_err());
    let mut wrong = card;
    wrong.abilities[0].id = format!("{key}:elsewhere:tapped");
    assert!(check(&wrong, &rows).is_err());
}

#[test]
fn projection_life_total_definition_requires_both_axes_of_one_printed_line() {
    use artifacts::{DefinedStat, EffectiveStat};
    use artifacts::quantity::{QueryDomain, QueryQuantity, QueryReduction};
    let id = "b596738f-b4a2-4fe3-a7be-f83e8ec931d5";
    let key = format!("{id}:static:front:n1");
    let mut finding = sample_finding(&key, "front", Some(1), Some("stat_definition"), vec![]);
    finding.ability_id = "static:front:n1".into();
    finding.event = "continuous".into();
    finding.active_zone = "all".into();
    finding.template_id = Some("continuous-query-life-power-toughness-definition-v1".into());
    finding.capabilities = ["continuous.characteristics.query_power_toughness_definition",
        "quantity_expression.current_player_value"].into_iter().map(str::to_owned).collect();
    finding.handler_ids = vec!["ability.static.query-power-toughness-definition.v1".into()];
    let axis = |suffix, characteristic| {
        let mut ability = sample_implicit_spell(id, "front");
        ability.id = format!("{key}:{suffix}");
        ability.kind = AbilityKind::StatDefinition { definition: DefinedStat {
            characteristic,
            quantity: QueryQuantity { domain: QueryDomain::ControllerLifeTotal,
                predicate: Default::default(), reduction: QueryReduction::Count },
            offset: 0,
        }};
        ability
    };
    let mut card = sample_card(id, "Life statistic fixture", vec![CardType::Creature], false, false,
        vec![axis("power", EffectiveStat::Power), axis("toughness", EffectiveStat::Toughness)], vec![]);
    card.power = None;
    card.toughness = None;
    let check = |card: &CardDefinition, finding: &AbilityFinding| {
        build_card_slots_for_projection(card, std::slice::from_ref(finding), &sample_metadata(), 6)
    };
    assert!(check(&card, &finding).is_ok());
    let mut wrong = finding.clone();
    wrong.capabilities.pop();
    assert!(check(&card, &wrong).is_err());
    let mut wrong = card.clone();
    let AbilityKind::StatDefinition { definition } = &mut wrong.abilities[1].kind else { unreachable!() };
    definition.quantity.domain = QueryDomain::ControllerHandCount;
    assert!(check(&wrong, &finding).is_err());
    let mut wrong = card.clone();
    let AbilityKind::StatDefinition { definition } = &mut wrong.abilities[0].kind else { unreachable!() };
    definition.characteristic = EffectiveStat::Toughness;
    assert!(check(&wrong, &finding).is_err());
    card.abilities.pop();
    assert!(check(&card, &finding).is_err());
}

#[test]
fn projection_static_axes_require_exact_line_kind_and_child_characteristic() {
    use artifacts::{DefinedStat, EffectiveStat, ObjectPredicate};
    use artifacts::quantity::{QueryDomain, QueryQuantity, QueryReduction};
    let id = "4a6b254e-76fb-4712-ac34-5e26c311b2e4";
    let key = format!("{id}:static:front:n2");
    let mut finding = sample_finding(&key, "front", Some(2), Some("stat_definition"), vec![]);
    finding.ability_id = "static:front:n2".into();
    finding.event = "continuous".into();
    finding.active_zone = "all".into();
    finding.template_id = Some("continuous-query-power-toughness-definition-v1".into());
    finding.handler_ids = vec!["ability.static.query-power-toughness-definition.v1".into()];
    finding.capabilities = vec!["continuous.characteristics.query_power_toughness_definition".into()];
    let axis = |suffix: &str, characteristic| {
        let mut ab = sample_implicit_spell(id, "front");
        ab.id = format!("{key}:{suffix}");
        ab.kind = AbilityKind::StatDefinition { definition: DefinedStat {
            characteristic, offset: 0,
            quantity: QueryQuantity {
                domain: QueryDomain::Battlefield,
                predicate: ObjectPredicate {
                    zones: vec![np_game_types::object::Zone::Battlefield],
                    controller: artifacts::ControllerRelation::ContextController,
                    types_all: vec![CardType::Creature],
                    ..Default::default()
                },
                reduction: QueryReduction::Count,
            },
        }};
        ab
    };
    let check = |children, source: &AbilityFinding| {
        let mut card = sample_card(id, "Source fixture", vec![CardType::Creature], false, false, children, vec![]);
        card.power = None;
        card.toughness = None;
        build_card_slots_for_projection(&card, std::slice::from_ref(source), &sample_metadata(), 6)
    };
    let power = axis("power", EffectiveStat::Power);
    let toughness = axis("toughness", EffectiveStat::Toughness);
    check(vec![power.clone()], &finding).unwrap();
    check(vec![power.clone(), toughness.clone()], &finding).unwrap();
    assert!(check(vec![axis("power", EffectiveStat::Toughness)], &finding).is_err());
    assert!(check(vec![], &finding).is_err());
    let mut bad = finding.clone();
    bad.line = Some(3);
    assert!(check(vec![power.clone()], &bad).is_err());
    let mut bad = finding.clone();
    bad.face_id = Some("back".into());
    assert!(check(vec![power.clone()], &bad).is_err());
    finding.native_kind = Some("entry".into());
    assert!(check(vec![power], &finding).is_err());
}

pub(super) fn sample_token_spell(card_id: &str, token_id: &str) -> AbilityDefinition {
    AbilityDefinition {
        id: format!("{card_id}:spell:front"),
        kind: AbilityKind::Spell,
        targets: Vec::new(),
        instructions: vec![Operation::CreateToken {
            token: token_id.to_owned(),
            count: 1,
            recipient: None,
            tapped: false,
            attacking: false,
            cleanup: None,
        }],
        costs: None,
        modes: Vec::new(),
        mode_count: None,
        min_modes: None,
        max_modes: None,
        allow_repeat_modes: false,
        target_groups: Vec::new(),
    }
}



pub(super) fn make_blocked_entry(oracle_id: &str, name: &str, reason: &str) -> ProjectedPackCard {
    let row = ProjectedCardRow {
        oracle_id: oracle_id.to_owned(),
        name: name.to_owned(),
        commander_legal: true,
        status: CardStatus::BlockedNative,
        card_issue: Some(reason.to_owned()),
        findings: Vec::new(),
        strict_issues: vec![reason.to_owned()],
        definition_sha256: None,
        sticker_sheet: None,
        derivative_count: 0,
        rejected_native_count: 0,
        rejected_upstream_count: 0,
        card_level_only: true,
        blocker_class: BlockerClass::CardLevelNative,
    };
    ProjectedPackCard {
        row,
        card: None,
        derivatives: Vec::new(),
        metadata: ProgramMetadata::default(),
    }
}

#[test]
fn sticker_sheet_projection_preserves_printed_prices_but_never_creates_pack_card() {
    let text = "{TK}{TK} — Flying\n{TK}{TK}{TK} — When this enters, you get {TK}.\n{TK}{TK} — 1/4\n{TK}{TK}{TK}{TK} — 6/5";
    let input = sticker_projection_input(text);
    let options = ProjectionOptions {
        schema_version: 6,
        profile: CapabilityProfile::CommanderReview,
        threads: 1,
    };
    let projection = project_one_full(&input, ProgramMetadata::default(), &options);
    assert_eq!(projection.row.status, CardStatus::BlockedNative);
    assert_eq!(projection.row.oracle_id, input.record.oracle_id);
    assert!(projection.row.definition_sha256.is_none());
    assert!(projection.card.is_none());
    assert!(projection.derivatives.is_empty());

    let sheet = projection.row.sticker_sheet.as_ref().unwrap();
    assert_eq!(sheet.ability_slots[0].tickets.get(), 2);
    assert_eq!(sheet.ability_slots[1].tickets.get(), 3);
    assert_eq!(sheet.ability_slots[1].rules_text, "When this enters, you get {TK}.");
    assert_eq!(sheet.power_toughness_slots[1].tickets.get(), 4);
    assert_eq!(sheet.power_toughness_slots[1].power, 6);
    assert_eq!(sheet.power_toughness_slots[1].toughness, 5);

    assert_eq!(project_sticker_sheet(&input, 5).unwrap(), None);
    let wire = serde_json::to_vec(&projection.row).unwrap();
    assert_eq!(serde_json::from_slice::<ProjectedCardRow>(&wire).unwrap(), projection.row);
}

#[test]
fn sticker_sheet_projection_rejects_malformed_or_unbound_printed_sources() {
    let text = "{TK} — Flying\n{TK} — Haste\n{TK} — 1/4\n{TK} — 6/5";
    for invalid in [
        text.replace("{TK}", "{T}"),
        text.replace(" — ", " - "),
        text.replace("Flying", "3/3"),
        text.replace("Flying", "65536/3"),
        text.replace("1/4", "Reach"),
        text.replace("6/5", "65536/5"),
        format!("{text}\n{{TK}} — 8/8"),
    ] {
        assert!(project_sticker_sheet(&sticker_projection_input(&invalid), 6).is_err());
    }
    let mut input = sticker_projection_input(text);
    input.program.faces[0].oracle_text.push(' ');
    assert!(project_sticker_sheet(&input, 6).is_err());

    let mut input = sticker_projection_input(text);
    input.program.faces[0].oracle_text_hash = Some("0".repeat(64));
    input.program.oracle_source_hash = "0".repeat(64);
    assert!(project_sticker_sheet(&input, 6).is_err());

    let mut input = sticker_projection_input(text);
    input.program.abilities.push(np_lowering::lowering::input::AbilityIR::default());
    assert!(project_sticker_sheet(&input, 6).is_err());

    let mut input = sticker_projection_input(text);
    input.record.type_line = "Artifact — Stickers".into();
    assert_eq!(project_sticker_sheet(&input, 6).unwrap(), None);
}

fn sticker_projection_input(text: &str) -> ProjectionInput {
    let oracle_text_hash = digest(&SHA256, text.as_bytes()).as_ref().iter().map(|byte| format!("{byte:02x}")).collect::<String>();
    let record = CardRecord {
        oracle_id: "00000000-0000-0000-0000-000000000001".into(),
        name: "Sample Sticker Sheet".into(),
        type_line: "Stickers".into(),
        layout: "normal".into(),
        oracle_text: text.into(),
        commander_legal: true,
        ..CardRecord::default()
    };
    let program = CardProgram {
        oracle_id: record.oracle_id.clone(),
        faces: vec![np_lowering::lowering::input::FaceIR {
            face_id: "front".into(),
            name: record.name.clone(),
            type_line: record.type_line.clone(),
            oracle_text: record.oracle_text.clone(),
            oracle_text_hash: Some(oracle_text_hash.clone()),
            ..np_lowering::lowering::input::FaceIR::default()
        }],
        oracle_source_hash: oracle_text_hash,
        trust_level: "trusted".into(),
        ..CardProgram::default()
    };
    ProjectionInput { record, program }
}

#[test]
fn equip_receipt_binds_only_the_matching_static_line_to_the_catalog() {
    use np_card_program::artifacts::{ControllerRelation, ObjectPredicate, TargetRequirement};
    use np_game_types::object::Zone;
    let id = "00000000-0000-0000-0000-000000000040";
    let key = format!("{id}:catalog:front:ability:ab3");
    let mut equip = sample_tap_mana_ability(&key);
    let AbilityKind::Activated { activation } = &mut equip.kind else { unreachable!() };
    activation.cost.tap_source = false;
    activation.cost.mana.generic = 2;
    activation.timing = ActivationTiming::Sorcery;
    activation.result = ActivationResult::Stack;
    equip.targets.push(TargetRequirement::Object {
        predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            types_all: vec![CardType::Creature],
            ..Default::default()
        }
    });
    equip.instructions.push(Operation::AttachSource { target: 0 });
    let mut card = sample_card(id, "Test Equipment", vec![CardType::Artifact], false, false,
        vec![sample_implicit_spell(id, "front"), equip], vec![]);
    card.subtypes.push("equipment".into());
    let mut catalog = sample_finding(&key, "front", None, Some("activated"), vec![]);
    catalog.ability_id = "ability:catalog:front:ab3".into();
    catalog.event = "activate".into();
    catalog.template_id = Some("activated-ability-catalog-v1".into());
    catalog.native_ops.push("attach_source".into());
    catalog.handler_ids.push("activation.catalog.pinned.v1".into());
    let mut printed = sample_finding(&format!("{id}:static:front:n3"), "front", Some(3), None, vec![]);
    printed.ability_id = "static:front:n3".into();
    printed.event = "continuous".into();
    printed.template_id = Some("printed-keyword-list-v1".into());
    printed.capabilities.push("attachment.equip.fixed_mana".into());
    let check = |rows: &[AbilityFinding]| build_card_slots_for_projection(
        &card, rows, &sample_metadata(), 6,
    );
    assert!(check(&[catalog.clone(), printed.clone()]).is_ok());
    assert!(check(&[printed.clone(), catalog.clone()]).is_ok());
    assert!(check(std::slice::from_ref(&catalog)).is_err());
    assert!(check(std::slice::from_ref(&printed)).is_err());
    assert!(check(&[catalog.clone(), printed.clone(), printed.clone()]).is_err());
    for change in 0..7 {
        let mut rows = [catalog.clone(), printed.clone()];
        match change {
            0 => rows[1].line = Some(2),
            1 => rows[1].face_id = Some("back".into()),
            2 => rows[0].native_ops.clear(),
            3 => rows[1].capabilities.clear(),
            4 => rows[0].ability_id = "ability:catalog:front:ab2".into(),
            5 => rows[1].key = "another:static:front:n3".into(),
            _ => rows[1].native_kind = Some("activated".into()),
        }
        assert!(check(&rows).is_err());
    }
}

#[test]
fn equip_projection_emits_independent_printed_and_native_slots_on_named_faces() {
    use np_card_program::artifacts::{
        CardFaceDefinition, CardLayout, ControllerRelation, ObjectPredicate, TargetRequirement,
    };
    use np_game_types::object::Zone;
    let id = "00000000-0000-0000-0000-000000000041";
    let front = "A Fixture: Equipment";
    let back = "A Distinct Equipment";
    let equip = |face: &str, line| {
        let key = format!("{id}:catalog:{face}:ability:ab{line}");
        let mut ability = sample_tap_mana_ability(&key);
        let AbilityKind::Activated { activation } = &mut ability.kind else { unreachable!() };
        activation.cost.tap_source = false;
        activation.cost.mana.generic = line;
        activation.timing = ActivationTiming::Sorcery;
        activation.result = ActivationResult::Stack;
        ability.targets = vec![TargetRequirement::Object { predicate: ObjectPredicate {
            zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
            types_all: vec![CardType::Creature], ..Default::default()
        }}];
        ability.instructions = vec![Operation::AttachSource { target: 0 }];
        let mut catalog = sample_finding(&key, face, None, Some("activated"), vec![]);
        catalog.ability_id = format!("ability:catalog:{face}:ab{line}");
        catalog.event = "activate".into();
        catalog.template_id = Some("activated-ability-catalog-v1".into());
        catalog.native_ops.push("attach_source".into());
        catalog.handler_ids.push("activation.catalog.pinned.v1".into());
        let source_id = format!("static:{face}:n{line}");
        let mut printed = sample_finding(&format!("{id}:{source_id}"), face, Some(u32::from(line)), None, vec![]);
        printed.ability_id = source_id;
        printed.event = "continuous".into();
        printed.template_id = Some("printed-keyword-list-v1".into());
        printed.capabilities.push("attachment.equip.fixed_mana".into());
        (ability, catalog, printed)
    };
    let (front_equip, front_catalog, front_line) = equip(front, 2);
    let (back_equip, back_catalog, back_line) = equip(back, 3);
    let mut card = sample_card(id, &format!("{front} // {back}"), vec![CardType::Artifact], false, false,
        vec![sample_implicit_spell(id, front), front_equip], vec![]);
    card.layout = CardLayout::Transform;
    card.subtypes.push("equipment".into());
    card.secondary_face = Some(CardFaceDefinition {
        face_id: back.into(), name: back.into(), card_types: vec![CardType::Artifact],
        legendary: false, basic: false, snow: false, world: false, subtypes: vec!["equipment".into()],
        power: None, toughness: None, loyalty: None, defense: None, keywords: vec![], colors: vec![],
        mana_cost: None, aura_enchant: None, saga_final_chapter: None, abilities: vec![back_equip],
    });
    let emit = |findings| emit_verified_pack(vec![make_entry(card.clone(), findings, vec![])], &sample_config());
    let findings = vec![back_line, front_catalog, back_catalog, front_line];
    let (bytes, _) = emit(findings.clone()).unwrap();
    Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap();
    let raw: Value = serde_json::from_slice(&bytes).unwrap();
    let slots = raw["source_slots"]["cards"][0]["slots"].as_array().unwrap();
    for face in [front, back] {
        let own: Vec<_> = slots.iter().filter(|slot| slot["face_id"] == face).collect();
        assert_eq!(own.len(), 2);
        assert_eq!(own.iter().filter(|slot| slot["representation"]["equip"] == true).count(), 1);
    }
    let mut misplaced = findings.clone();
    misplaced[0].face_id = Some(front.into());
    assert!(emit(misplaced).is_err());
    let mut wrong_line = findings.clone();
    wrong_line[0].line = Some(2);
    assert!(emit(wrong_line).is_err());
    assert!(emit(findings[1..].to_vec()).is_err());
}

pub(super) fn sample_token(parent_card: &str, parent_ability: &str) -> TokenDefinition {
    TokenDefinition {
        id: format!("token:{parent_ability}:0"),
        parent_card: parent_card.to_owned(),
        parent_ability: parent_ability.to_owned(),
        instruction_path: None,
        definition_sha256: String::new(),
        name: "Soldier".to_owned(),
        card_types: vec![CardType::Creature],
        subtypes: vec!["Soldier".to_owned()],
        colors: vec![ManaColor::White],
        power: Some(1),
        toughness: Some(1),
        keywords: Vec::new(),
        abilities: Vec::new(),
        legendary: false,
    }
}

#[test]
fn normalize_corpus_program_abilities_forwards_top_level_source_span() {
    let mut program = json!({
        "abilities": [
            {
                "semantic_key": "card:a1",
                "source_span": { "line": 3, "start": 10, "end": 20 },
                "runtime": {
                    "provenance": { "face_id": "front" }
                }
            },
            {
                "semantic_key": "card:a2",
                "source_span": { "line": 9, "start": 30, "end": 40 },
                "runtime": {
                    "provenance": {
                        "face_id": "front",
                        "source_span": { "line": 2, "start": 0, "end": 5 }
                    }
                }
            }
        ]
    });

    normalize_corpus_program_abilities(&mut program);

    assert_eq!(
        program["abilities"][0]["provenance"]["source_span"]["line"],
        json!(3)
    );
    assert_eq!(
        program["abilities"][1]["provenance"]["source_span"]["line"],
        json!(2)
    );
}

#[test]
fn decode_capture_value_with_metadata_extracts_compiler_and_registry_pins() {
    let raw = json!({
        "record": {
            "oracle_id": "00000000-0000-0000-0000-000000000001",
            "name": "Test Card",
            "commander_legal": true,
            "layout": "normal",
            "type_line": "Creature — Soldier",
            "mana_cost": "{1}{W}",
            "colors": ["W"],
            "color_identity": ["W"],
            "power": "2",
            "toughness": "2",
            "keywords": [],
            "oracle_text": ""
        },
        "program": {
            "schema_version": 2,
            "compiler_version": "oracle-ir-v1301",
            "oracle_source_hash": HEX64_B,
            "rulings_source_hash": HEX64_C,
            "fingerprint": HEX64_A,
            "trust_level": "trusted",
            "requires_arbiter": false,
            "provenance": {
                "capability_profile": "commander_review",
                "capability_registry_fingerprint": HEX64_D,
                "stock_preflight_program_fingerprint": HEX64_E
            },
            "faces": [],
            "abilities": [],
            "residuals": []
        }
    });

    let (_input, meta) = decode_capture_value_with_metadata(raw, Path::new("test.jsonl"), 1)
        .expect("decode should succeed");
    assert_eq!(meta.compiler_version.as_deref(), Some("oracle-ir-v1301"));
    assert_eq!(meta.schema_version, Some(2));
    assert_eq!(meta.capability_profile.as_deref(), Some("commander_review"));
    assert_eq!(
        meta.capability_registry_fingerprint.as_deref(),
        Some(HEX64_D)
    );
    assert_eq!(
        meta.stock_preflight_program_fingerprint.as_deref(),
        Some(HEX64_E)
    );
}

#[test]
fn projection_named_transform_preserves_both_faces_and_rejects_reassignment() {
    use np_card_program::artifacts::{CardFaceDefinition, CardLayout, TriggerEvent};
    let id = "30000000-0000-0000-0000-000000000051";
    let mut card = sample_card(id, "Chronicle // Witness", vec![CardType::Enchantment],
        false, false, vec![sample_implicit_spell(id, "Chronicle")], vec![]);
    card.layout = CardLayout::Transform;
    let mut trigger = sample_implicit_spell(id, "Witness");
    trigger.id = format!("{id}:trigger:Witness:n2");
    trigger.kind = AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield };
    trigger.instructions = vec![Operation::GainLife { amount: 1 }];
    let key = trigger.id.clone();
    card.secondary_face = Some(CardFaceDefinition {
        face_id: "Witness".into(), name: "Witness".into(), card_types: vec![CardType::Creature],
        legendary: false, basic: false, snow: false, world: false, subtypes: vec![],
        power: Some(2), toughness: Some(2), loyalty: None, defense: None,
        keywords: vec![Keyword::Flying], colors: vec![ManaColor::White],
        mana_cost: None, aura_enchant: None, saga_final_chapter: None, abilities: vec![trigger],
    });
    let mut findings = vec![
        sample_finding(&format!("{id}:static:Witness:n1"), "Witness", Some(1),
            Some("printed_keywords"), vec!["flying"]),
        sample_finding(&key, "Witness", Some(2), Some("triggered"), vec![]),
    ];
    let build = |rows: &[AbilityFinding]| build_card_slots_for_projection(&card, rows, &sample_metadata(), 6);
    assert!(build(&findings).is_ok());
    assert!(build(&findings[..1]).is_err());
    findings[1].native_kind = Some("activated".into());
    assert!(build(&findings).is_err());
    findings[1].native_kind = Some("triggered".into());
    findings[1].face_id = Some("Chronicle".into());
    assert!(build(&findings).is_err());
    findings[1].face_id = Some("Witness".into());
    findings[0].face_id = Some("Chronicle".into());
    assert!(build(&findings).is_err());
}

