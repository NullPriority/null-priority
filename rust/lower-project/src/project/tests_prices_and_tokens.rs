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


use super::tests_capture_and_slots::{sample_token, sample_token_spell};

#[test]
fn enchanted_equipment_projection_binds_each_static_payload_to_its_quoted_source() {
    use artifacts::continuous::{ContinuousModifier, RecipientBinding};
    use artifacts::{AuraEnchant, ObjectPredicate};
    use np_card_program::layer_spec::Modifier;
    use np_game_types::object::Zone;

    let id = "40000000-0000-0000-0000-000000000045";
    let enchant = AuraEnchant {
        ability: format!("{id}:static:front:n1"),
        predicate: Some(ObjectPredicate {
            zones: vec![Zone::Battlefield], exclude_source: true, ..Default::default()
        }),
        player: None,
    };
    let mut spell = sample_implicit_spell(id, "front");
    spell.targets = vec![enchant.target_requirement()];
    let mut owner = sample_implicit_spell(id, "front");
    owner.id = format!("{id}:static:front:n4");
    let mut base = sample_finding(&owner.id, "front", Some(4), Some("continuous"), vec![]);
    base.ability_id = "static:front:n4".into();
    base.event = "characteristics.evaluate".into();
    base.template_id = Some("continuous-public-conditional-typed-grant-v1".into());
    base.handler_ids = vec!["continuous.characteristics.fixed-public-state.v2".into()];
    base.capabilities = [
        "continuous.ability.fixed_public_state_grant", "continuous.ability.static_characteristic_grant",
        "continuous.attached.fixed_characteristics", "continuous.characteristics.fixed_public_state",
    ].into_iter().map(str::to_owned).collect();
    let mut child = sample_finding(&format!("{id}:static:granted:front:n4"), "front", Some(4),
        Some("granted_equipment_static_component"), vec![]);
    child.ability_id = "static:granted:front:n4".into();
    child.event = "characteristics.evaluate".into();
    child.template_id = Some("continuous-attached-fixed-characteristics-v1".into());
    child.handler_ids = vec!["continuous.attached.fixed-characteristics.v1".into()];
    child.capabilities = [
        "continuous.ability.static_characteristic_grant", "continuous.attached.fixed_characteristics",
    ].into_iter().map(str::to_owned).collect();
    let mut enchant_row = sample_finding(&enchant.ability, "front", Some(1), Some("aura_enchant"), vec![]);
    enchant_row.ability_id = "static:front:n1".into();

    for (keyword, power, toughness) in [
        (Keyword::Flying, 0, 0), (Keyword::Haste, 1, 0), (Keyword::Lifelink, 0, 0),
        (Keyword::Deathtouch, 0, 0), (Keyword::Trample, 1, 1),
    ] {
        owner.kind = AbilityKind::Continuous { modifier: ContinuousModifier {
            recipients: RecipientBinding::EnchantedEquipmentBearer { predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature], ..Default::default()
            }},
            modifier: Modifier { power, toughness, keywords: vec![keyword], ..Default::default() },
        }};
        let mut card = sample_card(id, "Equipment Aura", vec![CardType::Enchantment],
            false, false, vec![spell.clone(), owner.clone()], vec![]);
        card.subtypes = vec!["aura".into()];
        card.aura_enchant = Some(enchant.clone());
        let verify = |rows: &[AbilityFinding]| build_card_slots_for_projection(
            &card, rows, &sample_metadata(), 6,
        );
        let rows = [enchant_row.clone(), base.clone(), child.clone()];
        assert!(verify(&rows).is_ok());
        assert!(verify(&rows[..2]).is_err());
        let mut unrelated = rows.clone();
        unrelated[1].handler_ids = vec!["continuous.attached.fixed-characteristics.v1".into()];
        assert!(verify(&unrelated).is_err());
        let mut wrong_face = rows.clone();
        wrong_face[2].face_id = Some("back".into());
        assert!(verify(&wrong_face).is_err());
        let mut wrong_line = rows.clone();
        wrong_line[2].line = Some(3);
        assert!(verify(&wrong_line).is_err());
    }
}

#[test]
fn spell_granted_trigger_receipt_binds_exact_source_face_event_and_body() {
    use artifacts::{GrantedAbility, LibraryInstruction, ObjectPredicate, TriggerEvent};
    use np_card_program::event_spec::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming};
    use np_card_program::layer_spec::Modifier;
    use np_game_types::object::Zone;
    let id = "40000000-0000-0000-0000-000000000002";
    let mut parent = sample_implicit_spell(id, "front");
    let local = "trigger:front:n1:granted";
    let body = AbilityDefinition {
        id: local.into(),
        kind: AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone {
                transition: ZoneTiming::Dies, subject: SubjectRelation::Source,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield], ..Default::default()
                },
                token: None, mana_value_at_most: None, equipped: None,
            },
            cardinality: Cardinality::EachMember, limit: None, intervening: None,
        }) },
        instructions: vec![Operation::Library {
            instruction: LibraryInstruction::RevealUntil {
                predicate_groups: vec![vec![ObjectPredicate {
                    zones: vec![Zone::Library], types_any: vec![CardType::Creature],
                    ..Default::default()
                }]],
                selection: artifacts::RevealUntilSelection::Matching, stop_count: 1,
                stop_count_expr: None, selected_destination: artifacts::RevealUntilSelectedDestination::Battlefield,
                entry_tapped: false, remainder_destination: artifacts::LibraryRestDestination::Bottom,
                remainder_order: artifacts::RemainderOrder::Random,
            },
        }],
        ..parent.clone()
    };
    parent.targets.push(artifacts::TargetRequirement::Creature);
    parent.instructions.push(Operation::ModifyTarget {
        target: 0, condition: None,
        modifier: Modifier {
            power: 0, toughness: 0, keywords: vec![], remove_keywords: vec![], protection: vec![],
            granted_abilities: vec![GrantedAbility::Triggered {
                ability_id: local.into(), event: "creature.dies.self".into(),
                label: "When this creature dies".into(), body: Some(Box::new(body)),
            }],
        },
    });
    let mut base = sample_finding(&parent.id, "front", Some(1), Some("spell"), vec![]);
    base.event = "resolve".into();
    base.active_zone = "stack".into();
    base.ability_id = "spell:front".into();
    let mut child = sample_finding(&format!("{id}:{local}"), "front", Some(1),
        Some("spell_granted_triggered"), vec![]);
    child.event = "creature.dies.self".into();
    child.ability_id = local.into();
    let card = sample_card(id, "Granted trigger", vec![CardType::Instant],
        false, false, vec![parent], vec![]);
    let verify = |card: &CardDefinition, findings: &[AbilityFinding]| {
        build_card_slots_for_projection(card, findings, &sample_metadata(), 6)
    };
    assert!(verify(&card, &[base.clone(), child.clone()]).is_ok());
    assert!(verify(&card, std::slice::from_ref(&base)).is_err());
    let mut bad = child.clone();
    bad.event = "permanent.leave.self".into();
    assert!(verify(&card, &[base.clone(), bad]).is_err());
    let mut bad = child.clone();
    bad.line = Some(2);
    assert!(verify(&card, &[base.clone(), bad]).is_err());
    let mut bad = child.clone();
    bad.key = format!("foreign:{local}");
    assert!(verify(&card, &[base.clone(), bad]).is_err());
    let mut absent = card.clone();
    let Operation::ModifyTarget { modifier, .. } = &mut absent.abilities[0].instructions[0]
        else { unreachable!() };
    let GrantedAbility::Triggered { body, .. } = &mut modifier.granted_abilities[0]
        else { unreachable!() };
    *body = None;
    assert!(verify(&absent, &[base, child]).is_err());
}

#[test]
fn attached_goad_projection_binds_both_wires_to_one_checked_line() {
    use np_card_program::artifacts::AttachedGoadSubtype;
    use np_card_program::artifacts::ContinuousModifier;
    use np_card_program::artifacts::ObjectPredicate;
    use np_card_program::artifacts::RecipientBinding;
    use np_card_program::layer_spec::Modifier;
    use np_game_types::object::Zone;
    let id = "00000000-0000-0000-0000-000000000043";
    let mut primary = sample_implicit_spell(id, "front");
    primary.id = format!("{id}:static:front:n1");
    primary.kind = AbilityKind::Continuous {
        modifier: ContinuousModifier {
            recipients: RecipientBinding::AttachedObject { predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature], ..Default::default()
            } },
            modifier: Modifier { power: 2, ..Default::default() },
        },
    };
    let mut sibling = primary.clone();
    sibling.id = format!("{}:attached-goad", primary.id);
    sibling.kind = AbilityKind::AttachedGoad { source_subtype: AttachedGoadSubtype::Equipment };
    let mut finding = sample_finding(&primary.id, "front", Some(1), Some("continuous"), vec![]);
    finding.ability_id = "static:front:n1".into();
    finding.event = "characteristics.evaluate".into();
    finding.template_id = Some("static-attached-goad-composition-v1".into());
    finding.capabilities = vec!["combat.goad.attached_creature".into(), "continuous.attached.fixed_characteristics".into()];
    finding.handler_ids = vec!["continuous.attached.fixed-characteristics.v1".into(), "ability.static.attached-goad.v1".into()];
    let mut card = sample_card(id, "Test equipment", vec![CardType::Artifact], false, false,
        vec![sample_implicit_spell(id, "front"), primary, sibling], vec![]);
    card.subtypes.push("equipment".into());
    let check = |c: &CardDefinition, f: &AbilityFinding| {
        build_card_slots_for_projection(c, std::slice::from_ref(f), &sample_metadata(), 6)
    };
    check(&card, &finding).unwrap();
    let mut altered = finding.clone();
    altered.handler_ids.reverse();
    assert!(check(&card, &altered).is_err());
    altered = finding.clone();
    altered.line = Some(2);
    assert!(check(&card, &altered).is_err());
    altered = finding.clone();
    altered.face_id = Some("back".into());
    assert!(check(&card, &altered).is_err());
    let mut wrong = card.clone();
    wrong.abilities[2].kind = AbilityKind::AttachedGoad { source_subtype: AttachedGoadSubtype::Aura };
    assert!(check(&wrong, &finding).is_err());
    let mut wrong = card.clone();
    wrong.abilities[2].id.push_str(":other");
    assert!(check(&wrong, &finding).is_err());
    let mut extra = card.abilities[2].clone();
    extra.id.push_str(":other");
    card.abilities.push(extra);
    assert!(check(&card, &finding).is_err());
    card.abilities.truncate(2);
    assert!(check(&card, &finding).is_err());
}

#[test]
fn keyword_cast_price_requires_exact_replicate_spell_and_same_line_paid_entry_copy() {
    use artifacts::cost::{CostSlotId, PaidEntryCopyCostSpec, PaidEntryCopyKeyword,
        RepeatableAddon, ReplicateCostSpec};
    use artifacts::instruction::{CopySpecOrigin, TokenCopyException};
    use artifacts::quantity::{AmountExpr, BoundAmountRef};
    use artifacts::{AbilityKind, CostSpec, ManaCost, Operation, TriggerEvent};
    use np_card_program::event_spec::{Cardinality, SourceRoster, Subscription, Timing};
    use projection::KeywordCastPrice;

    let id = "00000000-0000-0000-0000-000000000097";
    let slot = CostSlotId(0);
    let line = 2;
    let static_key = format!("{id}:static:front:n{line}");
    let cast_id = format!("{id}:spell:front");
    let trigger_key = format!("{id}:trigger:front:n{line}");
    let mana = ManaCost { generic: 2, colored: [0; 6] };
    let addon = RepeatableAddon { slot, mana };
    let verify = |card: &CardDefinition, rows: &[AbilityFinding], metadata: &ProgramMetadata| {
        build_card_slots_for_projection(card, rows, metadata, 6)
    };
    let mut carrier = sample_finding(&static_key, "front", Some(line), None, vec![]);
    carrier.ability_id = format!("static:front:n{line}");
    carrier.event = "cast.cost".into();
    carrier.active_zone = "all".into();
    let mut spell = sample_implicit_spell(id, "front");
    spell.instructions = vec![Operation::Draw { amount: 1 }];
    let replicate = CostSpec {
        addons: vec![addon.clone()],
        replicate: Some(ReplicateCostSpec { instance_id: format!("front:replicate:line:{line}"), slot }),
        ..Default::default()
    };
    spell.costs = Some(replicate.clone());
    let mut metadata = sample_metadata();
    metadata.keyword_cast_price = Some((static_key.clone(), line, KeywordCastPrice::Replicate, replicate));
    carrier.capabilities = vec!["casting.additional_cost.replicate_fixed_mana".into()];
    carrier.handler_ids = vec!["casting.replicate.fixed-mana.v1".into()];
    let spell_row = sample_finding(&cast_id, "front", None, Some("spell"), vec![]);
    let instant = sample_card(id, "Replicate Fixture", vec![CardType::Instant], false, false,
        vec![spell.clone()], vec![]);
    let rows = [carrier.clone(), spell_row];
    assert!(verify(&instant, &rows, &metadata).is_ok());
    assert!(verify(&instant, &rows[1..], &metadata).is_err());
    let mut altered = instant.clone();
    altered.abilities[0].costs.as_mut().unwrap().replicate.as_mut().unwrap().instance_id =
        "front:replicate:line:3".into();
    let mut fabricated = metadata.clone();
    fabricated.keyword_cast_price.as_mut().unwrap().3 = altered.abilities[0].costs.clone().unwrap();
    assert!(verify(&altered, &rows, &fabricated).is_err());

    carrier.handler_ids = vec!["casting.additional.paid-entry-copy.v1".into()];
    let mut trigger_row = sample_finding(&trigger_key, "front", Some(line), Some("triggered"), vec![]);
    trigger_row.ability_id = format!("trigger:front:n{line}");
    trigger_row.event = "permanent.enter.self".into();
    trigger_row.active_zone = "battlefield".into();
    trigger_row.native_ops = vec!["create_token_copy".into()];
    for (keyword, paid_keyword, amount, exception) in [
        (KeywordCastPrice::Squad, PaidEntryCopyKeyword::Squad,
            AmountExpr::Captured(BoundAmountRef::PaidEntryCopyCount), None),
        (KeywordCastPrice::Offspring, PaidEntryCopyKeyword::Offspring,
            AmountExpr::Fixed(1), Some(TokenCopyException {
                power: Some(1), toughness: Some(1), ..Default::default()
            })),
    ] {
        carrier.capabilities = vec!["casting.additional.paid_entry_copy".into()];
        if keyword == KeywordCastPrice::Squad {
            carrier.capabilities.push("casting.additional.squad_fixed_mana".into());
        }
        let instance_id = format!("front:n{line}");
        let price = CostSpec {
            addons: vec![addon.clone()],
            paid_entry_copy: Some(PaidEntryCopyCostSpec { instance_id: instance_id.clone(), keyword: paid_keyword, slot }),
            ..Default::default()
        };
        metadata.keyword_cast_price = Some((static_key.clone(), line, keyword, price.clone()));
        let mut spell = sample_implicit_spell(id, "front");
        spell.costs = Some(price);
        let mut entry = sample_implicit_spell(id, "front");
        entry.id = trigger_key.clone();
        entry.kind = AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember,
            limit: None, intervening: None, timing: Timing::PaidEntryCopyEntry { instance_id },
        }) };
        entry.instructions = vec![Operation::CreateTokenCopy {
            target: 0, amount, recipient: None, tapped: false, attacking: false,
            cleanup: None, origin: CopySpecOrigin::Source, copy_exception: exception,
            temporary_keywords: vec![], keyword_duration: None,
        }];
        let card = sample_card(id, "Paid Entry Copy Fixture", vec![CardType::Creature], false, false,
            vec![spell, entry], vec![]);
        let rows = [carrier.clone(), trigger_row.clone()];
        assert!(verify(&card, &rows, &metadata).is_ok());
        let mut wrong_line = rows.clone();
        wrong_line[1].line = Some(line + 1);
        assert!(verify(&card, &wrong_line, &metadata).is_err());
        let mut wrong_effect = card.clone();
        let Operation::CreateTokenCopy { amount, .. } = &mut wrong_effect.abilities[1].instructions[0]
            else { panic!("fixture copy effect changed"); };
        *amount = AmountExpr::Fixed(2);
        assert!(verify(&wrong_effect, &rows, &metadata).is_err());
        assert!(verify(&card, &rows[..1], &metadata).is_err());
    }
}

#[test]
fn fixed_mana_kicked_bounce_draw_emits_and_reopens_its_two_exact_source_slots() {
    use artifacts::instruction_path::EffectCondition;
    use np_lowering::lowering::input::{AbilityIR, FaceIR};

    let id = "c2898bbd-82a4-4d26-b6ee-169b0ebe71b4";
    let kicker = "Kicker {1}{U} (You may pay an additional {1}{U} as you cast this spell.)";
    let effect = "Return target nonland permanent to its owner's hand. If this spell was kicked, draw a card.";
    let oracle = format!("{kicker}\n{effect}");
    let price_id = format!("{id}:static:front:n1");
    let spell_id = format!("{id}:spell:front");
    let input = ProjectionInput {
        record: CardRecord {
            oracle_id: id.into(), name: "Into the Roil".into(), layout: "normal".into(),
            type_line: "Instant".into(), mana_cost: Some("{1}{U}".into()),
            commander_legal: true, colors: vec!["U".into()], color_identity: vec!["U".into()],
            keywords: vec!["Kicker".into()], oracle_text: oracle.clone(), ..Default::default()
        },
        program: CardProgram {
            oracle_id: id.into(), compiler_version: "oracle-ir-v1301".into(),
            trust_level: "trusted".into(), oracle_source_hash: HEX64_B.into(),
            rulings_source_hash: HEX64_C.into(), fingerprint: HEX64_A.into(),
            faces: vec![FaceIR {
                face_id: "front".into(), name: "Into the Roil".into(), type_line: "Instant".into(),
                oracle_text: oracle, ..Default::default()
            }],
            abilities: vec![
                AbilityIR {
                    key: spell_id.clone(), ability_id: "spell:front".into(), face_id: Some("front".into()),
                    event: "resolve".into(), active_zone: "stack".into(), destination: Some("graveyard".into()),
                    trust_level: "trusted".into(), provenance: json!({
                        "template_id":"fixed-kicked-spell-condition-v1", "source_span":{"line":2}
                    }),
                    target_schema: Some(json!({
                        "categories":["permanent"],"count":1,"types_none":["land"],"zones":["battlefield"]
                    })),
                    capability_dependencies: [
                        "permanent.return.owner_hand", "resolution.effect.fixed_cast_fact",
                        "resolution.effect.public_condition", "target.permanent.characteristic_predicate",
                        "target.revalidate_resolution", "zone.draw.library_to_hand",
                    ].into_iter().map(str::to_owned).collect(),
                    effects: vec![
                        json!({"card":"$target.0","op":"bounce"}),
                        json!({"cast_fact":"$context.kicked","condition":{"kind":"kicked_cast","schema_version":1},
                            "effects":[{"count":1,"op":"draw","player":"$controller","private":true}],
                            "mechanic_ids":["cr-121-drawing-a-card"],"op":"apply_if_public_condition",
                            "player":"$controller","prefix_mechanic_ids":["return-to-owner-hand","cr-115-targets"],
                            "schema_version":2}),
                    ],
                    ..Default::default()
                },
                AbilityIR {
                    key: price_id.clone(), ability_id: "static:front:n1".into(), face_id: Some("front".into()),
                    event: "cast.cost".into(), active_zone: "all".into(), trust_level: "trusted".into(),
                    provenance: json!({"template_id":"single-fixed-mana-kicker-v1","source_span":{"line":1}}),
                    capability_dependencies: vec!["casting.kicker.fixed_mana".into()],
                    handlers: vec![json!({
                        "event":"cast.cost","handler_id":"casting.kicker.fixed-mana.v1",
                        "requires_complete_card_program":true,"schema_version":1,
                        "kicker":{"ability_id":"ab1","cost_text":"{1}{U}","line_index":0,
                            "mana_cost":{"B":0,"C":0,"G":0,"GENERIC":1,"R":0,"U":1,"W":0},
                            "oracle_line":kicker,"schema_version":1}
                    })],
                    ..Default::default()
                },
            ],
            ..Default::default()
        },
    };
    assert!(verified_authored_spell_price(&input, 5).is_none());
    let options = ProjectionOptions {
        schema_version: 6, profile: CapabilityProfile::CommanderReview, threads: 1,
    };
    let projected = project_one_full(&input, sample_metadata(), &options);
    assert_eq!(projected.row.status, CardStatus::Lowered, "{:?}", projected.row.card_issue);
    let card = projected.card.as_ref().unwrap();
    let verify = |card: &CardDefinition, findings: &[AbilityFinding], metadata: &ProgramMetadata| {
        build_card_slots_for_projection(card, findings, metadata, 6)
    };
    verify(card, &projected.row.findings, &projected.metadata).unwrap();
    let mut compatible = input.clone();
    let compatible_id = "51acd176-e84d-42c2-acb2-cceeb28a9fec";
    compatible.record.oracle_id = compatible_id.into();
    compatible.record.name = "Blink of an Eye".into();
    compatible.program.oracle_id = compatible_id.into();
    compatible.program.faces[0].name = compatible.record.name.clone();
    compatible.program.fingerprint = HEX64_E.into();
    for ability in &mut compatible.program.abilities {
        ability.key = format!("{compatible_id}:{}", ability.ability_id);
    }
    let compatible = project_one_full(&compatible, sample_metadata(), &options);
    assert_eq!(compatible.row.status, CardStatus::Lowered, "{:?}", compatible.row.card_issue);
    let (bytes, receipt) = emit_verified_pack(vec![projected.clone(), compatible], &sample_config()).unwrap();
    let reopened = Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap();
    assert_eq!(reopened.fingerprint(), receipt.fingerprint);
    assert_eq!(receipt.cards_included, 2);
    assert!(reopened.ability(&spell_id).unwrap().costs.as_ref().unwrap().kicker.is_some());
    assert!(reopened.ability(&format!("{compatible_id}:spell:front")).unwrap().costs.as_ref().unwrap().kicker.is_some());

    let mut wrong_price = projected.metadata.clone();
    wrong_price.authored_spell_price.as_mut().unwrap().2.kicker.as_mut().unwrap().generic += 1;
    assert!(verify(card, &projected.row.findings, &wrong_price).is_err());
    let mut wrong_face = projected.row.findings.clone();
    wrong_face.iter_mut().find(|row| row.key == price_id).unwrap().face_id = Some("back".into());
    assert!(verify(card, &wrong_face, &projected.metadata).is_err());
    let mut wrong_line = projected.row.findings.clone();
    wrong_line.iter_mut().find(|row| row.key == spell_id).unwrap().line = Some(1);
    assert!(verify(card, &wrong_line, &projected.metadata).is_err());
    let mut wrong_guard = card.clone();
    let Operation::Conditional { condition, .. } = &mut wrong_guard.abilities[0].instructions[1] else {
        panic!("expected conditional draw")
    };
    *condition = EffectCondition::AnnouncedXAtLeast { minimum: 1 };
    assert!(verify(&wrong_guard, &projected.row.findings, &projected.metadata).is_err());
    let mut wrong_target = card.clone();
    wrong_target.abilities[0].targets = vec![artifacts::TargetRequirement::Creature];
    assert!(verify(&wrong_target, &projected.row.findings, &projected.metadata).is_err());
}

#[test]
fn selected_kicker_source_receipt_rejects_forged_cost_and_printed_line() {
    let id = "00000000-0000-0000-0000-000000000097";
    let key = format!("{id}:static:front:n1");
    let printed = "Kicker—Sacrifice a creature.";
    let mut input = ProjectionInput {
        record: CardRecord { oracle_id: id.into(), layout: "normal".into(), oracle_text: printed.into(), ..Default::default() },
        program: CardProgram {
            oracle_id: id.into(), faces: vec![np_lowering::lowering::input::FaceIR {
                face_id: "front".into(), oracle_text: printed.into(), ..Default::default()
            }],
            abilities: vec![np_lowering::lowering::input::AbilityIR {
                key: key.clone(), ability_id: "static:front:n1".into(), face_id: Some("front".into()),
                event: "cast.cost".into(), active_zone: "all".into(), trust_level: "trusted".into(),
                capability_dependencies: vec!["casting.additional_cost.fixed_sacrifice".into(), "casting.kicker.fixed_nonmana".into()],
                provenance: json!({"template_id":"single-fixed-nonmana-kicker-v1","source_span":{"line":1}}),
                handlers: vec![json!({"handler_id":"casting.kicker.fixed-nonmana.v1","event":"cast.cost",
                    "requires_complete_card_program":true,"schema_version":1,
                    "kicker":{"schema_version":1,"ability_id":"ab1","line_index":0,"oracle_line":printed,
                        "cost_text":"Sacrifice a creature","mana_cost":{"B":0,"C":0,"G":0,"GENERIC":0,"R":0,"U":0,"W":0},
                        "additional_costs":[{"schema_version":1,"kind":"zone_change","operation":"sacrifice_one","choice_field":"sacrifice_cards","count":1,
                            "predicate":{"colors_all":[],"colors_any":[],"controller":"$actor","exclude_ref":null,"excluded_types":[],
                            "include_phased_out":false,"keywords_all":[],"known_to_actor":true,"owner":null,"subtypes_all":[],
                            "supertypes_all":[],"tapped":null,"token":null,"types_all":["creature"],"types_any":[],"zones":["battlefield"]}}]}})],
                ..Default::default()
            }],
            ..Default::default()
        },
    };
    let (actual_key, line, price) = verified_authored_spell_price(&input, 6).unwrap();
    assert_eq!((actual_key, line), (key, 1));
    assert!(price.kicker_object.is_some() && price.objects.is_empty());
    let mut wrong_printed = input.clone();
    wrong_printed.record.oracle_text = "Kicker—Sacrifice a land.".into();
    assert!(verified_authored_spell_price(&wrong_printed, 6).is_none());
    input.program.abilities[0].handlers[0]["kicker"]["additional_costs"][0]["count"] = json!(2);
    assert!(verified_authored_spell_price(&input, 6).is_none());
}

#[test]
fn permanent_kicker_and_bargain_slots_require_the_exact_price_and_entry_witness() {
    use artifacts::recipient::{DestructionBatch, RecipientRef, RegenerationPolicy};
    use artifacts::{ControllerRelation, ObjectPredicate, TargetRequirement, TriggerEvent};
    use np_card_program::event_spec::{
        Cardinality, InterveningCondition, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming,
    };
    use np_game_types::object::Zone;

    let id = "00000000-0000-0000-0000-000000000097";
    let source_id = "static:front:n1";
    let entry_id = "trigger:front:n2";
    let instance = "front:bargain:1";
    let price_key = format!("{id}:{source_id}");
    let entry_key = format!("{id}:{entry_id}");
    let kicker_line = "Kicker {W}{W} (You may pay an additional {W}{W} as you cast this spell.)";
    let bargain_line = "Bargain (You may sacrifice an artifact, enchantment, or token as you cast this spell.)";
    for (printed, land, is_bargain) in [
        (kicker_line, true, false), (kicker_line, false, false), (bargain_line, false, true),
    ] {
        let (template, capability, handler, descriptor) = if is_bargain {
            ("printed-bargain-declaration-v1", "casting.additional_cost.bargain",
                "casting.bargain.optional-sacrifice.v1", json!({"bargain":{"instance_id":instance,"schema_version":1}}))
        } else {
            ("single-fixed-mana-kicker-v1", "casting.kicker.fixed_mana",
                "casting.kicker.fixed-mana.v1", json!({"kicker":{
                    "ability_id":"ab1","line_index":0,"oracle_line":kicker_line,"cost_text":"{W}{W}",
                    "mana_cost":{"B":0,"C":0,"G":0,"GENERIC":0,"R":0,"U":0,"W":2},"schema_version":1
                }}))
        };
        let mut raw = json!({
            "handler_id":handler,"event":"cast.cost","requires_complete_card_program":true,"schema_version":1
        });
        raw.as_object_mut().unwrap().extend(descriptor.as_object().unwrap().clone());
        let input = ProjectionInput {
            record: CardRecord {
                oracle_id: id.into(), layout: "normal".into(), oracle_text: printed.into(), ..Default::default()
            },
            program: CardProgram {
                oracle_id: id.into(), faces: vec![np_lowering::lowering::input::FaceIR {
                    face_id: "front".into(), oracle_text: printed.into(), ..Default::default()
                }],
                abilities: vec![np_lowering::lowering::input::AbilityIR {
                    key: price_key.clone(), ability_id: source_id.into(), face_id: Some("front".into()),
                    event: "cast.cost".into(), active_zone: "all".into(), trust_level: "trusted".into(),
                    handlers: vec![raw], capability_dependencies: vec![capability.into()],
                    provenance: json!({"template_id":template,"source_span":{"line":1}}),
                    ..Default::default()
                }],
                ..Default::default()
            },
        };
        let mut metadata = sample_metadata();
        metadata.authored_spell_price = verified_authored_spell_price(&input, 6);
        let price = &metadata.authored_spell_price.as_ref().unwrap().2;
        assert_eq!(price.kicker, (!is_bargain).then_some(ManaCost { generic: 0, colored: [2,0,0,0,0,0] }));
        assert_eq!(price.bargain.as_ref().map(|cost| cost.instance_id.as_str()), is_bargain.then_some(instance));
        let mut wrong_source = input.clone();
        wrong_source.record.oracle_text = "Flying".into();
        assert!(verified_authored_spell_price(&wrong_source, 6).is_none());
        let mut wrong_face = input.clone();
        wrong_face.program.abilities[0].face_id = Some("back".into());
        assert!(verified_authored_spell_price(&wrong_face, 6).is_none());
        let mut wrong_price = input;
        if is_bargain {
            wrong_price.program.abilities[0].handlers[0]["bargain"]["instance_id"] = json!("front:bargain:2");
        } else {
            wrong_price.program.abilities[0].handlers[0]["kicker"]["mana_cost"]["W"] = json!(1);
        }
        assert!(verified_authored_spell_price(&wrong_price, 6).is_none());

        let mut spell = sample_implicit_spell(id, "front");
        spell.costs = Some(price.clone());
        let mut entry = sample_implicit_spell(id, "front");
        entry.id = entry_key.clone();
        if is_bargain {
            entry.kind = AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
                source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember, limit: None,
                intervening: Some(InterveningCondition::SourceEntryDeclaredCastCost { instance_ids: vec![instance.into()] }),
                timing: Timing::Zone {
                    transition: ZoneTiming::Enter, subject: SubjectRelation::Source,
                    predicate: ObjectPredicate::default(), token: None, mana_value_at_most: None, equipped: None,
                },
            }) };
            entry.targets = vec![TargetRequirement::Object { predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield], controller: ControllerRelation::Opponent,
                types_any: vec![CardType::Creature], ..Default::default()
            } }];
            entry.instructions = vec![Operation::CreateAttachedRoleToken { token: format!("{entry_key}:token:1"), target: 0 }];
        } else {
            entry.kind = AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield };
            entry.instructions = vec![Operation::DestructionBatch { batch: DestructionBatch {
                recipients: RecipientRef::BattlefieldExpandIfKicked { predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
                    types_all: vec![if land { CardType::Land } else { CardType::Creature }],
                    exclude_source: !land, ..Default::default()
                }},
                regeneration: RegenerationPolicy::Allowed,
            }}];
        }
        let mut price_row = sample_finding(&price_key, "front", Some(1), is_bargain.then_some("bargain"), vec![]);
        price_row.ability_id = source_id.into();
        price_row.template_id = Some(template.into());
        price_row.event = "cast.cost".into();
        price_row.active_zone = "all".into();
        price_row.capabilities = vec![capability.into()];
        price_row.handler_ids = vec![handler.into()];
        let mut entry_row = sample_finding(&entry_key, "front", Some(2), Some("triggered"), vec![]);
        entry_row.ability_id = entry_id.into();
        entry_row.event = "permanent.enter.self".into();
        let card = sample_card(id, "Priced permanent", vec![CardType::Creature], false, false, vec![spell,entry], vec![]);
        let rows = [price_row, entry_row];
        assert!(build_card_slots_for_projection(&card, &rows, &metadata, 6).is_ok());
        let mut bad_price = card.clone();
        bad_price.abilities[0].costs = None;
        assert!(build_card_slots_for_projection(&bad_price, &rows, &metadata, 6).is_err());
        let mut bad_entry = card;
        bad_entry.abilities[1].kind = AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield };
        if !is_bargain {
            let [Operation::DestructionBatch { batch }] = bad_entry.abilities[1].instructions.as_mut_slice() else { unreachable!() };
            let RecipientRef::BattlefieldExpandIfKicked { predicate } = &mut batch.recipients else { unreachable!() };
            predicate.exclude_source = land;
        }
        assert!(build_card_slots_for_projection(&bad_entry, &rows, &metadata, 6).is_err());
    }
}

#[test]
fn paired_source_slots_reject_foreign_partner_and_unpaid_squad() {
    use artifacts::cost::{CostSlotId, PaidEntryCopyCostSpec, PaidEntryCopyKeyword, RepeatableAddon};
    use artifacts::instruction::CopySpecOrigin;
    use artifacts::quantity::{AmountExpr, BoundAmountRef};
    use artifacts::{AbilityKind, CostSpec, ManaCost, Operation, TargetRequirement, TriggerEvent};
    use np_card_program::event_spec::{Cardinality, SourceRoster, Subscription, Timing};

    let id = "00000000-0000-0000-0000-000000000095";
    let static_key = format!("{id}:static:front:n1");
    let trigger_key = format!("{id}:trigger:front:n1");
    let mut trigger = sample_implicit_spell(id, "front");
    trigger.id = trigger_key.clone();
    trigger.kind = AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield };
    trigger.targets = vec![TargetRequirement::Player];
    trigger.instructions = vec![Operation::SearchTargetNamedLibrary {
        slot: 0, name: "Companion Creature".into(), optional: true,
    }];
    let mut row = sample_finding(&trigger_key, "front", Some(1), Some("triggered"), vec![]);
    row.ability_id = "trigger:front:n1".into();
    row.event = "permanent.enter.self".into();
    let mut companion_row = sample_finding(&static_key, "front", Some(1), None, vec![]);
    companion_row.ability_id = "static:front:n1".into();
    companion_row.event = "game.setup".into();
    companion_row.active_zone = "all".into();
    companion_row.handler_ids = vec!["ability.static.partner-with.v1".into()];
    let mut metadata = sample_metadata();
    metadata.nonlegendary_partner = Some((static_key, 1, "Companion Creature".into()));
    let spell = sample_implicit_spell(id, "front");
    let mut card = sample_card(id, "Paired Creature", vec![CardType::Creature], false, false,
        vec![spell, trigger], vec![]);
    let rows = vec![companion_row, row.clone()];
    assert!(build_card_slots_for_projection(&card, &rows, &metadata, 6).is_ok());
    let mut wrong_partner = metadata.clone();
    wrong_partner.nonlegendary_partner.as_mut().unwrap().2 = "Another Creature".into();
    assert!(build_card_slots_for_projection(&card, &rows, &wrong_partner, 6).is_err());
    let mut wrong_line = rows;
    wrong_line[1].line = Some(2);
    assert!(build_card_slots_for_projection(&card, &wrong_line, &metadata, 6).is_err());

    let slot = CostSlotId(0);
    card.abilities[0].costs = Some(CostSpec {
        addons: vec![RepeatableAddon { slot, mana: ManaCost { generic: 1, colored: [0; 6] } }],
        paid_entry_copy: Some(PaidEntryCopyCostSpec {
            instance_id: trigger_key.clone(), keyword: PaidEntryCopyKeyword::SquadWithDiscard, slot,
        }),
        ..CostSpec::default()
    });
    let trigger = &mut card.abilities[1];
    trigger.kind = AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
        source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember, limit: None,
        intervening: None, timing: Timing::PaidEntryCopyEntry { instance_id: trigger_key },
    }) };
    trigger.targets.clear();
    trigger.instructions = vec![Operation::CreateTokenCopy {
        target: 0, amount: AmountExpr::Captured(BoundAmountRef::PaidEntryCopyCount),
        recipient: None, tapped: false, attacking: false, cleanup: None, origin: CopySpecOrigin::Source,
        copy_exception: None, temporary_keywords: vec![], keyword_duration: None,
    }];
    row.capabilities = vec!["keyword.squad.fixed_mana_and_discard".into()];
    row.native_ops = vec!["create_token_copy".into()];
    let rows = [row];
    assert!(build_card_slots_for_projection(&card, &rows, &metadata, 6).is_ok());
    card.abilities[0].costs.as_mut().unwrap().paid_entry_copy.as_mut().unwrap().keyword = PaidEntryCopyKeyword::Squad;
    assert!(build_card_slots_for_projection(&card, &rows, &metadata, 6).is_err());
}

#[test]
fn synthesized_special_mana_price_reopens_with_exact_printed_receipt() {
    use artifacts::cost::SpecialManaSymbol;
    use np_lowering::lowering::input::FaceIR;
    let id = "00000000-0000-0000-0000-000000000095";
    let input = ProjectionInput {
        record: CardRecord {
            oracle_id: id.into(), name: "Printed Hybrid Bear".into(), layout: "normal".into(),
            type_line: "Creature — Bear".into(), mana_cost: Some("{1}{B/G}{B/G}".into()),
            colors: vec!["B".into(), "G".into()], color_identity: vec!["B".into(), "G".into()],
            power: Some("2".into()), toughness: Some("2".into()), commander_legal: true,
            ..Default::default()
        },
        program: CardProgram {
            oracle_id: id.into(), trust_level: "trusted".into(), fingerprint: HEX64_A.into(),
            oracle_source_hash: HEX64_B.into(), rulings_source_hash: HEX64_C.into(),
            faces: vec![FaceIR {
                face_id: "front".into(), name: "Printed Hybrid Bear".into(),
                type_line: "Creature — Bear".into(), ..Default::default()
            }],
            ..Default::default()
        },
    };
    let projected = lower_card_record(&input.record, &input.program, 6);
    let card = projected.card.expect("checked synthesized permanent");
    let spell = card.spell_ability().unwrap();
    let price = spell.costs.as_ref().unwrap();
    let hybrid = SpecialManaSymbol::Hybrid { left: ManaColor::Black, right: ManaColor::Green };
    assert_eq!(price.extended_mana.as_ref().unwrap().symbols, [hybrid, hybrid]);
    assert_eq!(card.mana_cost.unwrap().generic, 1);
    assert_eq!(price.x_units, 0);
    let mut packed = make_entry(card.clone(), projected.findings, vec![]);
    packed.metadata.printed_special_prices =
        np_lowering::lowering::printed_mana::verified_physical_special_prices(&input.record, &input.program, 6).unwrap();
    let (bytes, _) = emit_verified_pack(vec![packed.clone()], &sample_config()).unwrap();
    Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap();
    let mut wire: Value = serde_json::from_slice(&bytes).unwrap();
    let slots = wire["source_slots"]["cards"][0]["slots"].as_array_mut().unwrap();
    let index = slots.iter().position(|slot| slot["representation"]["kind"] == "printed_special_mana").unwrap();
    slots[index]["representation"]["x_units"] = json!(1);
    let checksum = projection::canonical_json_sha256(&wire["source_slots"], "receipt_sha256").unwrap();
    wire["source_slots"]["receipt_sha256"] = json!(checksum);
    wire["fingerprint"] = json!(projection::canonical_json_sha256(&wire, "fingerprint").unwrap());
    let rejected = Catalog::from_json_for(&serde_json::to_vec(&wire).unwrap(), CapabilityProfile::CommanderReview)
        .err().expect("a rehashed changed price must still be denied");
    assert!(rejected.to_string().contains("printed mana differs"), "{rejected}");

    let mut dropped = card.clone();
    dropped.abilities[0].costs = None;
    assert!(build_card_slots_for_projection(&dropped, &packed.row.findings, &packed.metadata, 6).is_err());
    assert!(build_card_slots_for_projection(&card, &[], &sample_metadata(), 6).is_err());
    let mut corrupted = packed.metadata;
    corrupted.printed_special_prices[0].extended.symbols.pop();
    assert!(build_card_slots_for_projection(&card, &[], &corrupted, 6).is_err());
    let mut changed_face = input.program;
    changed_face.faces[0].mana_cost = Some("{1}{B/G}".into());
    assert!(lower_card_record(&input.record, &changed_face, 6).card.is_none());
}

#[test]
fn printed_x_entry_receipt_binds_printed_units_and_reopens_the_pack() {
    use artifacts::quantity::{AmountExpr, BoundAmountRef};
    use artifacts::{CostSpec, CounterKind, EntryRule};
    let id = "00000000-0000-0000-0000-000000000094";
    for (printed, units, kind, counter) in [
        ("{X}{X}", 2, CardType::Creature, CounterKind::PlusOnePlusOne),
        ("{X}{G}", 1, CardType::Enchantment, CounterKind::Charge),
        ("{X}{U}{U}", 1, CardType::Enchantment, CounterKind::Ice),
    ] {
        let input = ProjectionInput {
            record: CardRecord {
                oracle_id: id.into(),
                layout: "normal".into(),
                mana_cost: Some(printed.into()),
                ..CardRecord::default()
            },
            program: CardProgram {
                oracle_id: id.into(),
                faces: vec![np_lowering::lowering::input::FaceIR {
                    face_id: "front".into(), mana_cost: Some(printed.into()),
                    ..Default::default()
                }],
                ..CardProgram::default()
            },
        };
        let price = printed_front_x(&input, 6).unwrap();
        assert_eq!(price.2, units);
        assert!(printed_front_x(&input, 5).is_none());
        let mut bad_face = input.clone();
        bad_face.program.faces[0].mana_cost = Some("{R}".into());
        assert!(printed_front_x(&bad_face, 6).is_none());

        let mut spell = sample_implicit_spell(id, "front");
        spell.costs = Some(CostSpec { x_units: units, ..CostSpec::default() });
        let mut entry = sample_implicit_spell(id, "front");
        entry.id = format!("{id}:static:front:n1");
        entry.kind = AbilityKind::Entry { rule: EntryRule::DynamicCounters {
            counter, amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
            coefficient: 1, offset: 0,
        }};
        let mut finding = sample_finding(&entry.id, "front", Some(1), Some("entry"), vec![]);
        finding.ability_id = "static:front:n1".into();
        finding.event = "zone.change".into();
        finding.active_zone = "all".into();
        finding.template_id = Some("dynamic-self-entry-counter-v1".into());
        finding.capabilities = vec!["counter.producer.dynamic_self_entry".into()];
        finding.handler_ids = vec!["replacement.zone.dynamic-self-entry-counter.v1".into()];
        let mut card = sample_card(id, "Printed X", vec![kind], false, false, vec![spell, entry], vec![]);
        card.mana_cost = Some(price.1);
        card.colors = ManaColor::ALL[..5].iter().copied()
            .filter(|color| price.1.colored[color.index()] > 0).collect();
        card.color_identity = card.colors.clone();
        let mut projected = make_entry(card.clone(), vec![finding.clone()], vec![]);
        projected.metadata.printed_front_x = Some(price.clone());
        let (bytes, _) = emit_verified_pack(vec![projected.clone()], &sample_config()).unwrap();
        Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap();
        let verify = |candidate: &CardDefinition, row: &AbilityFinding, metadata: &ProgramMetadata| {
            build_card_slots_for_projection(candidate, std::slice::from_ref(row), metadata, 6)
        };
        let mut wrong = projected.metadata.clone();
        wrong.printed_front_x.as_mut().unwrap().2 += 1;
        assert!(verify(&card, &finding, &wrong).is_err());
        assert!(verify(&card, &finding, &sample_metadata()).is_err());
        let mut bad = finding.clone();
        bad.face_id = Some("back".into());
        assert!(verify(&card, &bad, &projected.metadata).is_err());
        let mut bad = finding.clone();
        bad.capabilities.clear();
        assert!(verify(&card, &bad, &projected.metadata).is_err());
        let mut altered = card.clone();
        altered.abilities[0].costs.as_mut().unwrap().objects.push(artifacts::cost::ObjectCost::Discard);
        assert!(verify(&altered, &finding, &projected.metadata).is_err());
        let mut altered = card.clone();
        altered.abilities[0].costs = None;
        assert!(verify(&altered, &finding, &projected.metadata).is_err());
        let mut altered = card.clone();
        altered.abilities[1].kind = AbilityKind::Entry { rule: EntryRule::Counters { counter, amount: 1 } };
        assert!(verify(&altered, &finding, &projected.metadata).is_err());
    }
}

#[test]
fn printed_x_entry_receipt_accepts_only_exact_draw_token_impulse_and_stat_consumers() {
    use artifacts::LibraryInstruction;
    use artifacts::quantity::{AmountArithmetic, AmountExpr, BoundAmountRef};
    use artifacts::{CostSpec, ManaCost, ObjectPredicate, Operation, RecipientRef, TargetRequirement, TriggerEvent};
    use np_game_types::object::Zone;

    let id = "00000000-0000-0000-0000-000000000197";
    let trigger_id = format!("{id}:trigger:front:n1");
    let mana = ManaCost { generic: 1, colored: [1, 0, 0, 0, 0, 0] };
    let x = AmountExpr::Captured(BoundAmountRef::SourceEntryX);
    let token = sample_token(id, &trigger_id);
    let predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature], ..Default::default()
    };
    let cases = [
        ("draw", "draw_amount",
            Operation::DrawAmount { amount: x.clone() },
            Operation::DrawAmount { amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX) }),
        ("create_token", "create_token_amount",
            Operation::CreateTokenAmount { token: token.id.clone(), amount: x.clone(),
                recipient: None, tapped: false, attacking: false, cleanup: None },
            Operation::CreateTokenAmount { token: token.id.clone(), amount: x.clone(),
                recipient: Some(RecipientRef::Opponents), tapped: false, attacking: false, cleanup: None }),
        ("create_token", "create_token_dynamic_p_t",
            Operation::CreateTokenDynamicPT { token: token.id.clone(), amount: AmountExpr::Fixed(1),
                power_expr: Some(x.clone()), toughness_expr: Some(x.clone()), recipient: None,
                tapped: false, attacking: false, cleanup: None },
            Operation::CreateTokenDynamicPT { token: token.id.clone(), amount: AmountExpr::Fixed(1),
                power_expr: Some(x.clone()), toughness_expr: Some(AmountExpr::Fixed(1)), recipient: None,
                tapped: false, attacking: false, cleanup: None }),
        ("fixed_impulse_access", "library",
            Operation::Library { instruction: LibraryInstruction::ExileAmountAndPermit { amount: x.clone() } },
            Operation::Library { instruction: LibraryInstruction::ExileAmountAndPermit {
                amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX) } }),
        ("modify_all_matching_permanents_until_end_of_turn", "modify_selection_dynamic",
            Operation::ModifySelectionDynamic { predicate: predicate.clone(), keywords: vec![],
                amount: AmountExpr::Adjusted { expr: Box::new(x.clone()), arithmetic: AmountArithmetic {
                    multiplier: -1, ..Default::default()
                } }},
            Operation::ModifySelectionDynamic { predicate: predicate.clone(), keywords: vec![],
                amount: AmountExpr::Adjusted { expr: Box::new(x), arithmetic: AmountArithmetic {
                    multiplier: -2, ..Default::default()
                } }}),
    ];
    let mut metadata = sample_metadata();
    metadata.printed_front_x = Some((id.into(), mana, 1));
    let mut spell = sample_implicit_spell(id, "front");
    spell.costs = Some(CostSpec { x_units: 1, ..Default::default() });
    for (source_op, native_op, operation, near_miss) in cases {
        let mut trigger = sample_implicit_spell(id, "front");
        trigger.id = trigger_id.clone();
        trigger.kind = AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield };
        assert_eq!(serde_json::to_value(&operation).unwrap()["op"], native_op);
        trigger.instructions = vec![operation];
        let mut row = sample_finding(&trigger.id, "front", Some(1), Some("triggered"), vec![]);
        row.ability_id = "trigger:front:n1".into();
        row.event = "permanent.enter.self".into();
        row.effect_ops = vec![source_op.into()];
        row.native_ops = vec![native_op.into()];
        row.capabilities = vec!["quantity_expression.source_entry_x".into()];
        let mut card = sample_card(id, "Printed X entry consumer", vec![CardType::Enchantment],
            false, false, vec![spell.clone(), trigger], vec![]);
        card.mana_cost = Some(mana);
        let verify = |candidate: &CardDefinition, finding: &AbilityFinding| {
            build_card_slots_for_projection(candidate, std::slice::from_ref(finding), &metadata, 6)
        };
        assert!(verify(&card, &row).is_ok(), "{source_op} / {native_op}");
        if source_op != "create_token" {
            let mut projected = make_entry(card.clone(), vec![row.clone()], vec![]);
            projected.metadata = metadata.clone();
            let (bytes, _) = emit_verified_pack(vec![projected], &sample_config()).unwrap();
            Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap();
        }
        let mut invalid = card.clone();
        invalid.abilities[1].targets = vec![TargetRequirement::Player];
        assert!(verify(&invalid, &row).is_err());
        card.abilities[1].instructions = vec![near_miss];
        assert!(verify(&card, &row).is_err(), "rewritten receipt digest does not authorize {native_op}");
    }
}

#[test]
fn printed_x_cohort_price_requires_both_exact_nested_token_derivatives() {
    use artifacts::quantity::AmountExpr;
    use artifacts::{CostSpec, Operation, TriggerEvent};
    use np_lowering::lowering::input::{AbilityIR, FaceIR};

    let id = "00000000-0000-0000-0000-000000000198";
    let trigger_id = format!("{id}:trigger:front:n1");
    let printed = "{X}{G}{W}";
    let x = json!({"kind":"source_entry_x_amount","schema_version":1,"coefficient":1});
    let effect = json!({"op":"create_token_batch","controller":"$controller","tokens":[
        {"name":"Halfling Token","quantity":x.clone(),"characteristics":{
            "type_line":"Token Creature — Halfling","colors":["W"],"power":"1","toughness":"1",
            "literal_token_name_version":1}},
        {"name":"Food Token","quantity":x,"characteristics":{
            "type_line":"Token Artifact — Food","literal_token_name_version":1,
            "activated_ability_profile":"two_tap_sac_gain_three_life_v1",
            "display_text":"{2}, {T}, Sacrifice this token: You gain 3 life."}}
    ]});
    let source = AbilityIR {
        key: trigger_id.clone(),
        ability_id: "trigger:front:n1".into(),
        face_id: Some("front".into()),
        event: "permanent.enter.self".into(),
        active_zone: "battlefield".into(),
        trust_level: "trusted".into(),
        provenance: json!({"face_id":"front","template_id":"entry-x-token-definition-batch-v1","source_span":{"line":1}}),
        capability_dependencies: [
            "life.change.effect", "quantity_expression.declared_effect_amount",
            "quantity_expression.source_entry_x", "token.creation.fixed_definition",
            "trigger.event.normalized_zone_change", "trigger.placement.apnap",
        ].map(str::to_owned).to_vec(),
        effects: vec![effect.clone()],
        ..AbilityIR::default()
    };
    let input = ProjectionInput {
        record: CardRecord {
            oracle_id: id.into(), name: "Entry-X cohort".into(), layout: "normal".into(),
            type_line: "Creature".into(), mana_cost: Some(printed.into()), ..Default::default()
        },
        program: CardProgram {
            oracle_id: id.into(), trust_level: "trusted".into(),
            faces: vec![FaceIR { face_id: "front".into(), type_line: "Creature".into(),
                mana_cost: Some(printed.into()), ..Default::default() }],
            abilities: vec![source.clone()], ..Default::default()
        },
    };
    let ctx = np_lowering::lowering::LoweringContext::new(&input.record, &input.program, 6)
        .with_face(&input.program.faces[0])
        .for_ability(&input.program.abilities[0]).unwrap().for_instruction(0);
    let mut derivatives = Vec::new();
    let cohort = np_lowering::lowering::instructions::counters_tokens::token_batch::lower_create_token_batch(
        &ctx, effect.as_object().unwrap(), &[], &mut derivatives,
    ).unwrap();
    assert!(matches!(&cohort, Operation::EntryXTokenCohort { body } if body.len() == 2));
    assert_eq!(derivatives.len(), 2);
    assert_eq!(serde_json::to_value(&cohort).unwrap()["op"], "entry_x_token_cohort");
    let mut spell = sample_implicit_spell(id, "front");
    let mut entry = spell.clone();
    entry.id = trigger_id.clone();
    entry.kind = AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield };
    entry.instructions = vec![cohort];
    let mut metadata = sample_metadata();
    let price = printed_front_x(&input, 6).unwrap();
    spell.costs = Some(CostSpec { x_units: price.2, ..Default::default() });
    let mut card = sample_card(id, "Entry-X cohort", vec![CardType::Creature],
        false, false, vec![spell, entry], vec![]);
    card.mana_cost = Some(price.1);
    card.colors = vec![ManaColor::White, ManaColor::Green];
    card.color_identity = card.colors.clone();
    metadata.printed_front_x = Some(price);

    let mut row = sample_finding(&trigger_id, "front", Some(1), Some("triggered"), vec![]);
    row.ability_id = source.ability_id.clone();
    row.event = source.event.clone();
    row.template_id = source.template_id().map(str::to_owned);
    row.effect_ops = source.effect_ops();
    row.native_ops = vec!["entry_x_token_cohort".into()];
    row.capabilities = source.capability_dependencies;

    let emit = |card: CardDefinition, row: AbilityFinding, derivatives: Vec<TokenDefinition>| {
        let mut projected = make_entry(card, vec![row], derivatives);
        projected.metadata = metadata.clone();
        emit_verified_pack(vec![projected], &sample_config())
    };
    let (bytes, _) = emit(card.clone(), row.clone(), derivatives.clone()).unwrap();
    Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap();

    let mut wrongly_ordered = card.clone();
    let Operation::EntryXTokenCohort { body } = &mut wrongly_ordered.abilities[1].instructions[0]
        else { panic!("missing token cohort"); };
    body.swap(0, 1);
    assert!(build_card_slots_for_projection(&wrongly_ordered, std::slice::from_ref(&row), &metadata, 6).is_err());

    let mut wrongly_priced = card.clone();
    let Operation::EntryXTokenCohort { body } = &mut wrongly_priced.abilities[1].instructions[0]
        else { panic!("missing token cohort"); };
    let Operation::CreateTokenAmount { amount, .. } = &mut body[0] else { panic!("missing token amount"); };
    *amount = AmountExpr::Fixed(1);
    assert!(build_card_slots_for_projection(&wrongly_priced, std::slice::from_ref(&row), &metadata, 6).is_err());

    let mut missing_source = row.clone();
    missing_source.capabilities.retain(|cap| cap != "token.creation.fixed_definition");
    assert!(build_card_slots_for_projection(&card, &[missing_source], &metadata, 6).is_err());
    assert!(emit(card, row, derivatives[..1].to_vec()).is_err());
}

#[test]
fn ravenous_printed_x_receipt_requires_its_linked_draw_and_plus_counters() {
    use artifacts::quantity::{AmountExpr, BoundAmountRef};
    use artifacts::{CostSpec, CounterKind, EntryRule, ManaCost, ObjectPredicate, Operation, TriggerEvent};
    use np_card_program::event_spec::{Cardinality, InterveningCondition, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming};
    use np_game_types::object::Zone;
    let id = "00000000-0000-0000-0000-000000000198";
    let mana = ManaCost { generic: 1, colored: [1, 0, 0, 0, 0, 0] };
    let mut metadata = sample_metadata();
    metadata.printed_front_x = Some((id.into(), mana, 1));
    let mut spell = sample_implicit_spell(id, "front");
    spell.costs = Some(CostSpec { x_units: 1, ..Default::default() });
    let mut entry = sample_implicit_spell(id, "front");
    entry.id = format!("{id}:static:front:n1");
    entry.kind = AbilityKind::Entry { rule: EntryRule::DynamicCounters {
        counter: CounterKind::PlusOnePlusOne,
        amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
        coefficient: 1, offset: 0,
    }};
    let mut entry_row = sample_finding(&entry.id, "front", Some(1), Some("entry"), vec![]);
    entry_row.ability_id = "static:front:n1".into();
    entry_row.event = "zone.change".into();
    entry_row.active_zone = "all".into();
    entry_row.template_id = Some("dynamic-self-entry-counter-v1".into());
    entry_row.handler_ids = vec!["replacement.zone.dynamic-self-entry-counter.v1".into()];
    entry_row.capabilities = ["counter.producer.dynamic_self_entry", "keyword.ravenous.entry_x_and_draw"]
        .into_iter().map(str::to_owned).collect();

    let mut draw = sample_implicit_spell(id, "front");
    draw.id = format!("{id}:trigger:front:n1");
    draw.kind = AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
        source: SourceRoster::Battlefield,
        timing: Timing::Zone {
            transition: ZoneTiming::Enter, subject: SubjectRelation::Source,
            predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
            token: None, mana_value_at_most: None, equipped: None,
        },
        cardinality: Cardinality::EachMember, limit: None,
        intervening: Some(InterveningCondition::RavenousEntry),
    })};
    draw.instructions = vec![Operation::Draw { amount: 1 }];
    let mut draw_row = sample_finding(&draw.id, "front", Some(1), Some("triggered"), vec![]);
    draw_row.ability_id = "trigger:front:n1".into();
    draw_row.event = "permanent.enter.self".into();
    draw_row.capabilities = vec!["keyword.ravenous.entry_x_and_draw".into()];
    draw_row.effect_ops = vec!["draw".into()];
    draw_row.native_ops = vec!["draw".into()];

    let mut card = sample_card(id, "Ravenous entry", vec![CardType::Creature], false, false,
        vec![spell, entry, draw], vec![]);
    card.mana_cost = Some(mana);
    let rows = [entry_row, draw_row];
    let build = |candidate: &CardDefinition| build_card_slots_for_projection(candidate, &rows, &metadata, 6);
    assert!(build(&card).is_ok());
    let mut projected = make_entry(card.clone(), rows.to_vec(), vec![]);
    projected.metadata = metadata.clone();
    let (bytes, _) = emit_verified_pack(vec![projected], &sample_config()).unwrap();
    Catalog::from_json_for(&bytes, CapabilityProfile::CommanderReview).unwrap();
    let mut wrong_counter = card.clone();
    let AbilityKind::Entry { rule: EntryRule::DynamicCounters { counter, .. } } =
        &mut wrong_counter.abilities[1].kind else { panic!("missing counter entry") };
    *counter = CounterKind::Charge;
    assert!(build(&wrong_counter).is_err());
    card.abilities[2].kind = AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield };
    assert!(build(&card).is_err());
}

#[test]
fn printed_x_receipt_preserves_aura_cast_target_and_multiple_entry_consumers() {
    use artifacts::quantity::{AmountExpr, BoundAmountRef};
    use artifacts::{AuraEnchant, CostSpec, CounterKind, EntryRule, ManaCost, ObjectPredicate, Operation, TargetRequirement, TriggerEvent};
    use np_game_types::object::Zone;

    let id = "00000000-0000-0000-0000-000000000096";
    let mana = ManaCost { generic: 1, colored: [0; 6] };
    let mut metadata = sample_metadata();
    metadata.printed_front_x = Some((id.into(), mana, 1));
    let mut spell = sample_implicit_spell(id, "front");
    spell.costs = Some(CostSpec { x_units: 1, ..CostSpec::default() });
    let mut trigger = sample_implicit_spell(id, "front");
    trigger.id = format!("{id}:trigger:front:n2");
    trigger.kind = AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield };
    trigger.instructions = vec![Operation::CounterEnchantedPermanentByEntryX];
    let mut trigger_row = sample_finding(&trigger.id, "front", Some(2), Some("triggered"), vec![]);
    trigger_row.ability_id = "trigger:front:n2".into();
    trigger_row.event = "permanent.enter.self".into();
    trigger_row.capabilities = vec!["quantity_expression.source_entry_x".into()];
    trigger_row.effect_ops = vec!["place_counters".into()];
    trigger_row.native_ops = vec!["counter_enchanted_permanent_by_entry_x".into()];
    let aura = AuraEnchant {
        ability: format!("{id}:static:front:n1"), player: None,
        predicate: Some(ObjectPredicate {
            zones: vec![Zone::Battlefield], types_any: vec![CardType::Artifact, CardType::Creature],
            ..ObjectPredicate::default()
        }),
    };
    spell.targets = vec![aura.target_requirement()];
    let mut aura_card = sample_card(id, "Printed X Aura", vec![CardType::Enchantment], false, false,
        vec![spell.clone(), trigger.clone()], vec![]);
    aura_card.subtypes = vec!["aura".into()];
    aura_card.mana_cost = Some(mana);
    let enchant_row = sample_finding(&aura.ability, "front", Some(1), None, vec![]);
    aura_card.aura_enchant = Some(aura);
    let rows = [enchant_row, trigger_row.clone()];
    let verify = |card: &CardDefinition, rows: &[AbilityFinding]| build_card_slots_for_projection(card, rows, &metadata, 6);
    assert!(verify(&aura_card, &rows).is_ok());
    let mut missing = aura_card.clone();
    missing.abilities[0].targets.clear();
    assert!(verify(&missing, &rows).is_err());
    aura_card.abilities[0].targets = vec![TargetRequirement::Creature];
    assert!(verify(&aura_card, &rows).is_err());

    spell.targets.clear();
    trigger.targets = vec![TargetRequirement::OpponentPlayer];
    trigger.instructions = vec![Operation::DamageAmount {
        amount: AmountExpr::Captured(BoundAmountRef::SourceEntryX), target: 0,
    }];
    trigger_row.effect_ops = vec!["damage".into()];
    trigger_row.native_ops = vec!["damage_amount".into()];
    let mut entry = sample_implicit_spell(id, "front");
    entry.id = format!("{id}:static:front:n1");
    entry.kind = AbilityKind::Entry { rule: EntryRule::DynamicCounters {
        counter: CounterKind::PlusOnePlusOne, amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
        coefficient: 1, offset: 0,
    } };
    let mut entry_row = sample_finding(&entry.id, "front", Some(1), Some("entry"), vec![]);
    entry_row.ability_id = "static:front:n1".into();
    entry_row.event = "zone.change".into();
    entry_row.active_zone = "all".into();
    entry_row.template_id = Some("dynamic-self-entry-counter-v1".into());
    entry_row.capabilities = vec!["counter.producer.dynamic_self_entry".into()];
    entry_row.handler_ids = vec!["replacement.zone.dynamic-self-entry-counter.v1".into()];
    let mut creature_card = sample_card(id, "Printed X Creature", vec![CardType::Creature], false, false,
        vec![spell, entry, trigger], vec![]);
    creature_card.mana_cost = Some(mana);
    assert!(verify(&creature_card, &[entry_row.clone(), trigger_row.clone()]).is_ok());
    let trigger_first = [trigger_row, entry_row];
    assert!(verify(&creature_card, &trigger_first).is_ok());
    creature_card.abilities[2].targets = vec![TargetRequirement::Player];
    assert!(verify(&creature_card, &trigger_first).is_err());
}

#[test]
fn token_grant_source_checks_its_shorter_clause_and_exact_trigger_siblings() {
    use np_lowering::lowering::input::{AbilityIR, FaceIR};
    use artifacts::{AbilityKind, Operation, TargetRequirement, TriggerEvent};
    let opening = "Devoid (This card has no color.)";
    let creation = "Target opponent exiles a card from their graveyard. You create a 1/1 colorless Eldrazi Scion creature token. It has \"Sacrifice this token: Add {C}.\"";
    let oracle_text = format!("{opening}\n{creation}\nDraw a card.");
    let start = opening.chars().count() + 1;
    let end = start + creation.chars().count();
    let record = CardRecord { oracle_text: oracle_text.clone(), ..Default::default() };
    let program = CardProgram { faces: vec![FaceIR { face_id: "front".into(), oracle_text: oracle_text.clone(),
        ..Default::default() }], ..Default::default() };
    let ctx = np_lowering::lowering::context::LoweringContext::new(&record, &program, 6);
    let parent = AbilityIR { provenance: json!({"source_span":{
        "line":2,"start":start,"end":oracle_text.chars().count()
    }}), ..Default::default() };
    let mut sibling = AbilityIR { provenance: json!({"source_span":{
        "line":2,"start":start,"end":end
    }}), ..Default::default() };
    assert!(sacrifice_mana_child_span(&ctx, &parent, &sibling));
    sibling.provenance["source_span"]["end"] = json!(end - 1);
    assert!(!sacrifice_mana_child_span(&ctx, &parent, &sibling));

    let mut native = sample_implicit_spell("test", "front");
    native.kind = AbilityKind::Triggered { event: TriggerEvent::SelfAttacked };
    native.instructions = vec![Operation::GainLife { amount: 1 }];
    sibling.event = "creature.attacks".into();
    sibling.event_condition = Some(json!({"field":"card","op":"eq","value":"$source.ref"}));
    sibling.effects = vec![json!({"op":"life","delta":1,"player":"$controller"})];
    assert!(exact_triggered_derivative_sibling(&sibling, &native));
    sibling.event_condition = None;
    assert!(!exact_triggered_derivative_sibling(&sibling, &native));

    native.targets = vec![TargetRequirement::AnyTarget];
    native.instructions = vec![Operation::Damage { amount: 1, target: 0 }];
    sibling.event = "creature.dies.self".into();
    sibling.target_schema = Some(json!({"categories":["player","permanent"],"count":1,
        "predicate":"damageable","zones":["player","battlefield"]}));
    sibling.effects = vec![json!({"op":"damage","amount":1,"source":"$source","target":"$target.0"})];
    assert!(exact_triggered_derivative_sibling(&sibling, &native));
    sibling.effects[0]["source"] = json!("$context.card");
    assert!(!exact_triggered_derivative_sibling(&sibling, &native));
}

#[test]
fn derivative_source_binds_flat_token_at_the_second_spell_instruction() {
    use np_lowering::lowering::input::{AbilityIR, FaceIR};
    use artifacts::quantity::{AmountArithmetic, AmountExpr, BoundAmountRef};
    use artifacts::recipient::RegenerationPolicy;

    let id = "00000000-0000-0000-0000-000000000093";
    let parent_key = format!("{id}:spell:front");
    let child_id = "trigger:front:n1:granted:token:1";
    let child_key = format!("{id}:{child_id}");
    let parent = AbilityIR {
        ability_id: "spell:front".into(), key: parent_key.clone(), face_id: Some("front".into()),
        event: "resolve".into(), active_zone: "stack".into(),
        capability_dependencies: [
            "quantity_expression.declared_effect_amount",
            "token.creation.fixed_definition",
            "token.creation.typed_ability_definition",
        ].into_iter().map(str::to_owned).collect(),
        effects: vec![
            json!({"op":"destroy_targets","cards":"$targets","announced_target_count":true,
                "maximum_targets":{"kind":"cast_x_effect_amount","coefficient":1,"schema_version":1}}),
            json!({"op":"create_token","name":"Fixture Creature Token","controller":"$controller",
                "quantity":{"kind":"cast_x_effect_amount","coefficient":2,"schema_version":2},
                "characteristics":{"type_line":"Token Creature \u{2014} Pest","colors":["G"],
                    "power":"1","toughness":"1","literal_token_name_version":1,
                    "ability_fragments":[{"kind":"granted_triggered","value":{
                        "ability_id":child_id,"semantic_key":child_key,"schema_version":1,
                        "event":"creature.dies.self","label":"When this token dies, you gain 1 life."
                    }}]}}),
        ],
        provenance: json!({"source_span":{"line":1,"start":0,"end":160}}),
        ..Default::default()
    };
    let child = AbilityIR {
        ability_id: child_id.into(), key: child_key.clone(), face_id: Some("front".into()),
        event: "creature.dies.self".into(), active_zone: "battlefield".into(),
        trust_level: "trusted".into(),
        effects: vec![json!({"op":"life","delta":1,"player":"$controller"})],
        provenance: json!({"granted_only":true,"source_span":{"line":1,"start":0,"end":160}}),
        ..Default::default()
    };
    let input = ProjectionInput {
        record: CardRecord { oracle_id: id.into(), mana_cost: Some("{X}{X}{G}".into()), ..Default::default() },
        program: CardProgram { oracle_id: id.into(), abilities: vec![parent,child],
            faces: vec![FaceIR { face_id: "front".into(), type_line: "Sorcery".into(),
                ..Default::default() }], ..Default::default() },
    };
    let parent = &input.program.abilities[0];
    let ctx = np_lowering::lowering::context::LoweringContext::new(&input.record, &input.program, 6)
        .for_ability(parent).unwrap().for_instruction(1);
    let mut tokens = Vec::new();
    let creation = np_lowering::lowering::instructions::lower_instruction_with_groups(
        &ctx, &parent.effects[1], &[], &[], &mut tokens,
    ).unwrap();
    let [token] = tokens.as_slice() else { panic!("expected one derivative") };
    assert_eq!(token.id, format!("token:{parent_key}:1"));
    assert!(token.instruction_path.is_none());
    assert!(matches!(&creation, Operation::CreateTokenAmount {
        amount: AmountExpr::Adjusted {
            expr, arithmetic: AmountArithmetic { multiplier: 2, .. },
        }, ..
    } if **expr == AmountExpr::Captured(BoundAmountRef::AnnouncedX)));
    let mut ability = sample_token_spell(id, &token.id);
    ability.instructions = vec![
        Operation::DestroyTargets { targets: vec![], regeneration: RegenerationPolicy::Allowed,
            announced_target_count: true },
        creation,
    ];
    ability.costs = Some(artifacts::CostSpec { x_units: 2, ..Default::default() });
    let card = sample_card(id, "Fixture", vec![CardType::Sorcery], false, false, vec![ability], vec![]);
    let mut projected = CardProjection {
        oracle_id: id.into(), name: "Fixture".into(), status: CardStatus::Lowered,
        card: Some(card.clone()), derivatives: tokens, findings: vec![], card_issue: None,
    };
    let proof = derivative_ability_sources(&input, &projected, 6);
    let [proof] = proof.as_slice() else { panic!("expected one exact child source") };
    assert_eq!(proof.key, child_key);
    assert_eq!(proof.parent, parent_key);
    assert_eq!(proof.line, 1);
    assert_eq!(proof.face, "front");
    assert_eq!(proof.wire_sha256,
        projection::canonical_json_sha256(&projected.derivatives[0].abilities[0], "").unwrap());

    let mut bad = input.clone();
    bad.program.abilities[1].effects[0]["delta"] = json!(2);
    assert!(derivative_ability_sources(&bad, &projected, 6).is_empty());
    bad.program.abilities[1] = input.program.abilities[1].clone();
    bad.program.abilities[1].provenance["source_span"]["line"] = json!(2);
    assert!(derivative_ability_sources(&bad, &projected, 6).is_empty());
    projected.card.as_mut().unwrap().abilities[0].instructions.swap(0, 1);
    assert!(derivative_ability_sources(&input, &projected, 6).is_empty());
}

#[test]
fn token_trigger_source_requires_exact_parent_fragment_body_and_face() {
    use np_lowering::lowering::input::AbilityIR;
    use artifacts::{CardFaceDefinition, CardLayout};
    let id = "00000000-0000-0000-0000-000000000092";
    let parent_id = format!("{id}:ability:ab2");
    let child = "trigger:Day:n2:granted:token:1";
    let source_key = format!("{id}:{child}");
    let value = json!({"schema_version":1,"ability_id":child,"semantic_key":source_key,
        "event":"creature.attacks","label":"firebending 2"});
    let parent = AbilityIR {
        key: parent_id.clone(), ability_id: "ability:ab2".into(), face_id: Some("Day".into()),
        event: "activate".into(), active_zone: "battlefield".into(),
        effects: vec![json!({"op":"create_token","characteristics":{
            "ability_fragments":[{"kind":"granted_triggered","value":value}]}})],
        provenance: json!({"template_id":"create-fixed-creature-token-v2","source_span":{"line":2}}),
        ..Default::default()
    };
    let trigger = AbilityIR {
        key: source_key.clone(), ability_id: child.into(), face_id: Some("Day".into()),
        event: "creature.attacks".into(), active_zone: "battlefield".into(),
        effects: vec![json!({"op":"mana","amount":2,"color":"R","source":"$source",
            "player":"$controller","retain_until":"end_of_combat"})],
        provenance: json!({"template_id":"fixed-keyword-firebending-event-effect-v1",
            "source_span":{"line":2},"granted_only":true}),
        ..Default::default()
    };
    let input = ProjectionInput {
        record: CardRecord { oracle_id: id.into(), ..Default::default() },
        program: CardProgram { oracle_id: id.into(), abilities: vec![trigger,parent], ..Default::default() },
    };
    let mut token = sample_token(id, &parent_id);
    token.abilities.push(np_lowering::lowering::tokens::ability_fragments::lower_token_granted_triggered(
        6, &token.id, 0, &value).unwrap());
    let mut card = sample_card(id, "Night // Day", vec![CardType::Creature], false, false,
        vec![sample_implicit_spell(id, "Night")], vec![]);
    card.layout = CardLayout::Transform;
    let mut activate = sample_tap_mana_ability(&parent_id);
    let AbilityKind::Activated { activation } = &mut activate.kind else { unreachable!() };
    activation.result = ActivationResult::Stack;
    activate.instructions = sample_token_spell(id, &token.id).instructions;
    card.secondary_face = Some(CardFaceDefinition {
        face_id: "Day".into(), name: "Day".into(), card_types: vec![CardType::Creature],
        legendary: false, basic: false, snow: false, world: false, subtypes: vec![],
        power: Some(2), toughness: Some(2), loyalty: None, defense: None,
        keywords: vec![], colors: vec![ManaColor::White], mana_cost: None,
        aura_enchant: None, saga_final_chapter: None, abilities: vec![activate],
    });
    let mut finding = sample_finding(&source_key, "Day", Some(2), Some("triggered"), vec![]);
    finding.ability_id = child.into();
    finding.event = "creature.attacks".into();
    finding.template_id = Some("fixed-keyword-firebending-event-effect-v1".into());
    finding.effect_ops.push("mana".into());
    finding.native_ops.push("add_mana".into());
    let parent_finding = sample_finding(&parent_id, "Day", Some(2), Some("activated"), vec![]);
    let mut result = CardProjection {
        oracle_id: id.into(), name: card.name.clone(), status: CardStatus::Lowered,
        card: Some(card.clone()), derivatives: vec![token], findings: vec![finding, parent_finding],
        card_issue: None,
    };
    let proof = token_trigger_source(&input, &result, 6).unwrap();
    let mut metadata = sample_metadata();
    metadata.token_trigger = Some(proof);
    assert!(build_card_slots_for_projection(&card, &result.findings, &metadata, 6).is_ok());
    assert!(build_card_slots_for_projection(&card, &result.findings, &sample_metadata(), 6).is_err());
    assert!(token_trigger_source(&input, &result, 5).is_none());
    for change in 0..4 {
        let mut altered = input.clone();
        match change {
            0 => altered.program.abilities[0].face_id = Some("Night".into()),
            1 => altered.program.abilities[0].effects[0]["amount"] = json!(4),
            2 => altered.program.abilities[1].effects[0]["characteristics"]["ability_fragments"][0]
                ["value"]["semantic_key"] = json!("foreign"),
            _ => altered.program.abilities[0].provenance["granted_only"] = json!(false),
        }
        assert!(token_trigger_source(&altered, &result, 6).is_none());
    }
    result.derivatives[0].parent_ability = format!("{id}:ability:ab1");
    assert!(token_trigger_source(&input, &result, 6).is_none());
}

#[test]
fn pack_issuance_binds_the_checked_row_and_rejects_competing_findings() {
    let id = "00000000-0000-0000-0000-000000000061";
    let key = format!("{id}:ability:ab1");
    let card = sample_card(id, "Source fixture", vec![CardType::Land], false, false,
        vec![sample_tap_mana_ability(&key)], Vec::new());
    let finding = sample_finding(&key, "front", Some(1), Some("activated"), Vec::new());
    let valid = make_entry(card, vec![finding], Vec::new());
    let emit = |rows| emit_verified_pack(rows, &sample_config());
    assert!(emit(vec![valid.clone(), valid.clone()]).is_ok());
    let mut wrong_kind = valid.clone();
    wrong_kind.row.findings[0].native_kind = Some("triggered".into());
    assert!(emit(vec![wrong_kind.clone()]).is_err());
    assert!(emit(vec![valid.clone(), wrong_kind]).is_err());
    let mut wrong_face = valid.clone();
    wrong_face.row.findings[0].face_id = Some("back".into());
    assert!(emit(vec![wrong_face]).is_err());
    let mut wrong_card = valid.clone();
    wrong_card.row.oracle_id = "00000000-0000-0000-0000-000000000062".to_owned();
    assert!(emit(vec![wrong_card]).is_err());
    let mut stale = valid;
    stale.row.definition_sha256 = Some(HEX64_F.to_owned());
    assert!(emit(vec![stale]).is_err());
}

#[test]
fn emit_verified_pack_fails_closed_on_zero_source_line_or_non_front_implicit_spell() {
    let id = "00000000-0000-0000-0000-000000000060";
    let card_bad_line = sample_card(
        id,
        "Bad Line",
        vec![CardType::Creature],
        false,
        false,
        vec![sample_implicit_spell(id, "front")],
        vec![Keyword::Flying],
    );
    let err_line = emit_verified_pack(
        vec![make_entry(
            card_bad_line,
            vec![sample_finding(
                &format!("{id}:kw:flying"),
                "front",
                Some(0),
                Some("printed_keywords"),
                vec!["flying"],
            )],
            Vec::new(),
        )],
        &sample_config(),
    )
    .expect_err("zero source_line must fail closed");
    assert!(err_line.contains("zero source_line"));

    let card_non_front = sample_card(
        id,
        "Back Face Spell",
        vec![CardType::Creature],
        false,
        false,
        vec![sample_implicit_spell(id, "back")],
        Vec::new(),
    );
    let err_face = emit_verified_pack(
        vec![make_entry(card_non_front, Vec::new(), Vec::new())],
        &sample_config(),
    )
    .expect_err("non-front implicit spell must fail closed");
    assert!(err_face.contains("unrepresented native ability"));
}
