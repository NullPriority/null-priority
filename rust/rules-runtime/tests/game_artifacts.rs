#![cfg(feature = "native-game")]

use _quorune_rules_native::game::artifacts::{AbilityKind, Catalog, ManaColor, Operation};
use ring::digest::{SHA256, digest};
use serde_json::Value;
use std::fmt::Write as _;

fn real_pack() -> Option<Vec<u8>> {
    let path = std::env::var_os("NP_NATIVE_GAME_PACK")?;
    Some(std::fs::read(path).expect("read the exported native pack"))
}

#[test]
fn emitted_real_v2_pack_resolves_typed_deck_and_ability_ids() {
    let Some(bytes) = real_pack() else { return };
    let catalog = Catalog::from_json(&bytes).expect("load the exact exported pack");
    assert_eq!(catalog.provenance().profile, "commander_review");
    let mountain = catalog
        .card("a3fb7228-e76b-4e96-a40e-20b5fed75685")
        .unwrap();
    assert_eq!(
        mountain.abilities[0].kind,
        AbilityKind::Mana {
            output: ManaColor::Red
        }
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

    payload.as_object_mut().unwrap().remove("fingerprint");
    let data = serde_json::to_vec(&payload).unwrap();
    let mut hex = String::new();
    for byte in digest(&SHA256, &data).as_ref() {
        write!(&mut hex, "{byte:02x}").unwrap();
    }
    payload["fingerprint"] = hex.into();
    let invalid_shape = Catalog::from_json(&serde_json::to_vec(&payload).unwrap()).unwrap_err();
    assert!(
        invalid_shape
            .to_string()
            .contains("duplicated card-form semantics")
    );
}
