#![cfg(feature = "native-game")]

use _np_rules_native::game::artifacts::{
    AbilityKind, ActivationResult, CapabilityProfile, Catalog, ManaOutput, Operation,
};
use ring::digest::{SHA256, digest};
use serde_json::Value;
use std::fmt::Write as _;

fn rehash(mut payload: Value) -> Vec<u8> {
    payload.as_object_mut().unwrap().remove("fingerprint");
    let data = serde_json::to_vec(&payload).unwrap();
    let mut hex = String::new();
    for byte in digest(&SHA256, &data).as_ref() {
        write!(&mut hex, "{byte:02x}").unwrap();
    }
    payload["fingerprint"] = hex.into();
    serde_json::to_vec(&payload).unwrap()
}

fn real_pack() -> Option<Vec<u8>> {
    let path = std::env::var_os("NP_NATIVE_GAME_PACK")?;
    Some(std::fs::read(path).expect("read the exported native pack"))
}

fn real_v4_primary() -> Option<Vec<u8>> {
    std::env::var_os("NP_NATIVE_GAME_PACK_V4_PRIMARY")
        .map(|path| std::fs::read(path).expect("read the exact primary V4 pack"))
}

fn refresh_source_slots(payload: &mut Value) {
    let slots = payload["source_slots"].as_object_mut().unwrap();
    slots.remove("receipt_sha256");
    let data = serde_json::to_vec(&*slots).unwrap();
    let mut hex = String::new();
    for byte in digest(&SHA256, &data).as_ref() {
        write!(&mut hex, "{byte:02x}").unwrap();
    }
    slots.insert("receipt_sha256".into(), hex.into());
}

#[test]
fn v4_primary_and_complete_witness_superset_keep_closed_definitions_and_decks() {
    let Some(primary_bytes) = real_v4_primary() else {
        return;
    };
    let superset_bytes =
        std::fs::read(std::env::var_os("NP_NATIVE_GAME_PACK_V4").expect("V4 witness superset"))
            .expect("read the V4 witness superset");
    let primary = Catalog::from_json_for(&primary_bytes, CapabilityProfile::CommanderReview)
        .expect("exact primary review admission");
    let superset = Catalog::from_json_for(&superset_bytes, CapabilityProfile::CommanderReview)
        .expect("exact complete witness superset review admission");
    assert_eq!(primary.schema_version(), 4);
    assert_eq!(superset.schema_version(), 4);
    assert_eq!(primary.cards().filter(|card| !card.token).count(), 119);
    assert_eq!(superset.cards().filter(|card| !card.token).count(), 126);
    assert_eq!(primary.decks().len(), 2);
    assert_eq!(
        serde_json::to_value(primary.decks()).unwrap(),
        serde_json::to_value(superset.decks()).unwrap()
    );
    for card in primary.cards() {
        let counterpart = superset
            .card(&card.id)
            .expect("superset must retain original definition");
        assert_eq!(
            serde_json::to_value(card).unwrap(),
            serde_json::to_value(counterpart).unwrap(),
            "{}",
            card.id
        );
    }
    let primary_wire: Value = serde_json::from_slice(&primary_bytes).unwrap();
    let superset_wire: Value = serde_json::from_slice(&superset_bytes).unwrap();
    for row in primary_wire["source_slots"]["cards"].as_array().unwrap() {
        assert!(
            superset_wire["source_slots"]["cards"]
                .as_array()
                .unwrap()
                .contains(row)
        );
    }
    assert!(Catalog::from_json_for(&primary_bytes, CapabilityProfile::Traditional).is_err());
}

#[test]
fn v4_receipt_rejects_missing_or_added_source_slots_and_changed_linked_price() {
    let Some(bytes) = real_v4_primary() else {
        return;
    };
    let original: Value = serde_json::from_slice(&bytes).unwrap();
    let bears = original["cards"]
        .as_array()
        .unwrap()
        .iter()
        .find(|card| card["name"] == "Grizzly Bears")
        .unwrap();
    let land = original["cards"]
        .as_array()
        .unwrap()
        .iter()
        .find(|card| card["name"] == "Mountain")
        .unwrap();
    let original_slots = original["source_slots"]["cards"].as_array().unwrap();
    let bears_slots = original_slots
        .iter()
        .find(|row| row["oracle_id"] == bears["id"])
        .unwrap();
    assert!(bears_slots["slots"].as_array().unwrap().is_empty());
    assert_eq!(bears_slots["implicit_permanent_spell"], true);
    let land_cell = original_slots
        .iter()
        .position(|row| row["oracle_id"] == land["id"])
        .unwrap();
    assert_eq!(
        original_slots[land_cell]["slots"].as_array().unwrap().len(),
        1
    );

    let mut missing = original.clone();
    missing["source_slots"]["cards"][land_cell]["slots"] = serde_json::json!([]);
    refresh_source_slots(&mut missing);
    assert!(
        Catalog::from_json(&rehash(missing))
            .unwrap_err()
            .to_string()
            .contains("exact native abilities")
    );

    let mut extra = original.clone();
    let mut unsupported = original_slots[land_cell]["slots"][0].clone();
    unsupported["key"] =
        format!("{}:intrinsic:counterexample", land["id"].as_str().unwrap()).into();
    extra["source_slots"]["cards"][land_cell]["slots"]
        .as_array_mut()
        .unwrap()
        .push(unsupported);
    refresh_source_slots(&mut extra);
    assert!(
        Catalog::from_json(&rehash(extra))
            .unwrap_err()
            .to_string()
            .contains("exact native ability")
    );

    let mut altered = original;
    let spell = altered["cards"]
        .as_array_mut()
        .unwrap()
        .iter_mut()
        .find(|card| card["name"] == "Into the Roil")
        .unwrap();
    let ability = spell["abilities"]
        .as_array_mut()
        .unwrap()
        .iter_mut()
        .find(|ability| ability["costs"]["kicker"].is_object())
        .unwrap();
    ability["costs"].as_object_mut().unwrap().remove("kicker");
    assert!(
        Catalog::from_json(&rehash(altered))
            .unwrap_err()
            .to_string()
            .contains("source slot")
    );
}

#[test]
fn emitted_real_v2_pack_resolves_typed_deck_and_ability_ids() {
    let Some(bytes) = real_pack() else { return };
    let catalog = Catalog::from_json(&bytes).expect("load the exact exported pack");
    assert_eq!(catalog.provenance().profile, "commander_review");
    let mountain = catalog
        .card("a3fb7228-e76b-4e96-a40e-20b5fed75685")
        .unwrap();
    assert_eq!(catalog.schema_version(), 1);
    let AbilityKind::Activated { activation } = &mountain.abilities[0].kind else {
        panic!("V1 intrinsic land mana must normalize to the shared activation form");
    };
    assert_eq!(
        activation.result,
        ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 1, 0, 0]))
    );
    let bolt = catalog
        .card("4457ed35-7c10-48c8-9776-456485fdf070")
        .unwrap();
    let spell = bolt.spell_ability().unwrap();
    assert_eq!(
        catalog.ability(&spell.id).unwrap().instructions,
        [Operation::Damage {
            amount: 3,
            target: 0
        }]
    );
    for deck in catalog.decks() {
        let library = deck
            .main
            .iter()
            .flat_map(|row| std::iter::repeat_n(row.card.clone(), usize::from(row.quantity)))
            .collect::<Vec<_>>();
        assert_eq!(library.len(), 99);
        assert!(
            catalog
                .validate_deck(std::slice::from_ref(&deck.commander), &library)
                .is_ok()
        );
    }
    assert!(catalog.decks().len() >= 2);
}

#[test]
fn digest_and_independently_rehashed_unsupported_mana_are_denied() {
    let Some(bytes) = real_pack() else { return };
    let mut payload: Value = serde_json::from_slice(&bytes).unwrap();
    let elves = payload["cards"]
        .as_array_mut()
        .unwrap()
        .iter_mut()
        .find(|row| row["id"] == "68954295-54e3-4303-a6bc-fc4547a4e3a3")
        .unwrap();
    let abilities = elves["abilities"].as_array_mut().unwrap();
    let mut duplicate = abilities
        .iter()
        .find(|ability| ability["kind"]["kind"] == "mana")
        .unwrap()
        .clone();
    duplicate["id"] = "68954295-54e3-4303-a6bc-fc4547a4e3a3:test:second-mana".into();
    duplicate["kind"]["output"] = "blue".into();
    abilities.push(duplicate);
    let invalid_digest = Catalog::from_json(&serde_json::to_vec(&payload).unwrap()).unwrap_err();
    assert!(invalid_digest.to_string().contains("fingerprint mismatch"));

    let invalid_shape = Catalog::from_json(&rehash(payload)).unwrap_err();
    assert!(
        invalid_shape
            .to_string()
            .contains("multiple historical mana activations")
    );
}

#[test]
fn real_v2_pack_contains_authorized_parent_bound_token_and_native_mana_bundle() {
    let Some(path) = std::env::var_os("NP_NATIVE_GAME_PACK_V2") else {
        return;
    };
    let catalog = Catalog::from_json(&std::fs::read(path).unwrap()).expect("load V2 mechanic pack");
    assert_eq!(catalog.schema_version(), 2);
    let talrand = catalog
        .cards()
        .find(|card| card.name == "Talrand, Sky Summoner")
        .unwrap();
    let token_key = talrand
        .abilities
        .iter()
        .flat_map(|ability| &ability.instructions)
        .find_map(|instruction| match instruction {
            Operation::CreateToken {
                token,
                count: 1,
                recipient: None,
                ..
            } => Some(token),
            _ => None,
        })
        .expect("real Talrand produces a derivative");
    let token = catalog
        .token(token_key)
        .expect("derived token is linked and indexed");
    assert_eq!(token.name, "Drake Token");
    assert!(token.token);
    assert!(catalog.validate_deck(&[token.id.clone()], &[]).is_err());
    let sol_ring = catalog
        .cards()
        .find(|card| card.name == "Sol Ring")
        .unwrap();
    assert!(sol_ring.abilities.iter().any(|ability| matches!(&ability.kind,
        AbilityKind::Activated { activation } if activation.result == ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 0, 2]))
    )));
}

#[test]
fn rehashed_pack_cannot_remove_or_reassign_a_required_derivative_definition() {
    let Some(path) = std::env::var_os("NP_NATIVE_GAME_PACK_V2") else {
        return;
    };
    let data = std::fs::read(path).unwrap();
    let good: Value = serde_json::from_slice(&data).unwrap();
    let mut missing = good.clone();
    missing["token_definitions"]
        .as_array_mut()
        .unwrap()
        .pop()
        .unwrap();
    let error = Catalog::from_json(&rehash(missing)).unwrap_err();
    assert!(error.to_string().contains("derivative closure missing"));

    let mut foreign = good;
    foreign["token_definitions"][0]["parent_ability"] = "foreign:ability".into();
    let error = Catalog::from_json(&rehash(foreign)).unwrap_err();
    assert!(error.to_string().contains("derivative definition"));
}

#[test]
fn diagnostics_reports_all_bad_abilities_while_strict_admission_fails_closed() {
    let Some(path) = std::env::var_os("NP_NATIVE_GAME_PACK_V2") else {
        return;
    };
    let mut payload: Value = serde_json::from_slice(&std::fs::read(path).unwrap()).unwrap();
    let bad_cards = [
        "4457ed35-7c10-48c8-9776-456485fdf070",
        "5748ebf1-24e3-499d-ab7c-c2cebd462a24",
    ];
    for id in bad_cards {
        let card = payload["cards"]
            .as_array_mut()
            .unwrap()
            .iter_mut()
            .find(|card| card["id"] == id)
            .unwrap();
        card["abilities"][0]["instructions"][0]["target"] = 1.into();
    }
    let invalid = rehash(payload);
    let report =
        Catalog::diagnose_json(&invalid).expect("valid envelope with unsupported operands");
    assert_eq!(report.issues.len(), 2);
    for id in bad_cards {
        assert!(report.issues.iter().any(|issue| {
            issue.card.as_deref() == Some(id)
                && issue.ability.is_some()
                && issue.detail.contains("missing target slot 1")
        }));
    }
    assert!(Catalog::from_json(&invalid).is_err());

    let path = std::env::temp_dir().join(format!(
        "np-pack-admission-{}-{}.json",
        std::process::id(),
        std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .unwrap()
            .as_nanos(),
    ));
    let mut file = std::fs::File::create_new(&path).unwrap();
    std::io::Write::write_all(&mut file, &invalid).unwrap();
    drop(file);
    let cli = std::process::Command::new(env!("CARGO_BIN_EXE_np_native"))
        .args(["check-pack", "--artifact"])
        .arg(&path)
        .args(["--review-profile", "commander_review"])
        .output();
    std::fs::remove_file(path).unwrap();

    let cli = cli.unwrap();
    assert_eq!(cli.status.code(), Some(3));
    let mut reply: Value = serde_json::from_slice(&cli.stdout).unwrap();
    let reply_fields = reply.as_object_mut().unwrap();
    assert_eq!(reply_fields.remove("status").unwrap(), "pack_issues");
    assert_eq!(reply_fields.remove("profile").unwrap(), "commander_review");
    assert_eq!(reply, serde_json::to_value(report).unwrap());
}

#[test]
fn development_v2_pack_checks_all_native_shapes_at_admission() {
    let Some(path) = std::env::var_os("NP_NATIVE_DEVELOPMENT_PACK_V2") else {
        return;
    };
    let bytes = std::fs::read(path).expect("read the exact frozen development pack");
    let report = Catalog::diagnose_json(&bytes)
        .expect("verify development pack and its complete derivative closure");
    println!("{}", serde_json::to_string(&report).unwrap());
    assert!(
        report.issues.is_empty(),
        "{} native admission issues",
        report.issues.len()
    );
    assert!(Catalog::from_json(&bytes).is_ok());

    // The admitted source frame is the mechanically bound self-entry occurrence.
    // An otherwise valid cast subscription cannot silently substitute for it.
    let mut changed: Value = serde_json::from_slice(&bytes).unwrap();
    let flametongue = changed["cards"]
        .as_array_mut()
        .unwrap()
        .iter_mut()
        .find(|card| card["id"] == "b215196a-3716-451f-bdbd-d16c05ace5b4")
        .unwrap();
    let trigger = flametongue["abilities"]
        .as_array_mut()
        .unwrap()
        .iter_mut()
        .find(|ability| ability["kind"]["kind"] == "triggered")
        .unwrap();
    trigger["kind"]["event"] = serde_json::json!({
        "spell_cast": {"predicate": {"zones": ["stack"], "controller": "context_controller", "types_any": ["instant"]}}
    });
    let invalid = rehash(changed);
    let report = Catalog::diagnose_json(&invalid).expect("valid near-neighbor envelope");
    assert!(report.issues.iter().any(|issue| {
        issue.card.as_deref() == Some("b215196a-3716-451f-bdbd-d16c05ace5b4")
            && issue.capability.as_deref() == Some("damage.nonspell_source")
    }));
    assert!(Catalog::from_json(&invalid).is_err());
}

#[test]
fn v3_profile_proof_binds_each_compiled_catalog_to_the_expected_profile() {
    for (variable, profile) in [
        (
            "NP_NATIVE_TRADITIONAL_PACK_V3",
            CapabilityProfile::Traditional,
        ),
        (
            "NP_NATIVE_COMMANDER_DUEL_PACK_V3",
            CapabilityProfile::CommanderDuel,
        ),
        ("NP_NATIVE_GAME_PACK_V3", CapabilityProfile::CommanderReview),
    ] {
        let Some(path) = std::env::var_os(variable) else {
            continue;
        };
        let bytes = std::fs::read(path).unwrap();
        let catalog =
            Catalog::from_json_for(&bytes, profile).expect("actual compiled profile proof");
        assert_eq!(catalog.schema_version(), 3);
        assert_eq!(catalog.profile(), profile);
        assert!(
            catalog
                .card("837182db-1bf3-4a2c-bd01-1af9d9873561")
                .is_some()
        );
        let wrong = if profile == CapabilityProfile::CommanderReview {
            CapabilityProfile::CommanderDuel
        } else {
            CapabilityProfile::CommanderReview
        };
        let error = Catalog::from_json_for(&bytes, wrong).unwrap_err();
        assert!(error.to_string().contains("Expected capability profile"));
        let mut altered: Value = serde_json::from_slice(&bytes).unwrap();
        altered["provenance"]["profile"] = wrong.name().into();
        let error = Catalog::from_json_for(&rehash(altered), wrong).unwrap_err();
        assert!(
            error
                .to_string()
                .contains("CardProgram proof does not bind")
        );
    }
}

mod v6_artifacts_tests {
    use _np_rules_native::game::artifacts::action_targets::{TargetCount, TargetGroupId};
    use _np_rules_native::game::artifacts::activation_requirements::{
        ActivationPriceOption, ActivationUseLimit, AttachmentActivation, PriceOptionId,
        SourceCounterCost,
    };
    use _np_rules_native::game::artifacts::attachment::PlayerEnchant;
    use _np_rules_native::game::artifacts::entry::IntrinsicCounterType;
    use _np_rules_native::game::artifacts::object_predicate::KindredTypeFilter;
    use _np_rules_native::game::artifacts::{
        AbilityDefinition, AbilityKind, ActivationAccess, ActivationCost, ActivationRequirements,
        ActivationResult, ActivationSpec, ActivationTiming, AuraEnchant, CapabilityProfile,
        CardDefinition, CardProvenance, CardType, Catalog, ControllerRelation, CounterKind,
        EntryRule, LibraryInstruction, ManaColor, ManaColorDomain, ManaCost, ManaOutput,
        ObjectPredicate, Operation, TargetGroup, TargetRequirement, TokenDefinition,
    };
    use _np_rules_native::game::state::Zone;
    use ring::digest::{SHA256, digest};
    use serde_json::{Value, json};
    use std::fmt::Write as _;

    fn pin64() -> String {
        "a".repeat(64)
    }

    fn uuid(n: u32) -> String {
        format!("60000000-0000-4000-8000-{n:012x}")
    }

    fn write_canonical(value: &Value, out: &mut Vec<u8>) {
        match value {
            Value::Object(map) => {
                out.push(b'{');
                let mut fields: Vec<_> = map.iter().collect();
                fields.sort_unstable_by(|(l, _), (r, _)| l.cmp(r));
                for (i, (k, v)) in fields.into_iter().enumerate() {
                    if i != 0 {
                        out.push(b',');
                    }
                    serde_json::to_writer(&mut *out, k).unwrap();
                    out.push(b':');
                    write_canonical(v, out);
                }
                out.push(b'}');
            }
            Value::Array(items) => {
                out.push(b'[');
                for (i, v) in items.iter().enumerate() {
                    if i != 0 {
                        out.push(b',');
                    }
                    write_canonical(v, out);
                }
                out.push(b']');
            }
            _ => serde_json::to_writer(out, value).unwrap(),
        }
    }

    fn sha256_canonical(value: &Value, omit: Option<&str>) -> String {
        let mut owned = value.clone();
        if let Some(field) = omit {
            owned.as_object_mut().unwrap().remove(field);
        }
        let mut bytes = Vec::new();
        write_canonical(&owned, &mut bytes);
        let mut hex = String::with_capacity(64);
        for byte in digest(&SHA256, &bytes).as_ref() {
            write!(&mut hex, "{byte:02x}").unwrap();
        }
        hex
    }

    fn zero_mana() -> ManaCost {
        ManaCost {
            generic: 0,
            colored: [0; 6],
        }
    }

    fn generic_mana(generic: u16) -> ManaCost {
        ManaCost {
            generic,
            colored: [0; 6],
        }
    }

    fn source_pin() -> CardProvenance {
        let p = pin64();
        CardProvenance {
            oracle_source_hash: p.clone(),
            rulings_source_hash: p.clone(),
            card_program_fingerprint: p,
            commander_legal: true,
        }
    }

    fn ordinary_equip_predicate() -> ObjectPredicate {
        ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            types_all: vec![CardType::Creature],
            ..ObjectPredicate::default()
        }
    }

    fn is_ordinary_equip(ability: &AbilityDefinition) -> bool {
        matches!(&ability.kind, AbilityKind::Activated { activation }
            if activation.timing == ActivationTiming::Sorcery
                && activation.access == ActivationAccess::BattlefieldController
                && activation.result == ActivationResult::Stack
                && !activation.cost.tap_source
                && !activation.cost.sacrifice_source
                && activation.requirements.is_empty()
                && activation.spend_restriction.is_none())
            && ability.targets
                == [TargetRequirement::Object {
                    predicate: ordinary_equip_predicate(),
                }]
            && matches!(
                ability.instructions.as_slice(),
                [Operation::AttachSource { target: 0 }]
            )
    }

    fn op_has_scry(op: &Operation) -> bool {
        match op {
            Operation::Library {
                instruction: LibraryInstruction::Scry { count },
            } => *count > 0,
            Operation::Sequence { body } => body.iter().any(op_has_scry),
            Operation::Conditional {
                then_body,
                else_body,
                ..
            } => then_body.iter().any(op_has_scry) || else_body.iter().any(op_has_scry),
            Operation::OptionalControlled { optional } => optional.body.iter().any(op_has_scry),
            _ => false,
        }
    }

    fn ability_has_scry(ability: &AbilityDefinition) -> bool {
        ability.instructions.iter().any(op_has_scry)
            || ability
                .modes
                .iter()
                .any(|mode| mode.instructions.iter().any(op_has_scry))
    }

    fn build_pack_value(
        schema_version: u16,
        cards: &[CardDefinition],
        tokens: &[TokenDefinition],
    ) -> Value {
        let mut signed_tokens: Vec<Value> = Vec::with_capacity(tokens.len());
        for token in tokens {
            let mut val = serde_json::to_value(token).unwrap();
            if token.definition_sha256.is_empty() {
                val["definition_sha256"] = sha256_canonical(&val, Some("definition_sha256")).into();
            }
            signed_tokens.push(val);
        }
        let raw_cards: Vec<Value> = cards
            .iter()
            .map(|c| serde_json::to_value(c).unwrap())
            .collect();
        let profile = "commander_review";
        let programs: Vec<(&str, &str)> = cards
            .iter()
            .map(|c| (c.id.as_str(), c.source.card_program_fingerprint.as_str()))
            .collect();
        let card_programs_sha256 =
            sha256_canonical(&json!({ "profile": profile, "programs": programs }), None);
        let p = pin64();
        let mut pack = json!({
            "schema_version": schema_version,
            "provenance": {
                "source_revision": "0".repeat(40),
                "compiler_version": "oracle-ir-v6-test",
                "card_program_schema_version": 2,
                "profile": profile,
                "rules_source_sha256": p,
                "oracle_source_sha256": p,
                "rulings_source_sha256": p,
                "capability_registry_fingerprint": p,
                "capability_evidence_fingerprint": p,
                "authoring_inputs_sha256": p,
                "producer_extension_sha256": p,
                "profile_receipt": {
                    "profile": profile,
                    "card_programs_sha256": card_programs_sha256,
                },
            },
            "cards": raw_cards,
            "decks": [],
            "token_definitions": signed_tokens,
        });
        if schema_version >= 4 {
            let mut card_slots = Vec::with_capacity(cards.len());
            for (card, raw_card) in cards.iter().zip(pack["cards"].as_array().unwrap()) {
                let raw_abilities = raw_card["abilities"].as_array().unwrap();
                let mut slots = Vec::new();
                for (ability, raw_ability) in card.abilities.iter().zip(raw_abilities) {
                    let cycling = matches!(
                        &ability.kind,
                        AbilityKind::Activated { activation }
                            if activation.access == ActivationAccess::CyclingHand
                    );
                    slots.push(json!({
                        "key": ability.id,
                        "face_id": "front",
                        "source_line": 1,
                        "representation": {
                            "kind": "ability",
                            "keywords": [],
                            "equip": false,
                            "scry": ability_has_scry(ability),
                            "cycling": cycling,
                            "wire_sha256": sha256_canonical(raw_ability, None),
                        },
                    }));
                }
                let has_equip = card.abilities.iter().any(is_ordinary_equip);
                if !card.keywords.is_empty() || has_equip {
                    slots.push(json!({
                        "key": format!("{}:printed:front", card.id),
                        "face_id": "front",
                        "source_line": 1,
                        "representation": {
                            "kind": "printed_keywords",
                            "keywords": card.keywords,
                            "equip": has_equip,
                        },
                    }));
                }
                if let Some(enchant) = &card.aura_enchant {
                    slots.push(json!({
                        "key": enchant.ability,
                        "face_id": "front",
                        "source_line": 1,
                        "representation": { "kind": "aura_enchant" },
                    }));
                }
                if let Some(kicker_ab) = card
                    .abilities
                    .iter()
                    .find(|a| a.costs.as_ref().is_some_and(|c| c.kicker.is_some()))
                {
                    slots.push(json!({
                        "key": format!("{}:cast_cost:kicker", card.id),
                        "face_id": "front",
                        "source_line": 1,
                        "representation": {
                            "kind": "cast_cost",
                            "ability": kicker_ab.id,
                            "price": kicker_ab.costs.as_ref().unwrap().kicker.unwrap(),
                        },
                    }));
                }
                card_slots.push(json!({
                    "oracle_id": card.id,
                    "card_program_fingerprint": card.source.card_program_fingerprint,
                    "stock_preflight_program_fingerprint": p,
                    "implicit_permanent_spell": false,
                    "slots": slots,
                }));
            }
            let mut receipt = json!({
                "schema_version": 1,
                "stock_preflight_schema_version": 3,
                "profile": profile,
                "cards": card_slots,
            });
            receipt["receipt_sha256"] = sha256_canonical(&receipt, None).into();
            pack["source_slots"] = receipt;
        }
        pack["fingerprint"] = sha256_canonical(&pack, None).into();
        pack
    }

    fn build_pack_bytes(
        schema_version: u16,
        cards: &[CardDefinition],
        tokens: &[TokenDefinition],
    ) -> Vec<u8> {
        serde_json::to_vec(&build_pack_value(schema_version, cards, tokens)).unwrap()
    }

    fn spell_ability(
        id: &str,
        targets: Vec<TargetRequirement>,
        instructions: Vec<Operation>,
    ) -> AbilityDefinition {
        AbilityDefinition {
            id: id.into(),
            kind: AbilityKind::Spell,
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

    fn base_card(id: String, name: &str, card_types: Vec<CardType>) -> CardDefinition {
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id,
            name: name.into(),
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
            mana_cost: Some(generic_mana(2)),
            aura_enchant: None,
            abilities: Vec::new(),
            source: source_pin(),
            saga_final_chapter: None,
        }
    }

    fn mana_ability(id: String, color: ManaColor) -> AbilityDefinition {
        let mut bundle = [0u32; 6];
        bundle[color.index()] = 1;
        AbilityDefinition {
            id,
            kind: AbilityKind::Activated {
                activation: ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Priority,
                    cost: ActivationCost {
                        mana: zero_mana(),
                        tap_source: true,
                        untap_source: false,
                        sacrifice_source: false,
                        exile_source: false,
                        discard_source: false,
                        life_payment: 0,
                        loyalty_delta: None,
                        crew_power: None,
                        energy_payment: 0,
                        selected_cost: None,
                        station: None,
                    },
                    result: ActivationResult::Mana(ManaOutput::FixedBundle(bundle)),
                    spend_restriction: None,
                    requirements: ActivationRequirements::default(),
                },
            },
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        }
    }

    fn any_color_mana_result() -> ActivationResult {
        ActivationResult::Mana(ManaOutput::OneFrom(ManaColorDomain::FixedColors(vec![
            ManaColor::White,
            ManaColor::Blue,
            ManaColor::Black,
            ManaColor::Red,
            ManaColor::Green,
        ])))
    }

    fn predefined_token(
        parent_card: &str,
        parent_ability: &str,
        name: &str,
        subtype: &str,
        suffix: &str,
        timing: ActivationTiming,
        generic: u16,
        tap_source: bool,
        targets: Vec<TargetRequirement>,
        instructions: Vec<Operation>,
        result: ActivationResult,
    ) -> TokenDefinition {
        let id = format!("token:{parent_ability}:0");
        let ability_id = format!("{id}:{suffix}");
        TokenDefinition {
            id,
            parent_card: parent_card.into(),
            parent_ability: parent_ability.into(),
            instruction_path: None,
            definition_sha256: String::new(),
            name: name.into(),
            card_types: vec![CardType::Artifact],
            subtypes: vec![subtype.into()],
            colors: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            abilities: vec![AbilityDefinition {
                id: ability_id,
                kind: AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing,
                        cost: ActivationCost {
                            mana: generic_mana(generic),
                            tap_source,
                            untap_source: false,
                            sacrifice_source: true,
                            exile_source: false,
                            discard_source: false,
                            life_payment: 0,
                            loyalty_delta: None,
                            crew_power: None,
                            energy_payment: 0,
                            selected_cost: None,
                            station: None,
                        },
                        result,
                        spend_restriction: None,
                        requirements: ActivationRequirements::default(),
                    },
                },
                targets,
                instructions,
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }],
            legendary: false,
        }
    }

    #[test]
    fn v6_card_definition_and_token_definition_serde_roundtrip() {
        let id = uuid(1);
        let spell_id = format!("{id}:spell:front");
        let mut world = base_card(id.clone(), "World Witness", vec![CardType::Enchantment]);
        world.world = true;
        world
            .abilities
            .push(spell_ability(&spell_id, vec![], vec![]));
        let roundtrip: CardDefinition =
            serde_json::from_slice(&serde_json::to_vec(&world).unwrap()).unwrap();
        assert!(roundtrip.world);
        assert!(!roundtrip.snow);
        assert_eq!(roundtrip.id, world.id);
        assert_eq!(roundtrip.name, world.name);

        let mut maker = base_card(uuid(2), "Token Maker", vec![CardType::Sorcery]);
        let maker_spell = format!("{}:spell:front", maker.id);
        maker.abilities.push(spell_ability(
            &maker_spell,
            vec![],
            vec![Operation::CreateToken {
                token: format!("token:{maker_spell}:0"),
                count: 1,
                recipient: None,
                tapped: false,
                attacking: false,
                cleanup: None,
            }],
        ));
        let token = predefined_token(
            &maker.id,
            &maker_spell,
            "Treasure Token",
            "treasure",
            "mana:0",
            ActivationTiming::Priority,
            0,
            true,
            vec![],
            vec![],
            any_color_mana_result(),
        );
        let token_rt: TokenDefinition =
            serde_json::from_slice(&serde_json::to_vec(&token).unwrap()).unwrap();
        assert_eq!(token_rt, token);

        let bytes = build_pack_bytes(6, &[world, maker], &[token]);
        let catalog = Catalog::from_json(&bytes).expect("valid v6 pack loads");
        assert_eq!(catalog.schema_version(), 6);
        assert_eq!(catalog.profile(), CapabilityProfile::CommanderReview);
        assert!(catalog.card(&id).unwrap().world);
        let loaded_token = catalog
            .token(&format!("token:{maker_spell}:0"))
            .expect("materialized treasure token");
        assert!(loaded_token.token);
        assert_eq!(loaded_token.subtypes, vec!["treasure"]);
        assert!(
            catalog
                .card_for_ability(&format!("token:{maker_spell}:0:mana:0"))
                .is_some()
        );
    }

    #[test]
    fn v6_planeswalker_battle_saga_snow_world_and_kindred_filter_contracts() {
        let mut pw = base_card(uuid(10), "PW Witness", vec![CardType::Planeswalker]);
        pw.legendary = true;
        pw.abilities = vec![
            spell_ability(&format!("{}:spell:front", pw.id), vec![], vec![]),
            AbilityDefinition {
                id: format!("{}:entry:loyalty", pw.id),
                kind: AbilityKind::Entry {
                    rule: EntryRule::IntrinsicCounter {
                        counter: CounterKind::Loyalty,
                        amount: 3,
                        required_type: Some(IntrinsicCounterType::Planeswalker),
                    },
                },
                targets: Vec::new(),
                instructions: Vec::new(),
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            },
            AbilityDefinition {
                id: format!("{}:loyalty:0", pw.id),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Sorcery,
                        cost: ActivationCost {
                            mana: zero_mana(),
                            tap_source: false,
                            untap_source: false,
                            sacrifice_source: false,
                            exile_source: false,
                            discard_source: false,
                            life_payment: 0,
                            loyalty_delta: Some(1),
                            crew_power: None,
                            energy_payment: 0,
                            selected_cost: None,
                            station: None,
                        },
                        result: ActivationResult::Stack,
                        spend_restriction: None,
                        requirements: ActivationRequirements::default(),
                    },
                },
                targets: Vec::new(),
                instructions: vec![Operation::Draw { amount: 1 }],
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            },
        ];

        let mut battle = base_card(uuid(11), "Battle Witness", vec![CardType::Battle]);
        battle.abilities = vec![
            spell_ability(&format!("{}:spell:front", battle.id), vec![], vec![]),
            AbilityDefinition {
                id: format!("{}:entry:defense", battle.id),
                kind: AbilityKind::Entry {
                    rule: EntryRule::IntrinsicCounter {
                        counter: CounterKind::Defense,
                        amount: 4,
                        required_type: Some(IntrinsicCounterType::Battle),
                    },
                },
                targets: Vec::new(),
                instructions: Vec::new(),
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            },
        ];

        let mut saga_land = base_card(
            uuid(12),
            "Saga Land Witness",
            vec![CardType::Enchantment, CardType::Land],
        );
        saga_land.mana_cost = None;
        saga_land.subtypes = vec!["saga".into()];
        saga_land.abilities = vec![
            mana_ability(format!("{}:mana:0", saga_land.id), ManaColor::Colorless),
            AbilityDefinition {
                id: format!("{}:entry:lore", saga_land.id),
                kind: AbilityKind::Entry {
                    rule: EntryRule::IntrinsicCounter {
                        counter: CounterKind::Lore,
                        amount: 1,
                        required_type: Some(IntrinsicCounterType::Saga),
                    },
                },
                targets: Vec::new(),
                instructions: Vec::new(),
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            },
        ];

        let mut snow_land = base_card(uuid(13), "Snow Plains", vec![CardType::Land]);
        snow_land.snow = true;
        snow_land.basic = true;
        snow_land.mana_cost = None;
        snow_land.subtypes = vec!["plains".into()];
        snow_land.color_identity = vec![ManaColor::White];
        snow_land.abilities.push(mana_ability(
            format!("{}:mana:0", snow_land.id),
            ManaColor::White,
        ));

        let mut world = base_card(uuid(14), "World Enchant", vec![CardType::Enchantment]);
        world.world = true;
        world.abilities.push(spell_ability(
            &format!("{}:spell:front", world.id),
            vec![],
            vec![],
        ));

        let v6 = Catalog::from_json(&build_pack_bytes(
            6,
            &[
                pw.clone(),
                battle.clone(),
                saga_land.clone(),
                snow_land.clone(),
                world.clone(),
            ],
            &[],
        ))
        .expect("v6 admits planeswalker, battle, saga land, snow land, and world");
        assert!(v6.card(&pw.id).unwrap().has_type(CardType::Planeswalker));
        assert!(v6.card(&battle.id).unwrap().has_type(CardType::Battle));
        assert!(
            v6.card(&saga_land.id)
                .unwrap()
                .has_type(CardType::Enchantment)
        );
        assert!(v6.card(&saga_land.id).unwrap().has_type(CardType::Land));
        assert!(v6.card(&snow_land.id).unwrap().snow);
        assert!(v6.card(&world.id).unwrap().world);

        // Each V6-only form is strictly rejected under schema-v5.
        for card in [pw, battle, saga_land.clone(), world] {
            assert!(
                Catalog::from_json(&build_pack_bytes(5, &[card], &[])).is_err(),
                "v5 must reject v6-only card form"
            );
        }
        // Snow Land is valid in V5, rejected in V4.
        assert!(Catalog::from_json(&build_pack_bytes(5, &[snow_land.clone()], &[])).is_ok());
        assert!(Catalog::from_json(&build_pack_bytes(4, &[snow_land], &[])).is_err());

        // Basic Saga Land is rejected even in V6.
        let mut basic_saga = saga_land;
        basic_saga.basic = true;
        assert!(Catalog::from_json(&build_pack_bytes(6, &[basic_saga], &[])).is_err());

        // KindredTypeFilter lives on ObjectPredicate (CardType has no Kindred variant yet).
        let valid_kindred = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            kindred: KindredTypeFilter {
                required: true,
                allowed_in_any: false,
                excluded: false,
            },
            ..ObjectPredicate::default()
        };
        assert!(valid_kindred.validate().is_ok());
        let rt: ObjectPredicate =
            serde_json::from_slice(&serde_json::to_vec(&valid_kindred).unwrap()).unwrap();
        assert_eq!(rt.kindred, valid_kindred.kindred);
        let bad_kindred = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            kindred: KindredTypeFilter {
                required: true,
                allowed_in_any: false,
                excluded: true,
            },
            ..ObjectPredicate::default()
        };
        assert!(bad_kindred.validate().is_err());
    }

    #[test]
    fn v6_predefined_ability_tokens_treasure_gold_food_clue_map_admitted_and_checked() {
        let map_target = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_any: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
        };
        let specs = [
            (
                20,
                "Treasure",
                "treasure",
                "mana:0",
                ActivationTiming::Priority,
                0,
                true,
                vec![],
                vec![],
                any_color_mana_result(),
            ),
            (
                21,
                "Gold",
                "gold",
                "mana:0",
                ActivationTiming::Priority,
                0,
                false,
                vec![],
                vec![],
                any_color_mana_result(),
            ),
            (
                22,
                "Food",
                "food",
                "activated:0",
                ActivationTiming::Priority,
                2,
                true,
                vec![],
                vec![Operation::GainLife { amount: 3 }],
                ActivationResult::Stack,
            ),
            (
                23,
                "Clue",
                "clue",
                "activated:0",
                ActivationTiming::Priority,
                2,
                false,
                vec![],
                vec![Operation::Draw { amount: 1 }],
                ActivationResult::Stack,
            ),
            (
                24,
                "Map",
                "map",
                "activated:0",
                ActivationTiming::Sorcery,
                1,
                true,
                vec![map_target],
                vec![Operation::Library {
                    instruction: LibraryInstruction::Explore { target: Some(0) },
                }],
                ActivationResult::Stack,
            ),
        ];

        let mut cards = Vec::new();
        let mut tokens = Vec::new();
        for (n, name, subtype, suffix, timing, generic, tap, targets, instructions, result) in specs
        {
            let mut maker = base_card(uuid(n), &format!("Make {name}"), vec![CardType::Sorcery]);
            let spell_id = format!("{}:spell:front", maker.id);
            let token_id = format!("token:{spell_id}:0");
            maker.abilities.push(spell_ability(
                &spell_id,
                vec![],
                vec![Operation::CreateToken {
                    token: token_id,
                    count: 1,
                    recipient: None,
                    tapped: false,
                    attacking: false,
                    cleanup: None,
                }],
            ));
            let token = predefined_token(
                &maker.id,
                &spell_id,
                &format!("{name} Token"),
                subtype,
                suffix,
                timing,
                generic,
                tap,
                targets,
                instructions,
                result,
            );
            assert!(token.validate_for_pack(6), "{name} should validate in V6");
            cards.push(maker);
            tokens.push(token);
        }

        let catalog = Catalog::from_json(&build_pack_bytes(6, &cards, &tokens))
            .expect("all five predefined ability tokens admit in V6");
        for token in &tokens {
            let loaded = catalog.token(&token.id).expect("token indexed");
            assert!(loaded.token);
            assert_eq!(loaded.subtypes, token.subtypes);
            assert!(catalog.validate_deck(&[loaded.id.clone()], &[]).is_err());
        }

        // Strict rejections on mutated token templates.
        let mut bad_food = tokens[2].clone();
        bad_food.power = Some(1);
        assert!(!bad_food.validate_for_pack(6));
        assert!(
            Catalog::from_json(&build_pack_bytes(6, &[cards[2].clone()], &[bad_food])).is_err()
        );

        let mut bad_clue = tokens[3].clone();
        bad_clue.colors = vec![ManaColor::Blue];
        assert!(!bad_clue.validate_for_pack(6));

        let mut bad_map = tokens[4].clone();
        if let AbilityKind::Activated { activation } = &mut bad_map.abilities[0].kind {
            activation.timing = ActivationTiming::Priority;
        }
        assert!(!bad_map.validate_for_pack(6));

        // Missing derivative closure fails closed.
        assert!(Catalog::from_json(&build_pack_bytes(6, &[cards[0].clone()], &[])).is_err());

        // Mismatched definition_sha256 fails closed.
        let mut bad_hash = tokens[0].clone();
        bad_hash.definition_sha256 = "0".repeat(64);
        assert!(
            Catalog::from_json(&build_pack_bytes(6, &[cards[0].clone()], &[bad_hash])).is_err()
        );
    }

    #[test]
    fn v6_strict_validation_rejections_and_diagnostics() {
        // Enchant Planeswalker and Enchant Artifact are V6-only (rejected in V5, admitted in V6).
        for widened_type in [CardType::Planeswalker, CardType::Artifact] {
            let mut aura = base_card(uuid(40), "Widened Aura", vec![CardType::Enchantment]);
            aura.subtypes = vec!["aura".into()];
            let predicate = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![widened_type],
                controller: ControllerRelation::Any,
                exclude_source: true,
                ..ObjectPredicate::default()
            };
            aura.aura_enchant = Some(AuraEnchant {
                ability: format!("{}:static:front:n1", aura.id),
                predicate: Some(predicate.clone()),
                player: None,
            });
            aura.abilities.push(spell_ability(
                &format!("{}:spell:front", aura.id),
                vec![TargetRequirement::Object { predicate }],
                vec![],
            ));
            assert!(Catalog::from_json(&build_pack_bytes(5, &[aura.clone()], &[])).is_err());
            assert!(Catalog::from_json(&build_pack_bytes(6, &[aura], &[])).is_ok());
        }

        // Enchant Instant (non-permanent type) is outside the closed Enchant domain even in V6.
        {
            let mut bad_aura = base_card(uuid(40), "Bad Aura", vec![CardType::Enchantment]);
            bad_aura.subtypes = vec!["aura".into()];
            let predicate = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Instant],
                controller: ControllerRelation::Any,
                exclude_source: true,
                ..ObjectPredicate::default()
            };
            bad_aura.aura_enchant = Some(AuraEnchant {
                ability: format!("{}:static:front:n1", bad_aura.id),
                predicate: Some(predicate.clone()),
                player: None,
            });
            bad_aura.abilities.push(spell_ability(
                &format!("{}:spell:front", bad_aura.id),
                vec![TargetRequirement::Object { predicate }],
                vec![],
            ));
            assert!(Catalog::from_json(&build_pack_bytes(6, &[bad_aura], &[])).is_err());
        }

        // World on a creature fails closed.
        let mut bad_world = base_card(uuid(41), "Bad World", vec![CardType::Creature]);
        bad_world.world = true;
        bad_world.power = Some(2);
        bad_world.toughness = Some(2);
        bad_world.abilities.push(spell_ability(
            &format!("{}:spell:front", bad_world.id),
            vec![],
            vec![],
        ));
        assert!(Catalog::from_json(&build_pack_bytes(6, &[bad_world], &[])).is_err());

        // Snow on an instant passes v5/v6 (CR 205.4g / Frost Bite), fails closed on v4.
        let mut snow_instant = base_card(uuid(42), "Snow Instant", vec![CardType::Instant]);
        snow_instant.snow = true;
        snow_instant.abilities.push(spell_ability(
            &format!("{}:spell:front", snow_instant.id),
            vec![],
            vec![Operation::GainLife { amount: 1 }],
        ));
        assert!(Catalog::from_json(&build_pack_bytes(6, &[snow_instant.clone()], &[])).is_ok());
        assert!(Catalog::from_json(&build_pack_bytes(4, &[snow_instant], &[])).is_err());

        // Loyalty activation on a non-Planeswalker fails closed.
        let mut bad_loyalty = base_card(uuid(43), "Bad Loyalty", vec![CardType::Artifact]);
        bad_loyalty.abilities = vec![
            spell_ability(&format!("{}:spell:front", bad_loyalty.id), vec![], vec![]),
            AbilityDefinition {
                id: format!("{}:ab1", bad_loyalty.id),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Sorcery,
                        cost: ActivationCost {
                            mana: zero_mana(),
                            tap_source: false,
                            untap_source: false,
                            sacrifice_source: false,
                            exile_source: false,
                            discard_source: false,
                            life_payment: 0,
                            loyalty_delta: Some(1),
                            crew_power: None,
                            energy_payment: 0,
                            selected_cost: None,
                            station: None,
                        },
                        result: ActivationResult::Stack,
                        spend_restriction: None,
                        requirements: ActivationRequirements::default(),
                    },
                },
                targets: Vec::new(),
                instructions: vec![Operation::GainLife { amount: 1 }],
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            },
        ];
        assert!(Catalog::from_json(&build_pack_bytes(6, &[bad_loyalty], &[])).is_err());

        // Crew power 0 or crew on non-Artifact fails closed.
        let mut bad_crew = base_card(uuid(44), "Bad Crew", vec![CardType::Enchantment]);
        bad_crew.abilities = vec![
            spell_ability(&format!("{}:spell:front", bad_crew.id), vec![], vec![]),
            AbilityDefinition {
                id: format!("{}:crew", bad_crew.id),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Priority,
                        cost: ActivationCost {
                            mana: zero_mana(),
                            tap_source: false,
                            untap_source: false,
                            sacrifice_source: false,
                            exile_source: false,
                            discard_source: false,
                            life_payment: 0,
                            loyalty_delta: None,
                            crew_power: Some(2),
                            energy_payment: 0,
                            selected_cost: None,
                            station: None,
                        },
                        result: ActivationResult::Stack,
                        spend_restriction: None,
                        requirements: ActivationRequirements::default(),
                    },
                },
                targets: Vec::new(),
                instructions: vec![Operation::GainLife { amount: 1 }],
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            },
        ];
        assert!(Catalog::from_json(&build_pack_bytes(6, &[bad_crew], &[])).is_err());

        // UmbraArmor on non-Aura fails closed.
        let mut bad_umbra = base_card(uuid(45), "Bad Umbra", vec![CardType::Enchantment]);
        bad_umbra.abilities = vec![
            spell_ability(&format!("{}:spell:front", bad_umbra.id), vec![], vec![]),
            AbilityDefinition {
                id: format!("{}:static:front:umbra", bad_umbra.id),
                kind: AbilityKind::UmbraArmor,
                targets: Vec::new(),
                instructions: Vec::new(),
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            },
        ];
        assert!(Catalog::from_json(&build_pack_bytes(6, &[bad_umbra], &[])).is_err());

        // distinct_controllers on a player TargetGroup is invalid.
        let mut bad_group = TargetGroup::new(
            TargetGroupId(0),
            TargetRequirement::Player,
            TargetCount::Fixed(2),
        );
        bad_group.distinct_controllers = true;
        assert!(bad_group.validate().is_err());

        // mode_count: Some(0) fails closed.
        let mut bad_mode_count = base_card(uuid(46), "Bad Modal", vec![CardType::Sorcery]);
        let mut modal = spell_ability(
            &format!("{}:spell:front", bad_mode_count.id),
            vec![],
            vec![],
        );
        modal.mode_count = Some(0);
        bad_mode_count.abilities.push(modal);
        assert!(Catalog::from_json(&build_pack_bytes(6, &[bad_mode_count], &[])).is_err());

        // Reconfigure missing its unattach half fails closed.
        let mut half_reconf = base_card(
            uuid(47),
            "Half Reconfigure",
            vec![CardType::Artifact, CardType::Creature],
        );
        half_reconf.subtypes = vec!["equipment".into()];
        half_reconf.power = Some(1);
        half_reconf.toughness = Some(1);
        half_reconf.abilities = vec![
            spell_ability(&format!("{}:spell:front", half_reconf.id), vec![], vec![]),
            AbilityDefinition {
                id: format!("{}:reconfigure-attach", half_reconf.id),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Sorcery,
                        cost: ActivationCost {
                            mana: generic_mana(2),
                            tap_source: false,
                            untap_source: false,
                            sacrifice_source: false,
                            exile_source: false,
                            discard_source: false,
                            life_payment: 0,
                            loyalty_delta: None,
                            crew_power: None,
                            energy_payment: 0,
                            selected_cost: None,
                            station: None,
                        },
                        result: ActivationResult::Stack,
                        spend_restriction: None,
                        requirements: ActivationRequirements {
                            attachment: Some(AttachmentActivation::ReconfigureAttach),
                            ..ActivationRequirements::default()
                        },
                    },
                },
                targets: vec![TargetRequirement::Object {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::ContextController,
                        types_all: vec![CardType::Creature],
                        exclude_source: true,
                        ..ObjectPredicate::default()
                    },
                }],
                instructions: vec![Operation::AttachSource { target: 0 }],
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            },
        ];
        assert!(Catalog::from_json(&build_pack_bytes(6, &[half_reconf], &[])).is_err());

        // ActivationPriceOption ordinal mismatch and OncePerTurn duplicate prices fail closed.
        let mut bad_price = base_card(uuid(48), "Bad Price", vec![CardType::Artifact]);
        bad_price.abilities = vec![
            spell_ability(&format!("{}:spell:front", bad_price.id), vec![], vec![]),
            AbilityDefinition {
                id: format!("{}:ab1", bad_price.id),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Priority,
                        cost: ActivationCost {
                            mana: zero_mana(),
                            tap_source: false,
                            untap_source: false,
                            sacrifice_source: false,
                            exile_source: false,
                            discard_source: false,
                            life_payment: 0,
                            loyalty_delta: None,
                            crew_power: None,
                            energy_payment: 0,
                            selected_cost: None,
                            station: None,
                        },
                        result: ActivationResult::Stack,
                        spend_restriction: None,
                        requirements: ActivationRequirements {
                            limit: Some(ActivationUseLimit::OncePerTurn),
                            price_options: vec![
                                ActivationPriceOption {
                                    id: PriceOptionId(0),
                                    mana: zero_mana(),
                                    life: 2,
                                    snow: 0,
                                },
                                ActivationPriceOption {
                                    id: PriceOptionId(1),
                                    mana: zero_mana(),
                                    life: 2,
                                    snow: 0,
                                },
                            ],
                            ..ActivationRequirements::default()
                        },
                    },
                },
                targets: Vec::new(),
                instructions: vec![Operation::GainLife { amount: 1 }],
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            },
        ];
        assert!(Catalog::from_json(&build_pack_bytes(6, &[bad_price], &[])).is_err());

        // Enchant Player in V5 fails closed; in V6 it admits cleanly.
        let mut aura_player = base_card(uuid(49), "Curse Witness", vec![CardType::Enchantment]);
        aura_player.subtypes = vec!["aura".into()];
        aura_player.aura_enchant = Some(AuraEnchant {
            ability: format!("{}:static:front:n1", aura_player.id),
            predicate: None,
            player: Some(PlayerEnchant::Any),
        });
        aura_player.abilities.push(spell_ability(
            &format!("{}:spell:front", aura_player.id),
            vec![TargetRequirement::Player],
            vec![],
        ));
        assert!(Catalog::from_json(&build_pack_bytes(5, &[aura_player.clone()], &[])).is_err());
        assert!(Catalog::from_json(&build_pack_bytes(6, &[aura_player], &[])).is_ok());

        // diagnose_json reports missing target slot without returning a playable catalog.
        let mut bad_target = base_card(uuid(50), "Missing Slot", vec![CardType::Instant]);
        bad_target.abilities.push(spell_ability(
            &format!("{}:spell:front", bad_target.id),
            vec![TargetRequirement::AnyTarget],
            vec![Operation::Damage {
                amount: 3,
                target: 1,
            }],
        ));
        let bad_bytes = build_pack_bytes(6, &[bad_target], &[]);
        let report = Catalog::diagnose_json(&bad_bytes).expect("envelope verifies for diagnostics");
        assert_eq!(report.issues.len(), 1);
        assert!(report.issues[0].detail.contains("missing target slot 1"));
        assert!(Catalog::from_json(&bad_bytes).is_err());

        // Wrong profile and duplicate SourceCounterCost with amount 0 fail closed.
        let mut valid_land = base_card(uuid(51), "Plain Land", vec![CardType::Land]);
        valid_land.basic = true;
        valid_land.mana_cost = None;
        valid_land.subtypes = vec!["mountain".into()];
        valid_land.color_identity = vec![ManaColor::Red];
        valid_land.abilities.push(mana_ability(
            format!("{}:mana:0", valid_land.id),
            ManaColor::Red,
        ));
        let land_bytes = build_pack_bytes(6, &[valid_land], &[]);
        assert!(Catalog::from_json_for(&land_bytes, CapabilityProfile::Traditional).is_err());

        let zero_counter = ActivationRequirements {
            source_counter: Some(SourceCounterCost {
                counter: CounterKind::Loyalty,
                amount: 0,
                any_kind: false,
            }),
            ..ActivationRequirements::default()
        };
        assert!(zero_counter.validate().is_err());
    }

    #[test]
    fn v6_sweep2_devoid_split_second_infect_wither_toxic_and_kindred_contracts() {
        use _np_rules_native::game::artifacts::Keyword;

        assert!(CardType::Kindred.requires_v6());
        let kindred_rt: CardType =
            serde_json::from_value(serde_json::to_value(CardType::Kindred).unwrap()).unwrap();
        assert_eq!(kindred_rt, CardType::Kindred);

        let sweep2_keywords = [
            Keyword::Changeling,
            Keyword::Devoid,
            Keyword::Fear,
            Keyword::Forestwalk,
            Keyword::Horsemanship,
            Keyword::Infect,
            Keyword::Intimidate,
            Keyword::Islandwalk,
            Keyword::Mountainwalk,
            Keyword::Plainswalk,
            Keyword::Shadow,
            Keyword::Skulk,
            Keyword::SplitSecond,
            Keyword::Swampwalk,
            Keyword::Toxic,
            Keyword::Ward,
            Keyword::Wither,
        ];
        for kw in sweep2_keywords {
            assert!(kw.requires_v6(), "{kw:?} must require schema-v6");
            assert!(!kw.label().is_empty(), "{kw:?} must have a non-empty label");
            let wire = serde_json::to_value(kw).unwrap();
            let decoded: Keyword = serde_json::from_value(wire).unwrap();
            assert_eq!(decoded, kw);
        }
    }

    #[test]
    fn v6_sweep2_new_operations_validate_roundtrip_and_reject_invalid() {
        use _np_rules_native::game::artifacts::RecipientRef;
        use _np_rules_native::game::artifacts::instruction::{
            EntryCounterOperand, LinkedReturnDestination, TokenCleanup,
        };
        use _np_rules_native::game::artifacts::quantity::AmountExpr;
        use _np_rules_native::game::state::ExileLinkLifetime;
        use serde_json::json;

        let red_one = ManaCost {
            generic: 0,
            colored: [0, 0, 0, 1, 0, 0],
        };
        let zero = zero_mana();

        // CreateTokenCopy: legal and zero-amount rejection.
        let copy_ok = Operation::CreateTokenCopy {
            target: 0,
            amount: AmountExpr::Fixed(2),
            recipient: Some(RecipientRef::Controller),
            tapped: true,
            attacking: false,
            cleanup: Some(TokenCleanup::ExileAtEndStep),
            origin: Default::default(),
            copy_exception: None,
            temporary_keywords: Vec::new(),
            keyword_duration: None,
        };
        assert!(copy_ok.validate().is_ok());
        let copy_opts = copy_ok.token_creation_options().unwrap();
        assert!(copy_opts.tapped);
        assert!(!copy_opts.attacking);
        assert_eq!(copy_opts.cleanup, Some(TokenCleanup::ExileAtEndStep));
        assert_eq!(
            serde_json::from_value::<Operation>(serde_json::to_value(&copy_ok).unwrap()).unwrap(),
            copy_ok
        );
        assert!(
            Operation::CreateTokenCopy {
                target: 0,
                amount: AmountExpr::Fixed(0),
                recipient: None,
                tapped: false,
                attacking: false,
                cleanup: None,
                origin: Default::default(),
                copy_exception: None,
                temporary_keywords: Vec::new(),
                keyword_duration: None,
            }
            .validate()
            .is_err()
        );

        // ReanimateTargets: legal, empty rejection, duplicate-slot rejection.
        let reanimate_ok = Operation::ReanimateTargets {
            targets: vec![0, 1],
            tapped: true,
            entry_counter: Some(EntryCounterOperand {
                kind: CounterKind::Finality,
                count: 1,
                required_type: CardType::Creature,
            }),
        };
        assert!(reanimate_ok.validate().is_ok());
        assert_eq!(reanimate_ok.target_slots(), vec![0, 1]);
        assert!(
            Operation::ReanimateTargets {
                targets: vec![],
                tapped: false,
                entry_counter: None,
            }
            .validate()
            .is_err()
        );
        assert!(
            Operation::ReanimateTargets {
                targets: vec![0, 0],
                tapped: false,
                entry_counter: None,
            }
            .validate()
            .is_err()
        );

        // ReturnLinkedExiled: legal vs tapped+Hand rejection.
        let ret_ok = Operation::ReturnLinkedExiled {
            lifetime: ExileLinkLifetime::ReturnOnSourceDeparture,
            destination: LinkedReturnDestination::BattlefieldOwner,
            tapped: true,
            delayed_next_end_step: false,
            entry_counters: Vec::new(),
            transformed: false,
        };
        assert!(ret_ok.validate().is_ok());
        assert!(
            Operation::ReturnLinkedExiled {
                lifetime: ExileLinkLifetime::LinkedSourceEffect,
                destination: LinkedReturnDestination::Hand,
                tapped: true,
                delayed_next_end_step: false,
                entry_counters: Vec::new(),
                transformed: false,
            }
            .validate()
            .is_err()
        );

        // Transform, MadnessCastChoice, UnattachSource.
        let transform = Operation::Transform { target: Some(0) };
        assert!(transform.validate().is_ok());
        assert_eq!(transform.target_slot(), Some(0));

        let madness_choice = Operation::MadnessCastChoice { mana: red_one };
        assert_eq!(
            serde_json::from_value::<Operation>(serde_json::to_value(&madness_choice).unwrap())
                .unwrap(),
            madness_choice
        );

        let unattach = Operation::UnattachSource;
        assert!(unattach.is_attachment_op());
        assert_eq!(
            serde_json::to_value(&unattach).unwrap(),
            json!({ "op": "unattach_source" })
        );

        // OfferOptionalManaPayment: legal vs zero price vs empty then_body.
        let offer_ok = Operation::OfferOptionalManaPayment {
            payer: RecipientRef::Controller,
            price: red_one,
            then_body: vec![Operation::Draw { amount: 1 }],
            else_body: vec![],
        };
        assert!(offer_ok.validate().is_ok());
        assert!(
            Operation::OfferOptionalManaPayment {
                payer: RecipientRef::Controller,
                price: zero,
                then_body: vec![Operation::Draw { amount: 1 }],
                else_body: vec![],
            }
            .validate()
            .is_err()
        );
        assert!(
            Operation::OfferOptionalManaPayment {
                payer: RecipientRef::Controller,
                price: red_one,
                then_body: vec![],
                else_body: vec![],
            }
            .validate()
            .is_err()
        );

        // ChooseCardsApnap via wire JSON (private_selection is pub(crate)).
        let apnap_ok: Operation = serde_json::from_value(json!({
            "op": "choose_cards_apnap",
            "selection": {
                "players": "all_players",
                "zone": "hand",
                "predicate": { "zones": ["hand"] },
                "count": 1,
                "hidden": true,
                "action": "discard"
            }
        }))
        .unwrap();
        assert!(apnap_ok.validate().is_ok());
        let apnap_bad_return: Operation = serde_json::from_value(json!({
            "op": "choose_cards_apnap",
            "selection": {
                "players": "all_players",
                "zone": "hand",
                "predicate": { "zones": ["hand"] },
                "count": 1,
                "hidden": false,
                "action": "return_to_hand"
            }
        }))
        .unwrap();
        assert!(apnap_bad_return.validate().is_err());
    }

    #[test]
    fn v6_sweep2_mana_outputs_validate_evaluate_and_reject_invalid() {
        use _np_rules_native::game::artifacts::quantity::{
            QueryDomain, QueryQuantity, QueryReduction,
        };
        use _np_rules_native::game::state::Zone;

        let pair_ok = ManaOutput::ControlledLandSubtypePair {
            subtypes: ["island".into(), "swamp".into()],
            output: [0, 1, 1, 0, 0, 0],
        };
        assert!(pair_ok.requires_v6());
        assert!(pair_ok.is_dynamic());
        assert!(pair_ok.validate().is_ok());
        assert_eq!(
            pair_ok.evaluate_land_subtype_pair_bundle(true).unwrap(),
            Some([0, 1, 1, 0, 0, 0])
        );
        assert_eq!(
            pair_ok.evaluate_land_subtype_pair_bundle(false).unwrap(),
            Some([0; 6])
        );
        assert!(
            ManaOutput::ControlledLandSubtypePair {
                subtypes: ["swamp".into(), "swamp".into()],
                output: [0, 0, 1, 0, 0, 0],
            }
            .validate()
            .is_err()
        );
        assert!(
            ManaOutput::ControlledLandSubtypePair {
                subtypes: ["island".into(), "swamp".into()],
                output: [0; 6],
            }
            .validate()
            .is_err()
        );

        let thresh_ok = ManaOutput::ControlledCreatureThreshold {
            minimum_count: 3,
            output: [0, 0, 0, 0, 2, 0],
            predicate: Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            }),
        };
        assert!(thresh_ok.validate().is_ok());
        assert_eq!(
            thresh_ok.evaluate_threshold_bundle(3).unwrap(),
            Some([0, 0, 0, 0, 2, 0])
        );
        assert_eq!(
            thresh_ok.evaluate_threshold_bundle(2).unwrap(),
            Some([0; 6])
        );
        assert!(
            ManaOutput::ControlledCreatureThreshold {
                minimum_count: 0,
                output: [0, 0, 0, 0, 1, 0],
                predicate: None,
            }
            .validate()
            .is_err()
        );

        let board_ok = ManaOutput::PublicBoard {
            quantity: QueryQuantity {
                domain: QueryDomain::Battlefield,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
                reduction: QueryReduction::Count,
            },
            color: ManaColor::Green,
            per_unit: 1,
        };
        assert!(board_ok.validate().is_ok());
        assert_eq!(board_ok.per_unit(), Some(1));
        assert!(
            ManaOutput::PublicBoard {
                quantity: QueryQuantity {
                    domain: QueryDomain::Battlefield,
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        ..ObjectPredicate::default()
                    },
                    reduction: QueryReduction::Count,
                },
                color: ManaColor::Green,
                per_unit: 0,
            }
            .validate()
            .is_err()
        );
        assert!(
            ManaOutput::PublicBoard {
                quantity: QueryQuantity {
                    domain: QueryDomain::ControllerHandCount,
                    predicate: ObjectPredicate::default(),
                    reduction: QueryReduction::Count,
                },
                color: ManaColor::Green,
                per_unit: 1,
            }
            .validate()
            .is_err()
        );

        let opp_ok = ManaOutput::OpponentsAttackedThisTurn {
            color: ManaColor::Red,
            per_opponent: 2,
        };
        assert!(opp_ok.validate().is_ok());
        assert_eq!(opp_ok.per_unit(), Some(2));
        assert!(
            ManaOutput::OpponentsAttackedThisTurn {
                color: ManaColor::Red,
                per_opponent: 0,
            }
            .validate()
            .is_err()
        );
    }
}
