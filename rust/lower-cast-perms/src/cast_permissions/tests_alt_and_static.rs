//! Unit tests for web-slinging, sneak, alternative costs, static action permissions, and W7ab conditions.

use serde_json::json;

use super::tests_core::*;
use super::tests_core::lower_cast_permission;
use super::*;

#[test]
fn web_slinging_requires_a_tapped_controlled_creature_and_verified_mana() {
    let line = "Web-slinging {W} (You may cast this spell for {W} if you also return a tapped creature you control to its owner's hand.)";
    let rec = base_record("oid", line);
    let prog = base_program("oid", line, vec![]);
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let mut ab = static_ability(
        "static:front:n1",
        "cast.cost",
        "all",
        Some("fixed-web-slinging-cast-lifecycle-v1"),
        1,
        0,
        line.chars().count() as u64,
        &[
            FIXED_CAST_LIFECYCLE_CAPABILITY_ID,
            FIXED_ZONE_CAST_LIFECYCLE_CAPABILITY_ID,
            SNEAK_COMBAT_ENTRY_CAPABILITY,
        ],
        json!({
            "handler_id": FIXED_CAST_LIFECYCLE_HANDLER_ID,
            "schema_version": 1,
            "event": "cast.cost",
            "requires_complete_card_program": true,
            "lifecycle": {
                "schema_version": 1,
                "ability_id": "ab1",
                "line_index": 0,
                "oracle_line": line,
                "kind": "web-slinging",
                "cost_text": "{W}",
                "mana_cost": mana_json(0, 1, 0, 0, 0, 0, 0)
            }
        }),
    );
    let Some(AbilityKind::CastPermission {
        permission: CastPermission::AlternateCostWithObjectCost {
            condition: AlternativeCastCondition::Always,
            object_cost,
            mana,
        },
    }) = lower_cast_permission(&ctx, &ab).unwrap() else {
        panic!("missing Web-slinging alternative");
    };
    assert_eq!(mana.colored, [1, 0, 0, 0, 0, 0]);
    assert_eq!(object_cost.count, 1);
    assert_eq!(object_cost.access, PayerAccess::ControlledBattlefield);
    assert_eq!(object_cost.operation, SelectedOperation::ReturnToOwnerHand);
    let predicate = object_cost.predicate.unwrap();
    assert_eq!(predicate.tapped, Some(true));
    assert_eq!(predicate.types_all, [CardType::Creature]);
    let old = LoweringContext::new(&rec, &prog, 5);
    assert_eq!(lower_cast_permission(&old, &ab).unwrap(), None);
    ab.handlers[0]["lifecycle"]["cost_text"] = json!("{G}");
    assert!(lower_cast_permission(&ctx, &ab).is_err());
    ab.handlers[0]["lifecycle"]["cost_text"] = json!("{W}");
    ab.handlers[0]["lifecycle"]["extra"] = json!(true);
    assert!(lower_cast_permission(&ctx, &ab).is_err());
}

#[test]
fn lowers_sneak_lifecycle_and_rejects_missing_combat_entry_cap() {
    let line = "Sneak {2}{W}{B} (You may cast this spell for {2}{W}{B} if you also return an unblocked attacker you control to hand during the declare blockers step. It enters tapped and attacking.)";
    let rec = base_record("oid", line);
    let prog = base_program("oid", line, vec![]);
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let handler = json!({
        "handler_id": FIXED_CAST_LIFECYCLE_HANDLER_ID,
        "schema_version": 1,
        "event": "cast.cost",
        "requires_complete_card_program": true,
        "lifecycle": {
            "schema_version": 1,
            "ability_id": "ab1",
            "line_index": 0,
            "oracle_line": line,
            "kind": "sneak",
            "cost_text": "{2}{W}{B}",
            "mana_cost": mana_json(2, 1, 0, 1, 0, 0, 0)
        }
    });
    let ab = static_ability(
        "static:front:n1",
        "cast.cost",
        "all",
        Some("fixed-public-cast-lifecycle-v1"),
        1,
        0,
        line.chars().count() as u64,
        &[
            FIXED_CAST_LIFECYCLE_CAPABILITY_ID,
            FIXED_ZONE_CAST_LIFECYCLE_CAPABILITY_ID,
            SNEAK_COMBAT_ENTRY_CAPABILITY,
        ],
        handler.clone(),
    );
    assert_eq!(
        lower_cast_permission(&ctx, &ab).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::Sneak {
                mana: ManaCost {
                    generic: 2,
                    colored: [1, 0, 1, 0, 0, 0],
                }
            }
        })
    );

    let missing_cap = static_ability(
        "static:front:n1",
        "cast.cost",
        "all",
        Some("fixed-public-cast-lifecycle-v1"),
        1,
        0,
        line.chars().count() as u64,
        &[
            FIXED_CAST_LIFECYCLE_CAPABILITY_ID,
            FIXED_ZONE_CAST_LIFECYCLE_CAPABILITY_ID,
        ],
        handler.clone(),
    );
    assert!(lower_cast_permission(&ctx, &missing_cap).is_err());

    let tampered_line = static_ability(
        "static:front:n1",
        "cast.cost",
        "all",
        Some("fixed-public-cast-lifecycle-v1"),
        1,
        0,
        line.chars().count() as u64,
        &[
            FIXED_CAST_LIFECYCLE_CAPABILITY_ID,
            FIXED_ZONE_CAST_LIFECYCLE_CAPABILITY_ID,
            SNEAK_COMBAT_ENTRY_CAPABILITY,
        ],
        json!({
            "handler_id": FIXED_CAST_LIFECYCLE_HANDLER_ID,
            "schema_version": 1,
            "event": "cast.cost",
            "requires_complete_card_program": true,
            "lifecycle": {
                "schema_version": 1,
                "ability_id": "ab1",
                "line_index": 0,
                "oracle_line": "Sneak {2}{W}{B}",
                "kind": "sneak",
                "cost_text": "{2}{W}{B}",
                "mana_cost": mana_json(2, 1, 0, 1, 0, 0, 0)
            }
        }),
    );
    assert!(lower_cast_permission(&ctx, &tampered_line).is_err());
}

#[test]
fn alt_cost_lowers_tier_a_and_b_and_rejects_tier_c() {
    let make_pred = |zone: &str,
                     payer_key: &str,
                     types_all: Value,
                     subtypes_all: Value,
                     colors_all: Value| {
        let mut pred = json!({
            "colors_all": colors_all,
            "colors_any": [],
            "controller": null,
            "exclude_ref": null,
            "excluded_types": [],
            "include_phased_out": false,
            "keywords_all": [],
            "known_to_actor": true,
            "owner": null,
            "subtypes_all": subtypes_all,
            "supertypes_all": [],
            "tapped": null,
            "token": null,
            "types_all": types_all,
            "types_any": [],
            "zones": [zone]
        });
        pred.as_object_mut()
            .unwrap()
            .insert(payer_key.to_string(), json!("$actor"));
        pred
    };
    let make_alt = |line: &str,
                    alt_sv: u64,
                    cond_kind: &str,
                    cost_text: Value,
                    mana: Value,
                    additional_costs: Value| {
        let rec = base_record("oid", line);
        let prog = base_program("oid", line, vec![]);
        let ab = static_ability(
            "static:front:n1",
            "cast.cost",
            "all",
            None,
            1,
            0,
            line.chars().count() as u64,
            &[FIXED_PUBLIC_ALT_COST_CAPABILITY],
            json!({
                "handler_id": FIXED_PUBLIC_ALT_COST_HANDLER_ID,
                "schema_version": 1,
                "event": "cast.cost",
                "requires_complete_card_program": true,
                "alternative_cost": {
                    "schema_version": alt_sv,
                    "ability_id": "ab1",
                    "line_index": 0,
                    "oracle_line": line,
                    "kind": "plain",
                    "condition": {
                        "schema_version": 1,
                        "kind": cond_kind,
                        "basic_land_type": null
                    },
                    "cost_text": cost_text,
                    "mana_requirements": mana,
                    "additional_costs": additional_costs
                }
            }),
        );
        (rec, prog, ab)
    };

    // Tier A: sacrifice_one (Mine Collapse)
    let (rec, prog, ab) = make_alt(
        "If it's your turn, you may sacrifice a Mountain rather than pay this spell's mana cost.",
        1,
        "your_turn",
        Value::Null,
        mana_json(0, 0, 0, 0, 0, 0, 0),
        json!([{
            "schema_version": 1,
            "kind": "zone_change",
            "operation": "sacrifice_one",
            "count": 1,
            "choice_field": "sacrifice_cards",
            "predicate": make_pred("battlefield", "controller", json!(["land"]), json!(["mountain"]), json!([]))
        }]),
    );
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let Some(AbilityKind::CastPermission {
        permission:
            CastPermission::AlternateCostWithObjectCost {
                mana,
                object_cost,
                condition,
            },
    }) = lower_cast_permission(&ctx, &ab).unwrap()
    else {
        panic!("expected AlternateCostWithObjectCost for sacrifice_one");
    };
    assert_eq!(mana, ZERO_MANA);
    assert_eq!(condition, AlternativeCastCondition::YourTurn);
    assert_eq!(object_cost.operation, SelectedOperation::Sacrifice);
    assert_eq!(object_cost.access, PayerAccess::ControlledBattlefield);
    assert_eq!(object_cost.source_relation, SourceRelation::Eligible);
    assert_eq!(object_cost.count, 1);
    let pred = object_cost.predicate.unwrap();
    assert_eq!(pred.zones, vec![Zone::Battlefield]);
    assert_eq!(pred.controller, ControllerRelation::Any);
    assert_eq!(pred.types_all, vec![CardType::Land]);
    assert_eq!(pred.subtypes_all, vec!["mountain"]);

    // Tier A: discard_one (Abolish)
    let (rec, prog, ab) = make_alt(
        "You may discard a Plains card rather than pay this spell's mana cost.",
        1,
        "always",
        Value::Null,
        mana_json(0, 0, 0, 0, 0, 0, 0),
        json!([{
            "schema_version": 1,
            "kind": "zone_change",
            "operation": "discard_one",
            "count": 1,
            "choice_field": "discard_cards",
            "predicate": make_pred("hand", "owner", json!([]), json!(["plains"]), json!([]))
        }]),
    );
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let Some(AbilityKind::CastPermission {
        permission:
            CastPermission::AlternateCostWithObjectCost {
                mana,
                object_cost,
                condition,
            },
    }) = lower_cast_permission(&ctx, &ab).unwrap()
    else {
        panic!("expected AlternateCostWithObjectCost for discard_one");
    };
    assert_eq!(mana, ZERO_MANA);
    assert_eq!(condition, AlternativeCastCondition::Always);
    assert_eq!(object_cost.operation, SelectedOperation::Discard);
    assert_eq!(object_cost.access, PayerAccess::OwnHand);
    assert_eq!(object_cost.source_relation, SourceRelation::Another);
    assert_eq!(object_cost.predicate.unwrap().subtypes_all, vec!["plains"]);

    // Tier A: exile_one_from_graveyard with mana (Stalwart Valkyrie)
    let (rec, prog, ab) = make_alt(
        "You may pay {1}{W} and exile a creature card from your graveyard rather than pay this spell's mana cost.",
        1,
        "always",
        json!("{1}{W}"),
        mana_json(1, 1, 0, 0, 0, 0, 0),
        json!([{
            "schema_version": 1,
            "kind": "zone_change",
            "operation": "exile_one_from_graveyard",
            "count": 1,
            "choice_field": "exile_cards",
            "predicate": make_pred("graveyard", "owner", json!(["creature"]), json!([]), json!([]))
        }]),
    );
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let Some(AbilityKind::CastPermission {
        permission:
            CastPermission::AlternateCostWithObjectCost {
                mana,
                object_cost,
                condition,
            },
    }) = lower_cast_permission(&ctx, &ab).unwrap()
    else {
        panic!("expected AlternateCostWithObjectCost for exile_one_from_graveyard");
    };
    assert_eq!(
        mana,
        ManaCost {
            generic: 1,
            colored: [1, 0, 0, 0, 0, 0],
        }
    );
    assert_eq!(condition, AlternativeCastCondition::Always);
    assert_eq!(object_cost.operation, SelectedOperation::Exile);
    assert_eq!(object_cost.access, PayerAccess::OwnGraveyard);
    assert_eq!(object_cost.source_relation, SourceRelation::Another);
    assert_eq!(
        object_cost.predicate.unwrap().types_all,
        vec![CardType::Creature]
    );

    // Tier B: exile_one_from_hand (Force of Rage)
    let (rec, prog, ab) = make_alt(
        "If it's not your turn, you may exile a red card from your hand rather than pay this spell's mana cost.",
        1,
        "not_your_turn",
        Value::Null,
        mana_json(0, 0, 0, 0, 0, 0, 0),
        json!([{
            "schema_version": 1,
            "kind": "zone_change",
            "operation": "exile_one_from_hand",
            "count": 1,
            "choice_field": "exile_cards",
            "predicate": make_pred("hand", "owner", json!([]), json!([]), json!(["R"]))
        }]),
    );
    let ctx = LoweringContext::new(&rec, &prog, 6);
    let Some(AbilityKind::CastPermission {
        permission:
            CastPermission::AlternateCostWithObjectCost {
                mana,
                object_cost,
                condition,
            },
    }) = lower_cast_permission(&ctx, &ab).unwrap()
    else {
        panic!("expected AlternateCostWithObjectCost for exile_one_from_hand");
    };
    assert_eq!(mana, ZERO_MANA);
    assert_eq!(condition, AlternativeCastCondition::NotYourTurn);
    assert_eq!(object_cost.operation, SelectedOperation::Exile);
    assert_eq!(object_cost.access, PayerAccess::OwnHand);
    assert_eq!(object_cost.source_relation, SourceRelation::Another);
    let pred = object_cost.predicate.unwrap();
    assert_eq!(pred.zones, vec![Zone::Hand]);
    assert_eq!(pred.colors_all, vec![ManaColor::Red]);

    // Tier A: return_one_to_owner_hand (Gush / Daze / Borderposts)
    let (rec, prog, ab) = make_alt(
        "You may return an Island you control to its owner's hand rather than pay this spell's mana cost.",
        1,
        "always",
        Value::Null,
        mana_json(0, 0, 0, 0, 0, 0, 0),
        json!([{
            "schema_version": 1,
            "kind": "zone_change",
            "operation": "return_one_to_owner_hand",
            "count": 1,
            "choice_field": "return_cards",
            "predicate": make_pred("battlefield", "controller", json!(["land"]), json!(["island"]), json!([]))
        }]),
    );
    let Some(AbilityKind::CastPermission {
        permission:
            CastPermission::AlternateCostWithObjectCost {
                mana,
                object_cost,
                condition,
            },
    }) = lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &ab).unwrap()
    else {
        panic!("expected AlternateCostWithObjectCost for return_one_to_owner_hand");
    };
    assert_eq!(mana, ZERO_MANA);
    assert_eq!(condition, AlternativeCastCondition::Always);
    assert_eq!(object_cost.operation, SelectedOperation::ReturnToOwnerHand);
    assert_eq!(object_cost.access, PayerAccess::ControlledBattlefield);
    assert_eq!(object_cost.source_relation, SourceRelation::Eligible);
    assert_eq!(object_cost.count, 1);
    let pred = object_cost.predicate.unwrap();
    assert_eq!(pred.zones, vec![Zone::Battlefield]);
    assert_eq!(pred.controller, ControllerRelation::Any);
    assert_eq!(pred.types_all, vec![CardType::Land]);
    assert_eq!(pred.subtypes_all, vec!["island".to_string()]);

    // Tier C fail-closed: Shoal (sv=2), FoW (sv=3/len=2), Sephara (sv=4), Foil (sv=11)

    let (rec, prog, ab) = make_alt(
        "You may exile a white card with mana value X from your hand rather than pay this spell's mana cost.",
        2,
        "always",
        Value::Null,
        mana_json(0, 0, 0, 0, 0, 0, 0),
        json!([{
            "schema_version": 1,
            "kind": "zone_change",
            "operation": "exile_one_from_hand",
            "count": 1,
            "choice_field": "exile_cards",
            "predicate": make_pred("hand", "owner", json!([]), json!([]), json!(["W"]))
        }]),
    );
    assert!(lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &ab).is_err());

    let (rec, prog, ab) = make_alt(
        "You may pay 1 life and exile a blue card from your hand rather than pay this spell's mana cost.",
        3,
        "always",
        Value::Null,
        mana_json(0, 0, 0, 0, 0, 0, 0),
        json!([
            { "schema_version": 1, "kind": "fixed_life_payment", "amount": 1 },
            {
                "schema_version": 1,
                "kind": "zone_change",
                "operation": "exile_one_from_hand",
                "count": 1,
                "choice_field": "exile_cards",
                "predicate": make_pred("hand", "owner", json!([]), json!([]), json!(["U"]))
            }
        ]),
    );
    assert!(lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &ab).is_err());

    let (rec, prog, ab) = make_alt(
        "You may pay {W} and tap four untapped creatures you control with flying rather than pay this spell's mana cost.",
        4,
        "always",
        json!("{W}"),
        mana_json(0, 1, 0, 0, 0, 0, 0),
        json!([{ "schema_version": 1, "kind": "fixed_tap", "count": 4 }]),
    );
    assert!(lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &ab).is_err());

    let (rec, prog, ab) = make_alt(
        "You may discard an Island card and another card rather than pay this spell's mana cost.",
        1,
        "always",
        Value::Null,
        mana_json(0, 0, 0, 0, 0, 0, 0),
        json!([{
            "schema_version": 11,
            "kind": "zone_change",
            "operation": "discard_one",
            "count": 2,
            "choice_field": "discard_cards",
            "island_pair": true,
            "predicate": make_pred("hand", "owner", json!([]), json!([]), json!([]))
        }]),
    );
    assert!(lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &ab).is_err());

    // Non-zero mana with null cost_text and wrong payer/known_to_actor stay rejected
    let (rec, prog, ab) = make_alt(
        "You may sacrifice a Mountain rather than pay this spell's mana cost.",
        1,
        "always",
        Value::Null,
        mana_json(1, 0, 0, 0, 0, 0, 0),
        json!([{
            "schema_version": 1,
            "kind": "zone_change",
            "operation": "sacrifice_one",
            "count": 1,
            "choice_field": "sacrifice_cards",
            "predicate": make_pred("battlefield", "controller", json!(["land"]), json!(["mountain"]), json!([]))
        }]),
    );
    assert!(lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &ab).is_err());

    let mut bad_pred = make_pred(
        "battlefield",
        "controller",
        json!(["land"]),
        json!(["mountain"]),
        json!([]),
    );
    bad_pred["known_to_actor"] = json!(false);
    let (rec, prog, ab) = make_alt(
        "You may sacrifice a Mountain rather than pay this spell's mana cost.",
        1,
        "always",
        Value::Null,
        mana_json(0, 0, 0, 0, 0, 0, 0),
        json!([{
            "schema_version": 1,
            "kind": "zone_change",
            "operation": "sacrifice_one",
            "count": 1,
            "choice_field": "sacrifice_cards",
            "predicate": bad_pred
        }]),
    );
    assert!(lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &ab).is_err());
}

#[test]
fn lowers_static_action_permissions_and_fails_closed() {
    let text = "Static action permission test line.";
    let rec = base_record("oid", text);
    let prog = base_program("oid", text, vec![]);
    let ctx_v5 = LoweringContext::new(&rec, &prog, 5);
    let ctx_v6 = LoweringContext::new(&rec, &prog, 6);
    let len = text.len() as u64;

    let make = |zone: &str, caps: &[&str], handler: Value| {
        static_ability(
            "static:front:n1",
            ACTION_PERMISSION_EVENT,
            zone,
            None,
            1,
            0,
            len,
            caps,
            handler,
        )
    };

    // 1. library-top-visibility (all 3 admitted corpus shapes)
    for (scope_str, vis_str, expected_scope, expected_vis) in [
        (
            "controller",
            "controller",
            LibraryTopScope::Controller,
            LibraryTopVisibility::Controller,
        ),
        (
            "controller",
            "public",
            LibraryTopScope::Controller,
            LibraryTopVisibility::Public,
        ),
        (
            "all_players",
            "public",
            LibraryTopScope::AllPlayers,
            LibraryTopVisibility::Public,
        ),
    ] {
        let ab = make(
            "battlefield",
            &[LIBRARY_TOP_VISIBILITY_CAPABILITY],
            json!({
                "event": "action.permission",
                "handler_id": HANDLER_LIBRARY_TOP_VISIBILITY,
                "schema_version": 1,
                "scope": scope_str,
                "visibility": vis_str
            }),
        );
        assert_eq!(
            lower_static_action_permission(&ctx_v6, &ab).unwrap(),
            Some(StaticActionPermission::LibraryTopVisibility {
                scope: expected_scope,
                visibility: expected_vis,
            })
        );
        // schema_version < 6 returns Ok(None)
        assert_eq!(lower_static_action_permission(&ctx_v5, &ab).unwrap(), None);
    }

    // 2. additional-land-play (amount 1 and amount 2)
    for amount in [1u32, 2u32] {
        let ab = make(
            "battlefield",
            &[ADDITIONAL_LAND_PLAY_CAPABILITY],
            json!({
                "amount": amount,
                "event": "action.permission",
                "handler_id": HANDLER_ADDITIONAL_LAND_PLAY,
                "schema_version": 1
            }),
        );
        assert_eq!(
            lower_static_action_permission(&ctx_v6, &ab).unwrap(),
            Some(StaticActionPermission::AdditionalLandPlay {
                scope: LandPlayScope::Controller,
                amount,
            })
        );
    }

    // 3. additional-land-play.all-players
    let all_lands_ab = make(
        "battlefield",
        &[ADDITIONAL_LAND_PLAY_ALL_PLAYERS_CAPABILITY],
        json!({
            "amount": 1,
            "event": "action.permission",
            "handler_id": HANDLER_ADDITIONAL_LAND_PLAY_ALL_PLAYERS,
            "schema_version": 1
        }),
    );
    assert_eq!(
        lower_static_action_permission(&ctx_v6, &all_lands_ab).unwrap(),
        Some(StaticActionPermission::AdditionalLandPlay {
            scope: LandPlayScope::AllPlayers,
            amount: 1,
        })
    );

    // 4. opening-hand-battlefield (active_zone = hand)
    let leyline_ab = make(
        "hand",
        &[OPENING_HAND_BATTLEFIELD_CAPABILITY],
        json!({
            "event": "action.permission",
            "handler_id": HANDLER_OPENING_HAND_BATTLEFIELD,
            "permission": "opening_hand_battlefield",
            "requires_complete_card_program": true,
            "schema_version": 1
        }),
    );
    assert_eq!(
        lower_static_action_permission(&ctx_v6, &leyline_ab).unwrap(),
        Some(StaticActionPermission::OpeningHandBattlefield {
            requires_complete_card_program: true,
        })
    );

    // 5. land-play-own-graveyard
    let crucible_ab = make(
        "battlefield",
        &[LAND_PLAY_OWN_GRAVEYARD_CAPABILITY],
        json!({
            "event": "action.permission",
            "handler_id": HANDLER_LAND_PLAY_OWN_GRAVEYARD,
            "permission": "land_play_from_own_graveyard",
            "schema_version": 1
        }),
    );
    assert_eq!(
        lower_static_action_permission(&ctx_v6, &crucible_ab).unwrap(),
        Some(StaticActionPermission::LandPlayOwnGraveyard)
    );

    // Unrelated handler returns Ok(None)
    let unrelated = make(
        "battlefield",
        &["unrelated.cap"],
        json!({
            "event": "action.permission",
            "handler_id": "permission.action.other.v1",
            "schema_version": 1
        }),
    );
    assert_eq!(
        lower_static_action_permission(&ctx_v6, &unrelated).unwrap(),
        None
    );

    // Fail-closed rejections:
    // - validate_static_permission: all_players + controller visibility
    let bad_vis = make(
        "battlefield",
        &[LIBRARY_TOP_VISIBILITY_CAPABILITY],
        json!({
            "event": "action.permission",
            "handler_id": HANDLER_LIBRARY_TOP_VISIBILITY,
            "schema_version": 1,
            "scope": "all_players",
            "visibility": "controller"
        }),
    );
    assert!(lower_static_action_permission(&ctx_v6, &bad_vis).is_err());

    // - unknown scope / visibility
    let bad_scope = make(
        "battlefield",
        &[LIBRARY_TOP_VISIBILITY_CAPABILITY],
        json!({
            "event": "action.permission",
            "handler_id": HANDLER_LIBRARY_TOP_VISIBILITY,
            "schema_version": 1,
            "scope": "opponent",
            "visibility": "public"
        }),
    );
    assert!(lower_static_action_permission(&ctx_v6, &bad_scope).is_err());

    // - validate_static_permission: amount == 0, negative, string, overflow
    for bad_amount in [json!(0), json!(-1), json!("1"), json!(4294967296u64)] {
        let ab = make(
            "battlefield",
            &[ADDITIONAL_LAND_PLAY_CAPABILITY],
            json!({
                "amount": bad_amount,
                "event": "action.permission",
                "handler_id": HANDLER_ADDITIONAL_LAND_PLAY,
                "schema_version": 1
            }),
        );
        assert!(lower_static_action_permission(&ctx_v6, &ab).is_err());
    }

    // - validate_static_permission: requires_complete_card_program == false
    let bad_leyline_flag = make(
        "hand",
        &[OPENING_HAND_BATTLEFIELD_CAPABILITY],
        json!({
            "event": "action.permission",
            "handler_id": HANDLER_OPENING_HAND_BATTLEFIELD,
            "permission": "opening_hand_battlefield",
            "requires_complete_card_program": false,
            "schema_version": 1
        }),
    );
    assert!(lower_static_action_permission(&ctx_v6, &bad_leyline_flag).is_err());

    // - wrong active_zone for opening-hand-battlefield
    let bad_leyline_zone = make(
        "battlefield",
        &[OPENING_HAND_BATTLEFIELD_CAPABILITY],
        json!({
            "event": "action.permission",
            "handler_id": HANDLER_OPENING_HAND_BATTLEFIELD,
            "permission": "opening_hand_battlefield",
            "requires_complete_card_program": true,
            "schema_version": 1
        }),
    );
    assert!(lower_static_action_permission(&ctx_v6, &bad_leyline_zone).is_err());

    // - wrong permission string for opening-hand-battlefield and land-play-own-graveyard
    let bad_leyline_perm = make(
        "hand",
        &[OPENING_HAND_BATTLEFIELD_CAPABILITY],
        json!({
            "event": "action.permission",
            "handler_id": HANDLER_OPENING_HAND_BATTLEFIELD,
            "permission": "wrong_perm",
            "requires_complete_card_program": true,
            "schema_version": 1
        }),
    );
    assert!(lower_static_action_permission(&ctx_v6, &bad_leyline_perm).is_err());

    let bad_gy_perm = make(
        "battlefield",
        &[LAND_PLAY_OWN_GRAVEYARD_CAPABILITY],
        json!({
            "event": "action.permission",
            "handler_id": HANDLER_LAND_PLAY_OWN_GRAVEYARD,
            "permission": "land_play_from_any_graveyard",
            "schema_version": 1
        }),
    );
    assert!(lower_static_action_permission(&ctx_v6, &bad_gy_perm).is_err());

    // - extra key, missing key, wrong descriptor schema_version, missing capability, wrong event
    let extra_key = make(
        "battlefield",
        &[LAND_PLAY_OWN_GRAVEYARD_CAPABILITY],
        json!({
            "event": "action.permission",
            "handler_id": HANDLER_LAND_PLAY_OWN_GRAVEYARD,
            "permission": "land_play_from_own_graveyard",
            "schema_version": 1,
            "extra": true
        }),
    );
    assert!(lower_static_action_permission(&ctx_v6, &extra_key).is_err());

    let missing_key = make(
        "battlefield",
        &[LAND_PLAY_OWN_GRAVEYARD_CAPABILITY],
        json!({
            "event": "action.permission",
            "handler_id": HANDLER_LAND_PLAY_OWN_GRAVEYARD,
            "permission": "land_play_from_own_graveyard"
        }),
    );
    assert!(lower_static_action_permission(&ctx_v6, &missing_key).is_err());

    let bad_ver = make(
        "battlefield",
        &[LAND_PLAY_OWN_GRAVEYARD_CAPABILITY],
        json!({
            "event": "action.permission",
            "handler_id": HANDLER_LAND_PLAY_OWN_GRAVEYARD,
            "permission": "land_play_from_own_graveyard",
            "schema_version": 2
        }),
    );
    assert!(lower_static_action_permission(&ctx_v6, &bad_ver).is_err());

    let missing_cap = make(
        "battlefield",
        &[],
        json!({
            "event": "action.permission",
            "handler_id": HANDLER_LAND_PLAY_OWN_GRAVEYARD,
            "permission": "land_play_from_own_graveyard",
            "schema_version": 1
        }),
    );
    assert!(lower_static_action_permission(&ctx_v6, &missing_cap).is_err());

    let bad_event = make(
        "battlefield",
        &[LAND_PLAY_OWN_GRAVEYARD_CAPABILITY],
        json!({
            "event": "cast.permission",
            "handler_id": HANDLER_LAND_PLAY_OWN_GRAVEYARD,
            "permission": "land_play_from_own_graveyard",
            "schema_version": 1
        }),
    );
    assert!(lower_static_action_permission(&ctx_v6, &bad_event).is_err());

    // - multi-handler carrier (Radha, Heart of Keld) fails closed
    let mut multi_ab = make(
        "battlefield",
        &[
            LIBRARY_TOP_VISIBILITY_CAPABILITY,
            LIBRARY_TOP_ACTION_CAPABILITY,
        ],
        json!({
            "event": "action.permission",
            "handler_id": HANDLER_LIBRARY_TOP_VISIBILITY,
            "schema_version": 1,
            "scope": "controller",
            "visibility": "controller"
        }),
    );
    multi_ab.handlers.push(json!({
        "event": "action.permission",
        "handler_id": LIBRARY_TOP_ACTION_HANDLER_ID,
        "schema_version": 1,
        "land_queries": [],
        "spell_queries": []
    }));
    assert!(lower_static_action_permission(&ctx_v6, &multi_ab).is_err());
}

#[test]
fn lowers_controlled_commander_and_controls_basic_land_type_conditions() {
    let make_alt_cond = |line: &str, cond: Value, cost_text: Value, additional_costs: Value| {
        let rec = base_record("oid", line);
        let prog = base_program("oid", line, vec![]);
        let ab = static_ability(
            "static:front:n1",
            "cast.cost",
            "all",
            None,
            1,
            0,
            line.chars().count() as u64,
            &[FIXED_PUBLIC_ALT_COST_CAPABILITY],
            json!({
                "handler_id": FIXED_PUBLIC_ALT_COST_HANDLER_ID,
                "schema_version": 1,
                "event": "cast.cost",
                "requires_complete_card_program": true,
                "alternative_cost": {
                    "schema_version": 1,
                    "ability_id": "ab1",
                    "line_index": 0,
                    "oracle_line": line,
                    "kind": "plain",
                    "condition": cond,
                    "cost_text": cost_text,
                    "mana_requirements": mana_json(0, 0, 0, 0, 0, 0, 0),
                    "additional_costs": additional_costs
                }
            }),
        );
        (rec, prog, ab)
    };

    // Deadly Rollick: controlled_commander (corpus v2 payload with null land fields)
    let (rec, prog, ab) = make_alt_cond(
        "If you control a commander, you may cast this spell without paying its mana cost.",
        json!({
            "schema_version": 2,
            "kind": "controlled_commander",
            "basic_land_type": null,
            "opponent_basic_land_type": null
        }),
        json!("{0}"),
        json!([]),
    );
    let Some(AbilityKind::CastPermission {
        permission: CastPermission::AlternativeFixedMana { mana, condition },
    }) = lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &ab).unwrap()
    else {
        panic!("expected AlternativeFixedMana for Deadly Rollick");
    };
    assert_eq!(mana, ZERO_MANA);
    assert_eq!(condition, AlternativeCastCondition::ControlledCommander);

    // controlled_commander with wrong schema_version (v1) fails closed
    let (rec, prog, ab) = make_alt_cond(
        "If you control a commander, you may cast this spell without paying its mana cost.",
        json!({
            "schema_version": 1,
            "kind": "controlled_commander",
            "basic_land_type": null
        }),
        json!("{0}"),
        json!([]),
    );
    assert!(lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &ab).is_err());

    // Snuff Out condition: controls_basic_land_type: "Swamp" (fixed mana path)
    let (rec, prog, ab) = make_alt_cond(
        "If you control a Swamp, you may pay 4 life rather than pay this spell's mana cost.",
        json!({
            "schema_version": 1,
            "kind": "controls_basic_land_type",
            "basic_land_type": "Swamp"
        }),
        json!("{0}"),
        json!([]),
    );
    let Some(AbilityKind::CastPermission {
        permission: CastPermission::AlternativeFixedMana { mana, condition },
    }) = lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &ab).unwrap()
    else {
        panic!("expected AlternativeFixedMana for controls_basic_land_type");
    };
    assert_eq!(mana, ZERO_MANA);
    assert_eq!(
        condition,
        AlternativeCastCondition::ControlsBasicLandType {
            subtype: "Swamp".to_string(),
        }
    );

    // controls_basic_land_type on lower_alternative_with_object_cost path
    let (rec, prog, ab) = make_alt_cond(
        "If you control a Swamp, you may sacrifice a creature rather than pay this spell's mana cost.",
        json!({
            "schema_version": 1,
            "kind": "controls_basic_land_type",
            "basic_land_type": "swamp"
        }),
        Value::Null,
        json!([{
            "schema_version": 1,
            "kind": "zone_change",
            "operation": "sacrifice_one",
            "count": 1,
            "choice_field": "sacrifice_cards",
            "predicate": {
                "colors_all": [],
                "colors_any": [],
                "controller": "$actor",
                "exclude_ref": null,
                "excluded_types": [],
                "include_phased_out": false,
                "keywords_all": [],
                "known_to_actor": true,
                "owner": null,
                "subtypes_all": [],
                "supertypes_all": [],
                "tapped": null,
                "token": null,
                "types_all": ["creature"],
                "types_any": [],
                "zones": ["battlefield"]
            }
        }]),
    );
    let Some(AbilityKind::CastPermission {
        permission:
            CastPermission::AlternateCostWithObjectCost {
                mana,
                object_cost,
                condition,
            },
    }) = lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &ab).unwrap()
    else {
        panic!("expected AlternateCostWithObjectCost for controls_basic_land_type");
    };
    assert_eq!(mana, ZERO_MANA);
    assert_eq!(object_cost.operation, SelectedOperation::Sacrifice);
    assert_eq!(
        condition,
        AlternativeCastCondition::ControlsBasicLandType {
            subtype: "swamp".to_string(),
        }
    );

    // Empty / whitespace-only basic_land_type rejected
    for bad_land in ["", "   "] {
        let (rec, prog, ab) = make_alt_cond(
            "If you control a Swamp, you may pay 4 life rather than pay this spell's mana cost.",
            json!({
                "schema_version": 1,
                "kind": "controls_basic_land_type",
                "basic_land_type": bad_land
            }),
            json!("{0}"),
            json!([]),
        );
        assert!(lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &ab).is_err());
    }

    // Mogg Salvage condition: land_pair (mountain / island)
    let (rec, prog, ab) = make_alt_cond(
        "If an opponent controls an Island and you control a Mountain, you may cast this spell without paying its mana cost.",
        json!({
            "schema_version": 2,
            "kind": "land_pair",
            "basic_land_type": "mountain",
            "opponent_basic_land_type": "island"
        }),
        json!("{0}"),
        json!([]),
    );
    let Some(AbilityKind::CastPermission {
        permission: CastPermission::AlternativeFixedMana { mana, condition },
    }) = lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &ab).unwrap()
    else {
        panic!("expected AlternativeFixedMana for Mogg Salvage land_pair");
    };
    assert_eq!(mana, ZERO_MANA);
    assert_eq!(
        condition,
        AlternativeCastCondition::LandPair {
            basic_land_type: "mountain".to_string(),
            opponent_basic_land_type: "island".to_string(),
        }
    );

    // land_pair with wrong schema_version (v1) rejected
    let (rec, prog, ab) = make_alt_cond(
        "If an opponent controls an Island and you control a Mountain, you may cast this spell without paying its mana cost.",
        json!({
            "schema_version": 1,
            "kind": "land_pair",
            "basic_land_type": "mountain",
            "opponent_basic_land_type": "island"
        }),
        json!("{0}"),
        json!([]),
    );
    assert!(lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &ab).is_err());

    // land_pair with empty / whitespace-only / untrimmed land types rejected
    for (basic, opponent) in [
        ("", "island"),
        ("   ", "island"),
        (" mountain ", "island"),
        ("mountain", ""),
        ("mountain", "   "),
        ("mountain", " island "),
    ] {
        let (rec, prog, ab) = make_alt_cond(
            "If an opponent controls an Island and you control a Mountain, you may cast this spell without paying its mana cost.",
            json!({
                "schema_version": 2,
                "kind": "land_pair",
                "basic_land_type": basic,
                "opponent_basic_land_type": opponent
            }),
            json!("{0}"),
            json!([]),
        );
        assert!(lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &ab).is_err());
    }
}

#[test]
fn lowers_aurelias_vindicator_disguise_variable_x_and_keeps_morph_fail_closed() {
    let text = "Disguise {X}{3}{W}";
    let rec = base_record("oid", text);
    let prog = base_program("oid", text, vec![]);
    let ctx = LoweringContext::new(&rec, &prog, 6);

    let disguise_var_x = static_ability(
        "static:front:n1",
        "disguise.action",
        "all",
        None,
        1,
        0,
        text.chars().count() as u64,
        &["casting.disguise.variable_x"],
        json!({
            "handler_id": VARIABLE_X_DISGUISE_HANDLER_ID,
            "schema_version": 1,
            "event": "disguise.action",
            "requires_complete_card_program": true,
            "face_down_method": {
                "schema_version": 4,
                "method": "disguise",
                "requirements": mana_json(3, 1, 0, 0, 0, 0, 0),
                "x_symbols": 1
            }
        }),
    );
    assert_eq!(
        lower_cast_permission(&ctx, &disguise_var_x).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::Disguise {
                mana: ManaCost {
                    generic: 3,
                    colored: [1, 0, 0, 0, 0, 0],
                },
                extended_mana: Some(ExtendedManaCost {
                    symbols: vec![],
                    x_count: 1,
                }),
            },
        })
    );

    let morph_var_x = static_ability(
        "static:front:n1",
        "morph.action",
        "all",
        None,
        1,
        0,
        text.chars().count() as u64,
        &["casting.morph.variable_x"],
        json!({
            "handler_id": VARIABLE_X_MORPH_HANDLER_ID,
            "schema_version": 1,
            "event": "morph.action",
            "requires_complete_card_program": true,
            "morph": {
                "schema_version": 4,
                "requirements": mana_json(0, 0, 0, 0, 1, 0, 0),
                "x_symbols": 1
            }
        }),
    );
    assert!(
        lower_cast_permission(&ctx, &morph_var_x)
            .unwrap_err()
            .message
            .contains("Variable-X")
    );

    let megamorph_var_x = static_ability(
        "static:front:n1",
        "megamorph.action",
        "all",
        None,
        1,
        0,
        text.chars().count() as u64,
        &["casting.megamorph.variable_x"],
        json!({
            "handler_id": VARIABLE_X_MEGAMORPH_HANDLER_ID,
            "schema_version": 1,
            "event": "megamorph.action",
            "requires_complete_card_program": true,
            "face_down_method": {
                "schema_version": 4,
                "method": "megamorph",
                "requirements": mana_json(0, 0, 0, 0, 1, 0, 0),
                "x_symbols": 1
            }
        }),
    );
    assert!(
        lower_cast_permission(&ctx, &megamorph_var_x)
            .unwrap_err()
            .message
            .contains("Variable-X")
    );

    let zero_mana = ManaCost {
        generic: 0,
        colored: [0; 6],
    };
    let mk_nonmana_morph = |kind: &str, count: u64, color: Value, subtype: Value| {
        static_ability(
            "static:front:n1",
            "morph.action",
            "all",
            None,
            1,
            0,
            text.chars().count() as u64,
            &["casting.morph.fixed_nonmana"],
            json!({
                "handler_id": NONMANA_MORPH_HANDLER_ID,
                "schema_version": 1,
                "event": "morph.action",
                "requires_complete_card_program": true,
                "morph": {
                    "schema_version": 3,
                    "requirements": mana_json(0, 0, 0, 0, 0, 0, 0),
                    "nonmana_cost": {
                        "schema_version": 1,
                        "kind": kind,
                        "count": count,
                        "color": color,
                        "subtype": subtype
                    }
                }
            }),
        )
    };

    // Putrid Raptor: Discard a Zombie card.
    let putrid = mk_nonmana_morph("discard", 1, Value::Null, json!("zombie"));
    assert_eq!(
        lower_cast_permission(&ctx, &putrid).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::Morph {
                mana: zero_mana,
                additional_costs: vec![MorphAdditionalCost::Selected {
                    term: SelectedCost {
                        operation: SelectedOperation::Discard,
                        access: PayerAccess::OwnHand,
                        source_relation: SourceRelation::Eligible,
                        count: 1,
                        predicate: Some(ObjectPredicate {
                            zones: vec![Zone::Hand],
                            subtypes_all: vec!["zombie".into()],
                            ..ObjectPredicate::default()
                        }),
                    },
                }],
            },
        })
    );

    // Gathan Raiders: Discard a card.
    let raiders = mk_nonmana_morph("discard", 1, Value::Null, Value::Null);
    assert_eq!(
        lower_cast_permission(&ctx, &raiders).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::Morph {
                mana: zero_mana,
                additional_costs: vec![MorphAdditionalCost::Selected {
                    term: SelectedCost {
                        operation: SelectedOperation::Discard,
                        access: PayerAccess::OwnHand,
                        source_relation: SourceRelation::Eligible,
                        count: 1,
                        predicate: None,
                    },
                }],
            },
        })
    );

    // Fathom Seer: Return two Islands you control to their owner's hand.
    let fathom = mk_nonmana_morph("return", 2, Value::Null, json!("island"));
    assert_eq!(
        lower_cast_permission(&ctx, &fathom).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::Morph {
                mana: zero_mana,
                additional_costs: vec![MorphAdditionalCost::Selected {
                    term: SelectedCost {
                        operation: SelectedOperation::ReturnToOwnerHand,
                        access: PayerAccess::ControlledBattlefield,
                        source_relation: SourceRelation::Eligible,
                        count: 2,
                        predicate: Some(ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            subtypes_all: vec!["island".into()],
                            ..ObjectPredicate::default()
                        }),
                    },
                }],
            },
        })
    );

    // Watcher of the Roost: Reveal a white card in your hand.
    let watcher = mk_nonmana_morph("reveal", 1, json!("W"), Value::Null);
    assert_eq!(
        lower_cast_permission(&ctx, &watcher).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::Morph {
                mana: zero_mana,
                additional_costs: vec![MorphAdditionalCost::RevealFromHand {
                    count: 1,
                    predicate: Some(ObjectPredicate {
                        zones: vec![Zone::Hand],
                        colors_any: vec![ManaColor::White],
                        ..ObjectPredicate::default()
                    }),
                }],
            },
        })
    );

    // Zombie Cutthroat: Pay 5 life.
    let cutthroat = mk_nonmana_morph("life", 5, Value::Null, Value::Null);
    assert_eq!(
        lower_cast_permission(&ctx, &cutthroat).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::Morph {
                mana: zero_mana,
                additional_costs: vec![MorphAdditionalCost::LifePayment { amount: 5 }],
            },
        })
    );

    // Reject missing nonmana_cost, zero count, bad kind, color filter on life, and colorless reveal.
    let missing_nonmana = static_ability(
        "static:front:n1",
        "morph.action",
        "all",
        None,
        1,
        0,
        text.chars().count() as u64,
        &["casting.morph.fixed_nonmana"],
        json!({
            "handler_id": NONMANA_MORPH_HANDLER_ID,
            "schema_version": 1,
            "event": "morph.action",
            "requires_complete_card_program": true,
            "morph": {
                "schema_version": 3,
                "requirements": mana_json(0, 0, 0, 0, 0, 0, 0)
            }
        }),
    );
    assert!(lower_cast_permission(&ctx, &missing_nonmana).is_err());
    assert!(lower_cast_permission(&ctx, &mk_nonmana_morph("discard", 0, Value::Null, Value::Null)).is_err());
    assert!(lower_cast_permission(&ctx, &mk_nonmana_morph("sacrifice", 1, Value::Null, Value::Null)).is_err());
    assert!(lower_cast_permission(&ctx, &mk_nonmana_morph("life", 5, json!("B"), Value::Null)).is_err());
    assert!(lower_cast_permission(&ctx, &mk_nonmana_morph("reveal", 1, json!("C"), Value::Null)).is_err());
}

#[test]
fn lowers_unqualified_library_top_spell_queries_and_rejects_qualified() {
    let text = "You may play lands and cast spells from the top of your library.";
    let rec = base_record("oid", text);
    let prog = base_program("oid", text, vec![]);
    let ctx = LoweringContext::new(&rec, &prog, 6);

    let mk_query =
        |types_all: Value, excluded_types: Value, subtypes_all: Value, keywords_all: Value| {
            json!({
                "colors_all": [],
                "colors_any": [],
                "controller": null,
                "exclude_ref": null,
                "excluded_types": excluded_types,
                "include_phased_out": false,
                "keywords_all": keywords_all,
                "known_to_actor": null,
                "owner": null,
                "subtypes_all": subtypes_all,
                "supertypes_all": [],
                "tapped": null,
                "token": null,
                "types_all": types_all,
                "types_any": [],
                "zones": []
            })
        };
    let land_q = mk_query(json!(["land"]), json!([]), json!([]), json!([]));
    let nonland_q = mk_query(json!([]), json!(["land"]), json!([]), json!([]));
    let creature_q = mk_query(json!(["creature"]), json!(["land"]), json!([]), json!([]));
    let artifact_q = mk_query(json!(["artifact"]), json!(["land"]), json!([]), json!([]));

    let mk_ab = |land_queries: Value, spell_queries: Value| {
        static_ability(
            "static:front:n1",
            "action.permission",
            "battlefield",
            Some("play-and-cast-library-top-v1"),
            1,
            0,
            text.len() as u64,
            &[LIBRARY_TOP_ACTION_CAPABILITY],
            json!({
                "event": "action.permission",
                "handler_id": LIBRARY_TOP_ACTION_HANDLER_ID,
                "land_queries": land_queries,
                "schema_version": 1,
                "spell_queries": spell_queries
            }),
        )
    };

    assert_eq!(
        lower_cast_permission(
            &ctx,
            &mk_ab(json!([land_q.clone()]), json!([nonland_q.clone()]))
        )
        .unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::PlayFromTopOfLibrary {
                filter: TopOfLibraryFilter::Any
            }
        })
    );
    assert_eq!(
        lower_cast_permission(&ctx, &mk_ab(json!([]), json!([nonland_q]))).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::PlayFromTopOfLibrary {
                filter: TopOfLibraryFilter::Nonland
            }
        })
    );
    assert_eq!(
        lower_cast_permission(&ctx, &mk_ab(json!([]), json!([creature_q.clone()]))).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::PlayFromTopOfLibrary {
                filter: TopOfLibraryFilter::CardType {
                    card_type: CardType::Creature
                }
            }
        })
    );
    assert_eq!(
        lower_cast_permission(&ctx, &mk_ab(json!([]), json!([artifact_q]))).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::PlayFromTopOfLibrary {
                filter: TopOfLibraryFilter::CardType {
                    card_type: CardType::Artifact
                }
            }
        })
    );

    // Wave 8 widened: land + creature combo, subtype filter, keyword filter, instant/sorcery
    // now lower to TopOfLibraryFilter::Filtered.
    let mut land_creature_filter = empty_filtered_top_of_library();
    if let TopOfLibraryFilter::Filtered {
        types_all,
        allow_lands,
        ..
    } = &mut land_creature_filter
    {
        *types_all = vec![CardType::Creature];
        *allow_lands = true;
    }
    assert_eq!(
        lower_cast_permission(&ctx, &mk_ab(json!([land_q]), json!([creature_q]))).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::PlayFromTopOfLibrary {
                filter: land_creature_filter
            }
        })
    );

    let dragon_q = mk_query(json!([]), json!(["land"]), json!(["dragon"]), json!([]));
    let mut dragon_filter = empty_filtered_top_of_library();
    if let TopOfLibraryFilter::Filtered {
        subtypes_all,
        exclude_lands,
        ..
    } = &mut dragon_filter
    {
        *subtypes_all = vec!["dragon".to_string()];
        *exclude_lands = true;
    }
    assert_eq!(
        lower_cast_permission(&ctx, &mk_ab(json!([]), json!([dragon_q]))).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::PlayFromTopOfLibrary {
                filter: dragon_filter
            }
        })
    );

    let flash_q = mk_query(json!([]), json!(["land"]), json!([]), json!(["flash"]));
    let mut flash_filter = empty_filtered_top_of_library();
    if let TopOfLibraryFilter::Filtered {
        keywords_all,
        exclude_lands,
        ..
    } = &mut flash_filter
    {
        *keywords_all = vec![Keyword::Flash];
        *exclude_lands = true;
    }
    assert_eq!(
        lower_cast_permission(&ctx, &mk_ab(json!([]), json!([flash_q]))).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::PlayFromTopOfLibrary {
                filter: flash_filter
            }
        })
    );

    let mut inst_sorc_q = mk_query(json!([]), json!(["land"]), json!([]), json!([]));
    inst_sorc_q["types_any"] = json!(["instant", "sorcery"]);
    let mut inst_sorc_filter = empty_filtered_top_of_library();
    if let TopOfLibraryFilter::Filtered {
        types_any,
        exclude_lands,
        ..
    } = &mut inst_sorc_filter
    {
        *types_any = vec![CardType::Instant, CardType::Sorcery];
        *exclude_lands = true;
    }
    assert_eq!(
        lower_cast_permission(&ctx, &mk_ab(json!([]), json!([inst_sorc_q]))).unwrap(),
        Some(AbilityKind::CastPermission {
            permission: CastPermission::PlayFromTopOfLibrary {
                filter: inst_sorc_filter
            }
        })
    );

    // Fail-closed: color-qualified spell query remains outside the closed family.
    let mut green_q = mk_query(json!([]), json!(["land"]), json!([]), json!([]));
    green_q["colors_all"] = json!(["green"]);
    assert!(lower_cast_permission(&ctx, &mk_ab(json!([]), json!([green_q]))).is_err());
}

#[test]
fn lowers_alternative_cost_fixed_tap_v1_and_v4_and_rejects_malformed() {
    let rally_line = "If you control a Plains, you may tap an untapped creature you control rather than pay this spell's mana cost.";
    let rec = base_record("oid", rally_line);
    let prog = base_program("oid", rally_line, vec![]);
    let rally_ab = static_ability(
        "static:front:n1",
        "cast.cost",
        "all",
        None,
        1,
        0,
        rally_line.chars().count() as u64,
        &[
            FIXED_TAP_ADDITIONAL_COST_CAPABILITY,
            FIXED_PUBLIC_ALT_COST_CAPABILITY,
        ],
        json!({
            "handler_id": FIXED_PUBLIC_ALT_COST_HANDLER_ID,
            "schema_version": 1,
            "event": "cast.cost",
            "requires_complete_card_program": true,
            "alternative_cost": {
                "schema_version": 5,
                "ability_id": "ab1",
                "line_index": 0,
                "oracle_line": rally_line,
                "kind": "plain",
                "condition": {
                    "schema_version": 1,
                    "kind": "controls_basic_land_type",
                    "basic_land_type": "plains"
                },
                "cost_text": null,
                "mana_requirements": mana_json(0, 0, 0, 0, 0, 0, 0),
                "additional_costs": [{
                    "schema_version": 1,
                    "kind": "fixed_tap",
                    "count": 1,
                    "permanent_types": ["creature"]
                }]
            }
        }),
    );
    let Some(AbilityKind::CastPermission {
        permission:
            CastPermission::AlternateCostWithObjectCost {
                mana,
                object_cost,
                condition,
            },
    }) = lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &rally_ab).unwrap()
    else {
        panic!("expected AlternateCostWithObjectCost for Ramosian Rally");
    };
    assert_eq!(mana, ZERO_MANA);
    assert_eq!(
        condition,
        AlternativeCastCondition::ControlsBasicLandType {
            subtype: "plains".to_string(),
        }
    );
    assert_eq!(object_cost.operation, SelectedOperation::Tap);
    assert_eq!(object_cost.access, PayerAccess::ControlledBattlefield);
    assert_eq!(object_cost.source_relation, SourceRelation::Eligible);
    assert_eq!(object_cost.count, 1);
    let pred = object_cost.predicate.unwrap();
    assert_eq!(pred.types_all, vec![CardType::Creature]);
    assert!(pred.keywords_all.is_empty());

    let sephara_line = "You may pay {W} and tap four untapped creatures you control with flying rather than pay this spell's mana cost.";
    let rec = base_record("oid", sephara_line);
    let prog = base_program("oid", sephara_line, vec![]);
    let sephara_ab = static_ability(
        "static:front:n1",
        "cast.cost",
        "all",
        None,
        1,
        0,
        sephara_line.chars().count() as u64,
        &[
            FIXED_TAP_ADDITIONAL_COST_CAPABILITY,
            FIXED_PUBLIC_ALT_COST_CAPABILITY,
            WHITE_AND_FOUR_FLYING_TAPS_CAPABILITY,
        ],
        json!({
            "handler_id": FIXED_PUBLIC_ALT_COST_HANDLER_ID,
            "schema_version": 1,
            "event": "cast.cost",
            "requires_complete_card_program": true,
            "alternative_cost": {
                "schema_version": 4,
                "ability_id": "ab1",
                "line_index": 0,
                "oracle_line": sephara_line,
                "kind": "plain",
                "condition": {
                    "schema_version": 1,
                    "kind": "always",
                    "basic_land_type": null
                },
                "cost_text": "{W}",
                "mana_requirements": mana_json(0, 1, 0, 0, 0, 0, 0),
                "additional_costs": [{
                    "schema_version": 4,
                    "kind": "fixed_tap",
                    "count": 4,
                    "permanent_types": ["creature"],
                    "keywords_all": ["flying"]
                }]
            }
        }),
    );
    let Some(AbilityKind::CastPermission {
        permission:
            CastPermission::AlternateCostWithObjectCost {
                mana,
                object_cost,
                condition,
            },
    }) = lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &sephara_ab).unwrap()
    else {
        panic!("expected AlternateCostWithObjectCost for Sephara");
    };
    assert_eq!(
        mana,
        ManaCost {
            generic: 0,
            colored: [1, 0, 0, 0, 0, 0],
        }
    );
    assert_eq!(condition, AlternativeCastCondition::Always);
    assert_eq!(object_cost.operation, SelectedOperation::Tap);
    assert_eq!(object_cost.count, 4);
    let pred = object_cost.predicate.unwrap();
    assert_eq!(pred.types_all, vec![CardType::Creature]);
    assert_eq!(pred.keywords_all, vec![Keyword::Flying]);

    // Missing white_and_four_flying_taps capability fails closed
    let mut no_cap_sephara = sephara_ab;
    no_cap_sephara.capability_dependencies = vec![
        FIXED_TAP_ADDITIONAL_COST_CAPABILITY.to_string(),
        FIXED_PUBLIC_ALT_COST_CAPABILITY.to_string(),
    ];
    assert!(
        lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &no_cap_sephara).is_err()
    );
}

#[test]
fn lowers_w7ab_alternative_cast_conditions() {
    let make_alt =
        |line: &str, ac_kind: &str, cond: Value, cost_text: &str, mana_req: Value| {
            let rec = base_record("oid", line);
            let prog = base_program("oid", line, vec![]);
            let ab = static_ability(
                "static:front:n1",
                "cast.cost",
                "all",
                None,
                1,
                0,
                line.chars().count() as u64,
                &[FIXED_PUBLIC_ALT_COST_CAPABILITY],
                json!({
                    "handler_id": FIXED_PUBLIC_ALT_COST_HANDLER_ID,
                    "schema_version": 1,
                    "event": "cast.cost",
                    "requires_complete_card_program": true,
                    "alternative_cost": {
                        "schema_version": 1,
                        "ability_id": "ab1",
                        "line_index": 0,
                        "oracle_line": line,
                        "kind": ac_kind,
                        "condition": cond,
                        "cost_text": cost_text,
                        "mana_requirements": mana_req,
                        "additional_costs": []
                    }
                }),
            );
            (rec, prog, ab)
        };

    for (line, condition, version, expected, kind, price, mana) in [
        ("If an opponent cast a blue spell this turn, you may pay {R} rather than pay this spell's mana cost.",
         "opponent_blue_cast", 4, AlternativeCastCondition::OpponentCastBlueSpell,
         "plain", "{R}", mana_json(0,0,0,0,1,0,0)),
        ("If you've been dealt damage by two or more creatures this turn, you may pay {R} rather than pay this spell's mana cost.",
         "damaged_by_two_creatures", 6, AlternativeCastCondition::DamagedByTwoCreatures,
         "plain", "{R}", mana_json(0,0,0,0,1,0,0)),
        ("If an opponent had three or more cards put into their graveyard from anywhere this turn, you may pay {0} rather than pay this spell's mana cost.",
         "opponent_graveyard_arrivals", 4, AlternativeCastCondition::OpponentGraveyardArrivals,
         "plain", "{0}", mana_json(0,0,0,0,0,0,0)),
        ("Prowl {U} (You may cast this for its prowl cost if you dealt combat damage to a player this turn with a Rogue.)",
         "prowl", 1, AlternativeCastCondition::ProwlRogue,
         "prowl", "{U}", mana_json(0,0,1,0,0,0,0)),
    ] {
        let (rec, mut prog, mut ab) = make_alt(line, kind, json!({
            "kind":condition, "schema_version":version, "basic_land_type":null
        }), price, mana);
        if kind == "prowl" {
            prog.faces[0].type_line = "Kindred Instant — Rogue".into();
        } else {
            ab.capability_dependencies.push("condition.history.fixed_public_query".into());
        }
        let ctx = LoweringContext::new(&rec, &prog, 6);
        assert!(matches!(lower_cast_permission(&ctx, &ab).unwrap(),
            Some(AbilityKind::CastPermission {
                permission: CastPermission::AlternativeFixedMana { condition, .. }
            }) if condition == expected));
        ab.handlers[0]["alternative_cost"]["condition"]["schema_version"] = json!(9);
        assert!(lower_cast_permission(&ctx, &ab).is_err());
    }
    // Blasphemous Edict: minimum_battlefield_creatures (v7)
    let (rec, prog, ab) = make_alt(
        "You may pay {B} rather than pay this spell's mana cost if there are thirteen or more creatures on the battlefield.",
        "plain",
        json!({
            "schema_version": 7,
            "kind": "minimum_battlefield_creatures",
            "basic_land_type": null,
            "minimum_creature_count": 13
        }),
        "{B}",
        mana_json(0, 0, 0, 1, 0, 0, 0),
    );
    let Some(AbilityKind::CastPermission {
        permission: CastPermission::AlternativeFixedMana { mana, condition },
    }) = lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &ab).unwrap()
    else {
        panic!("expected AlternativeFixedMana for Blasphemous Edict");
    };
    assert_eq!(
        mana,
        ManaCost {
            generic: 0,
            colored: [0, 0, 1, 0, 0, 0],
        }
    );
    assert_eq!(
        condition,
        AlternativeCastCondition::MinimumBattlefieldCreatures {
            minimum_creature_count: 13,
        }
    );

    // Adjacent rejects for minimum_battlefield_creatures
    for bad_cond in [
        json!({
            "schema_version": 6,
            "kind": "minimum_battlefield_creatures",
            "basic_land_type": null,
            "minimum_creature_count": 13
        }),
        json!({
            "schema_version": 7,
            "kind": "minimum_battlefield_creatures",
            "basic_land_type": null,
            "minimum_creature_count": 0
        }),
        json!({
            "schema_version": 7,
            "kind": "minimum_battlefield_creatures",
            "basic_land_type": "Swamp",
            "minimum_creature_count": 13
        }),
    ] {
        let (rec, prog, ab) = make_alt(
            "You may pay {B} rather than pay this spell's mana cost if there are thirteen or more creatures on the battlefield.",
            "plain",
            bad_cond,
            "{B}",
            mana_json(0, 0, 0, 1, 0, 0, 0),
        );
        assert!(lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &ab).is_err());
    }

    // Merciless Harlequin: freerunning (v1, kind == "freerunning")
    let (rec, prog, ab) = make_alt(
        "Freerunning {1}{B} (You may cast this spell for its freerunning cost if you dealt combat damage to a player this turn with an Assassin or commander.)",
        "freerunning",
        json!({
            "schema_version": 1,
            "kind": "freerunning",
            "basic_land_type": null
        }),
        "{1}{B}",
        mana_json(1, 0, 0, 1, 0, 0, 0),
    );
    let Some(AbilityKind::CastPermission {
        permission: CastPermission::AlternativeFixedMana { mana, condition },
    }) = lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &ab).unwrap()
    else {
        panic!("expected AlternativeFixedMana for Freerunning");
    };
    assert_eq!(
        mana,
        ManaCost {
            generic: 1,
            colored: [0, 0, 1, 0, 0, 0],
        }
    );
    assert_eq!(condition, AlternativeCastCondition::Freerunning);

    // Freerunning under kind == "plain" fails closed; Prowl stays honest fail-closed.
    let (rec, prog, ab) = make_alt(
        "Freerunning {1}{B}",
        "plain",
        json!({"schema_version": 1, "kind": "freerunning", "basic_land_type": null}),
        "{1}{B}",
        mana_json(1, 0, 0, 1, 0, 0, 0),
    );
    assert!(lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &ab).is_err());
    let (rec, prog, ab) = make_alt(
        "Prowl {3}{U}",
        "prowl",
        json!({"schema_version": 1, "kind": "prowl", "basic_land_type": null}),
        "{3}{U}",
        mana_json(3, 0, 1, 0, 0, 0, 0),
    );
    assert!(lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &ab).is_err());

    // Live Trap conditions (v5 attacking, v4 opponent-history)
    for (cond_kind, sv, expected) in [
        (
            "at_least_four_attacking_creatures",
            5,
            AlternativeCastCondition::AtLeastFourAttackingCreatures,
        ),
        (
            "at_least_three_attacking_creatures",
            5,
            AlternativeCastCondition::AtLeastThreeAttackingCreatures,
        ),
        (
            "exactly_one_attacking_creature",
            5,
            AlternativeCastCondition::ExactlyOneAttackingCreature,
        ),
        (
            "opponent_gained_life",
            4,
            AlternativeCastCondition::OpponentGainedLife,
        ),
        (
            "opponent_drew_three",
            4,
            AlternativeCastCondition::OpponentDrewThree,
        ),
        (
            "opponent_cast_three_spells",
            4,
            AlternativeCastCondition::OpponentCastThreeSpells,
        ),
        (
            "opponent_creature_arrivals",
            4,
            AlternativeCastCondition::OpponentCreatureArrivals,
        ),
        (
            "opponent_land_arrivals",
            4,
            AlternativeCastCondition::OpponentLandArrivals,
        ),
    ] {
        let (rec, prog, ab) = make_alt(
            "Trap alternate cost line.",
            "plain",
            json!({
                "schema_version": sv,
                "kind": cond_kind,
                "basic_land_type": null
            }),
            "{0}",
            mana_json(0, 0, 0, 0, 0, 0, 0),
        );
        let Some(AbilityKind::CastPermission {
            permission: CastPermission::AlternativeFixedMana { condition, .. },
        }) = lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &ab).unwrap()
        else {
            panic!("expected AlternativeFixedMana for {cond_kind}");
        };
        assert_eq!(condition, expected);

        // Wrong schema_version fails closed.
        let (rec, prog, ab) = make_alt(
            "Trap alternate cost line.",
            "plain",
            json!({
                "schema_version": sv - 1,
                "kind": cond_kind,
                "basic_land_type": null
            }),
            "{0}",
            mana_json(0, 0, 0, 0, 0, 0, 0),
        );
        assert!(lower_cast_permission(&LoweringContext::new(&rec, &prog, 6), &ab).is_err());
    }
}

