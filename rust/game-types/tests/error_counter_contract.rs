//! Compatibility contracts for values shared by admission and live execution.

use std::collections::BTreeMap;

use np_game_types::counter::PlayerCounterName;
use np_game_types::error::{Error, ErrorCode, ErrorContext, EventError, StateError};
use np_game_types::identity::{ObjectId, ObjectRef, SeatId};
use np_game_types::object::Zone;
use serde_json::{from_value, json, to_string};

#[test]
fn counter_construction_normalizes_but_wire_readers_require_canonical_names() {
    let normalized = PlayerCounterName::new("  ENerGy\t  ").unwrap();
    assert_eq!(normalized, PlayerCounterName::energy());
    assert_eq!(to_string(&normalized).unwrap(), "\"energy\"");
    assert_eq!(String::from(normalized), "energy");

    for value in ["energy", "experience", "charge debt"] {
        assert!(PlayerCounterName::is_valid_canonical_name(value));
        let expected = PlayerCounterName::new(value).unwrap();
        assert_eq!(
            PlayerCounterName::try_from(value.to_owned()).unwrap(),
            expected
        );
        assert_eq!(
            from_value::<PlayerCounterName>(json!(value)).unwrap(),
            expected
        );
    }

    for value in [
        "Energy",
        " energy",
        "energy ",
        "charge  debt",
        "charge\tdebt",
    ] {
        assert!(!PlayerCounterName::is_valid_canonical_name(value));
        assert_eq!(
            PlayerCounterName::try_from(value.to_owned()),
            Err(StateError::InvalidSnapshot(
                "player counter name is not canonical"
            ))
        );
        assert_eq!(
            from_value::<PlayerCounterName>(json!(value))
                .unwrap_err()
                .to_string(),
            "invalid native snapshot: player counter name is not canonical"
        );
    }

    for value in ["", " \t\n", "ener\u{0007}gy"] {
        assert_eq!(
            PlayerCounterName::new(value),
            Err(StateError::InvalidMutation("counter name is invalid"))
        );
        assert_eq!(
            from_value::<PlayerCounterName>(json!(value))
                .unwrap_err()
                .to_string(),
            "invalid state mutation: counter name is invalid"
        );
    }
    assert!(from_value::<PlayerCounterName>(json!({ "name": "energy" })).is_err());
    assert!(from_value::<PlayerCounterName>(json!(1)).is_err());
}

#[test]
fn counter_categories_and_poison_boundary_keep_their_contract() {
    for (counter, name, dedicated, lethal) in [
        (PlayerCounterName::poison(), "poison", true, true),
        (PlayerCounterName::energy(), "energy", true, false),
        (PlayerCounterName::experience(), "experience", false, false),
        (PlayerCounterName::rad(), "rad", false, false),
        (PlayerCounterName::ticket(), "ticket", false, false),
        (PlayerCounterName::acorn(), "acorn", false, false),
        (PlayerCounterName::velocity(), "velocity", false, false),
    ] {
        assert_eq!(counter.as_str(), name);
        assert!(counter.is_known_player_counter());
        assert_eq!(counter.is_dedicated_field(), dedicated);
        assert_eq!(counter.is_lethal_at_ten(), lethal);
    }
    let custom = PlayerCounterName::new("charge debt").unwrap();
    assert!(!custom.is_known_player_counter());
    assert!(!custom.is_dedicated_field());
    assert!(!custom.is_lethal_at_ten());
    assert_eq!(PlayerCounterName::POISON_LETHAL_THRESHOLD, 10);
    assert!(!PlayerCounterName::is_lethal_poison(9, 10));
    assert!(PlayerCounterName::is_lethal_poison(10, 10));
    assert!(PlayerCounterName::is_lethal_poison(u32::MAX, 10));
    assert!(!PlayerCounterName::is_lethal_poison(u32::MAX, 0));
}

#[test]
fn ordered_counter_maps_keep_string_keys_and_reject_noncanonical_keys() {
    let counters = BTreeMap::from([
        (PlayerCounterName::velocity(), 3_u32),
        (PlayerCounterName::experience(), 2_u32),
    ]);
    assert_eq!(
        to_string(&counters).unwrap(),
        r#"{"experience":2,"velocity":3}"#
    );
    assert_eq!(
        from_value::<BTreeMap<PlayerCounterName, u32>>(json!({"velocity": 3, "experience": 2}))
            .unwrap(),
        counters
    );
    assert!(from_value::<BTreeMap<PlayerCounterName, u32>>(json!({"Experience": 2})).is_err());
}

#[test]
fn state_errors_keep_exact_display_text() {
    let occurrence = ObjectRef {
        id: ObjectId(41),
        incarnation: 7,
    };
    for (error, expected) in [
        (
            StateError::InvalidSetup("seat count"),
            "invalid game setup: seat count",
        ),
        (
            StateError::Deck(Error::new(ErrorCode::InvalidArtifact, "pack")),
            "InvalidArtifact: pack",
        ),
        (
            StateError::InvalidSnapshot("revision"),
            "invalid native snapshot: revision",
        ),
        (
            StateError::Unsupported("hidden-zone"),
            "unsupported native state: hidden-zone",
        ),
        (StateError::UnknownSeat(SeatId(4)), "unknown seat 4"),
        (StateError::UnknownObject(ObjectId(41)), "unknown object 41"),
        (StateError::StaleObject(occurrence), "stale object 41@7"),
        (
            StateError::UnknownCard("card-id".to_owned()),
            "unknown card definition card-id",
        ),
        (
            StateError::WrongZone(Zone::Exile),
            "object cannot move from or to Exile",
        ),
        (
            StateError::InvalidMutation("counter"),
            "invalid state mutation: counter",
        ),
        (StateError::Limit("objects"), "objects limit exhausted"),
    ] {
        assert_eq!(error.to_string(), expected);
    }
}

#[test]
fn event_errors_keep_exact_display_text_and_state_conversion() {
    for (error, expected) in [
        (
            EventError::Invalid("cause"),
            "invalid event transaction: cause",
        ),
        (
            EventError::Unsupported("subscription"),
            "unsupported event capability: subscription",
        ),
        (
            EventError::from(StateError::UnknownSeat(SeatId(4))),
            "unknown seat 4",
        ),
        (
            EventError::Dependency(Error::new(ErrorCode::InvalidArtifact, "pack")),
            "event dependency: InvalidArtifact: pack",
        ),
    ] {
        assert_eq!(error.to_string(), expected);
    }
    fn requires_standard_error<T: std::error::Error>() {}
    requires_standard_error::<StateError>();
    requires_standard_error::<EventError>();
}

#[test]
fn boundary_conversions_preserve_inner_context_and_unsupported_provenance() {
    let original = Error::unsupported("canonical-program", "admission", "held operand")
        .with_context(ErrorContext {
            slot: Some("spell/0".to_owned()),
            source: Some(ObjectRef {
                id: ObjectId(41),
                incarnation: 7,
            }),
            ability: Some("ability-id".to_owned()),
            controller: Some(SeatId(4)),
        });
    assert_eq!(Error::from(StateError::Deck(original.clone())), original);
    assert_eq!(
        Error::from(EventError::State(StateError::Deck(original.clone()))),
        original
    );
    assert_eq!(
        Error::from(EventError::Dependency(original.clone())),
        original
    );

    assert_eq!(
        Error::from(StateError::Unsupported("hidden-zone")),
        Error::unsupported(
            "hidden-zone",
            "state",
            "unsupported native state: hidden-zone"
        )
    );
    assert_eq!(
        Error::from(EventError::Unsupported("subscription")),
        Error::unsupported(
            "subscription",
            "events",
            "unsupported event capability: subscription"
        )
    );
    assert_eq!(
        Error::from(EventError::State(StateError::Unsupported("hidden-zone"))),
        Error::unsupported(
            "hidden-zone",
            "state",
            "unsupported native state: hidden-zone"
        )
    );
    assert_eq!(
        Error::from(StateError::UnknownSeat(SeatId(4))),
        Error::new(ErrorCode::InvalidState, "unknown seat 4")
    );
    assert_eq!(
        Error::from(EventError::Invalid("cause")),
        Error::new(ErrorCode::InvalidState, "invalid event transaction: cause")
    );
}
