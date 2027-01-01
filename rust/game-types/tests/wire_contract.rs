//! Cross-crate compatibility for values already present in packs and snapshots.

use np_game_types::card::{CardLayout, CardType, ManaColor, ManaCost};
use np_game_types::error::{Error, ErrorCode, ErrorContext};
use np_game_types::identity::{
    CommanderDesignationId, CostSlotId, DecisionId, EventId, ModeId, ObjectId, ObjectRef, OfferId,
    PhysicalCardId, SeatId, StackId,
};
use np_game_types::object::{
    AttachmentEffect, AttachmentTarget, ChampionPairKey, ExileLinkLifetime, FaceState,
    LibraryPosition, ObjectKind, RoomDoor, SiegeMode, Zone,
};
use np_game_types::target::{Target, Viewer};
use np_game_types::turn::{Direction, SkippableBoundary, StackKind, Step};
use serde_json::{from_str, json, to_string, to_value};

#[test]
fn transparent_ids_and_exact_occurrences_keep_their_wire() {
    let largest = "18446744073709551615";
    assert_eq!(to_string(&ObjectId(u64::MAX)).unwrap(), largest);
    assert_eq!(to_string(&PhysicalCardId(u64::MAX)).unwrap(), largest);
    assert_eq!(to_string(&StackId(u64::MAX)).unwrap(), largest);
    assert_eq!(to_string(&EventId(u64::MAX)).unwrap(), largest);
    assert_eq!(to_string(&DecisionId(u64::MAX)).unwrap(), largest);
    assert_eq!(
        to_string(&CommanderDesignationId(PhysicalCardId(u64::MAX))).unwrap(),
        largest
    );
    assert_eq!(to_string(&SeatId(u16::MAX)).unwrap(), "65535");
    assert_eq!(to_string(&OfferId(u32::MAX)).unwrap(), "4294967295");
    assert!(from_str::<SeatId>("65536").is_err());
    assert!(from_str::<EventId>("-1").is_err());

    let occurrence = ObjectRef {
        id: ObjectId(42),
        incarnation: 3,
    };
    let wire = r#"{"id":42,"incarnation":3}"#;
    assert_eq!(to_string(&occurrence).unwrap(), wire);
    assert_eq!(from_str::<ObjectRef>(wire).unwrap(), occurrence);
    assert!(from_str::<ObjectRef>(r#"{"id":42,"incarnation":3,"owner":0}"#).is_err());
}

#[test]
fn printed_card_vocabulary_keeps_names_defaults_and_array_shape() {
    assert_eq!(
        to_value([
            CardType::Land,
            CardType::Creature,
            CardType::Artifact,
            CardType::Enchantment,
            CardType::Instant,
            CardType::Sorcery,
            CardType::Planeswalker,
            CardType::Battle,
            CardType::Kindred,
            CardType::Dungeon
        ])
        .unwrap(),
        json!([
            "land",
            "creature",
            "artifact",
            "enchantment",
            "instant",
            "sorcery",
            "planeswalker",
            "battle",
            "kindred",
            "dungeon"
        ])
    );
    assert_eq!(
        to_value(ManaColor::ALL).unwrap(),
        json!(["white", "blue", "black", "red", "green", "colorless"])
    );
    assert_eq!(
        to_value([
            CardLayout::Single,
            CardLayout::Transform,
            CardLayout::ModalDfc,
            CardLayout::Adventure,
            CardLayout::Split,
            CardLayout::Prepare,
            CardLayout::Flip
        ])
        .unwrap(),
        json!([
            "single",
            "transform",
            "modal_dfc",
            "adventure",
            "split",
            "prepare",
            "flip"
        ])
    );
    assert_eq!(CardLayout::default(), CardLayout::Single);
    let cost = ManaCost {
        generic: 2,
        colored: [1, 0, 0, 0, 0, 0],
    };
    assert_eq!(
        to_string(&cost).unwrap(),
        r#"{"generic":2,"colored":[1,0,0,0,0,0]}"#
    );
    assert!(from_str::<ManaCost>(r#"{"generic":2,"colored":[1,0,0,0,0]}"#).is_err());
    assert!(from_str::<ManaCost>(r#"{"generic":2,"colored":[1,0,0,0,0,0],"discount":1}"#).is_err());
}

#[test]
fn object_and_face_vocabulary_retains_its_existing_tags() {
    assert_eq!(
        to_value([
            Zone::Library,
            Zone::Hand,
            Zone::Battlefield,
            Zone::Graveyard,
            Zone::Exile,
            Zone::Command,
            Zone::Stack,
            Zone::Outside
        ])
        .unwrap(),
        json!([
            "library",
            "hand",
            "battlefield",
            "graveyard",
            "exile",
            "command",
            "stack",
            "outside"
        ])
    );
    assert_eq!(
        to_value([ObjectKind::Card, ObjectKind::Token, ObjectKind::Copy]).unwrap(),
        json!(["card", "token", "copy"])
    );
    assert_eq!(
        to_value([FaceState::Front, FaceState::Back]).unwrap(),
        json!(["front", "back"])
    );
    assert_eq!(
        to_value([RoomDoor::Left, RoomDoor::Right]).unwrap(),
        json!(["left", "right"])
    );
    assert_eq!(
        to_value([SiegeMode::Khans, SiegeMode::Dragons]).unwrap(),
        json!(["khans", "dragons"])
    );
    assert_eq!(
        to_value(AttachmentEffect::RemoveCreatureType).unwrap(),
        json!("remove_creature_type")
    );
    assert_eq!(
        to_value(AttachmentTarget::Player(SeatId(2))).unwrap(),
        json!({"player":2})
    );
    assert_eq!(
        to_value(ExileLinkLifetime::Encoded { choice: EventId(9) }).unwrap(),
        json!({"encoded":{"choice":9}})
    );
    assert_eq!(
        to_value(LibraryPosition::FromTop(3)).unwrap(),
        json!({"from_top":3})
    );
    assert_eq!(FaceState::default(), FaceState::Front);
    assert_eq!(LibraryPosition::default(), LibraryPosition::Top);
}

#[test]
fn target_and_viewer_addresses_keep_their_distinct_wire_shapes() {
    let occurrence = ObjectRef {
        id: ObjectId(17),
        incarnation: 2,
    };
    let object_target = Target::Object { object: occurrence };
    assert_eq!(
        to_string(&object_target).unwrap(),
        r#"{"kind":"object","object":{"id":17,"incarnation":2}}"#
    );
    assert_eq!(
        to_value(Target::Player { seat: SeatId(3) }).unwrap(),
        json!({"kind":"player","seat":3})
    );
    assert_eq!(
        to_value(Target::Stack { stack: StackId(8) }).unwrap(),
        json!({"kind":"stack","stack":8})
    );
    assert_eq!(
        to_value(Viewer::Seat(SeatId(3))).unwrap(),
        json!({"kind":"seat","seat":3})
    );
    assert_eq!(
        to_value(Viewer::Spectator).unwrap(),
        json!({"kind":"spectator"})
    );
    assert_eq!(
        to_value(AttachmentTarget::Object(occurrence)).unwrap(),
        json!({"object":{"id":17,"incarnation":2}})
    );
    assert!(from_str::<Target>(r#"{"kind":"player","seat":3,"pilot":1}"#).is_err());
    assert!(from_str::<Target>(r#"{"kind":"object","object":{"id":17}}"#).is_err());
}

#[test]
fn errors_preserve_optional_fields_and_more_specific_context() {
    let plain = Error::new(ErrorCode::InvalidArtifact, "bad program");
    assert_eq!(
        to_string(&plain).unwrap(),
        r#"{"code":"invalid_artifact","detail":"bad program"}"#
    );
    assert_eq!(plain.to_string(), "InvalidArtifact: bad program");

    let source = ObjectRef {
        id: ObjectId(9),
        incarnation: 1,
    };
    let error = Error::unsupported("cost.reservation", "ability:a", "unsupported price")
        .with_context(ErrorContext {
            slot: Some("mana".into()),
            source: Some(source),
            ..ErrorContext::default()
        })
        .with_context(ErrorContext {
            slot: Some("outer".into()),
            source: Some(ObjectRef {
                id: ObjectId(99),
                incarnation: 0,
            }),
            ability: Some("ability:a".into()),
            controller: Some(SeatId(2)),
        });
    assert_eq!(
        to_value(&error).unwrap(),
        json!({
            "code":"unsupported_capability", "detail":"unsupported price",
            "unsupported":{"capability":"cost.reservation","source":"ability:a"},
            "context":{"slot":"mana","source":{"id":9,"incarnation":1},
                "ability":"ability:a","controller":2}
        })
    );
    assert_eq!(
        from_str::<Error>(&to_string(&error).unwrap()).unwrap(),
        error
    );
    assert!(from_str::<ErrorContext>(r#"{"unrecognized":"authority"}"#).is_err());
}

#[test]
fn turn_and_reserved_cost_values_keep_their_serialized_contract() {
    let steps = [
        Step::Opening,
        Step::Untap,
        Step::Upkeep,
        Step::Draw,
        Step::PrecombatMain,
        Step::BeginningCombat,
        Step::DeclareAttackers,
        Step::DeclareBlockers,
        Step::CombatDamage,
        Step::EndCombat,
        Step::PostcombatMain,
        Step::End,
        Step::Cleanup,
    ];
    assert_eq!(
        to_value(steps).unwrap(),
        json!([
            "opening",
            "untap",
            "upkeep",
            "draw",
            "precombat_main",
            "beginning_combat",
            "declare_attackers",
            "declare_blockers",
            "combat_damage",
            "end_combat",
            "postcombat_main",
            "end",
            "cleanup"
        ])
    );
    for pair in steps.windows(2) {
        assert_eq!(pair[0].successor(), Some(pair[1]));
    }
    assert_eq!(Step::Cleanup.successor(), None);
    assert_eq!(Step::default(), Step::Opening);
    assert_eq!(
        to_value([Direction::Forward, Direction::Reverse]).unwrap(),
        json!(["forward", "reverse"])
    );
    assert_eq!(
        to_value([
            StackKind::Spell,
            StackKind::ActivatedAbility,
            StackKind::TriggeredAbility
        ])
        .unwrap(),
        json!(["spell", "activated_ability", "triggered_ability"])
    );
    assert_eq!(
        to_value([
            SkippableBoundary::UntapStep,
            SkippableBoundary::UpkeepStep,
            SkippableBoundary::DrawStep,
            SkippableBoundary::CombatPhase,
            SkippableBoundary::NextTurn
        ])
        .unwrap(),
        json!([
            "untap_step",
            "upkeep_step",
            "draw_step",
            "combat_phase",
            "next_turn"
        ])
    );
    assert_eq!(
        SkippableBoundary::CombatPhase.skip_target_step(),
        Some(Step::PostcombatMain)
    );
    assert!(SkippableBoundary::CombatPhase.matches_step(Step::DeclareBlockers));
    assert!(!SkippableBoundary::NextTurn.matches_step(Step::Untap));
    assert_eq!(
        to_value([
            CostSlotId::SOURCE,
            CostSlotId::CONSPIRE_TAP,
            CostSlotId::BARGAIN_SACRIFICE,
            CostSlotId::NINJUTSU_RETURN,
            CostSlotId::CASUALTY_SACRIFICE,
            CostSlotId::RANDOM_DISCARD,
            CostSlotId::SPLICE_COST,
            CostSlotId::WATERBEND,
            CostSlotId::DISCARD_HAND
        ])
        .unwrap(),
        json!([
            65535, 65534, 65533, 65532, 65531, 65530, 65529, 65528, 65527
        ])
    );
    assert_eq!(to_string(&ModeId(u16::MAX)).unwrap(), "65535");
}

#[test]
fn bounded_object_helpers_keep_identity_and_placement_behavior() {
    let pair = ChampionPairKey::new("00000000-0000-0000-0000-000000000001", 12).unwrap();
    assert_eq!(pair.line(), 12);
    let wire = r#"{"oracle":[0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,1],"line":12}"#;
    assert_eq!(to_string(&pair).unwrap(), wire);
    assert_eq!(from_str::<ChampionPairKey>(wire).unwrap(), pair);
    assert!(ChampionPairKey::new("00000000-0000-0000-0000-000000000001", 0).is_none());
    assert!(ChampionPairKey::new("not-an-oracle-id", 12).is_none());
    assert!(from_str::<ChampionPairKey>(r#"{"oracle":[0],"line":12}"#).is_err());
    assert!(LibraryPosition::FromTop(1).validate().is_err());
    assert!(LibraryPosition::FromTop(2).validate().is_ok());
    assert_eq!(LibraryPosition::FromTop(2).insertion_index(5), 4);
    assert_eq!(LibraryPosition::FromTop(usize::MAX).insertion_index(5), 0);
    assert!(ObjectKind::Token.ceases_in_zone(Zone::Graveyard));
    assert!(!ObjectKind::Copy.ceases_in_zone(Zone::Stack));
    assert!(!ObjectKind::Card.ceases_in_zone(Zone::Outside));
    assert_eq!(RoomDoor::Left.other(), RoomDoor::Right);
    assert_eq!(FaceState::Back.toggled(), FaceState::Front);
}
