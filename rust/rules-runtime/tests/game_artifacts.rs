#![cfg(feature = "native-game")]

use _quorune_rules_native::game::artifacts::{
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
