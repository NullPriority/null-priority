//! Thin forwarding shim for `np_rules_combat::combat::restrictions`.

pub use np_rules_combat::combat::restrictions::{
    AttackTaxScope, AttackTaxSource, BlockerRestriction, attack_tax_per_attacker,
    calculate_attack_tax, can_afford_attack_tax, effective_global_declaration_cap,
    validate_global_declaration_cap,
};

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::artifacts::{CardType, ObjectPredicate, PowerBound};
    use crate::game::combat::{AttackAssignment, AttackRecipient, AttackedPermanentKind};
    use crate::game::layers::CharacteristicFacts;
    use crate::game::state::Zone;
    use np_rules_combat::combat::restrictions::{
        AttackTaxQuote, BlockerRestrictionRuntime, GlobalDeclarationCap,
        GlobalDeclarationCapKind, ghostly_prison_tax, propaganda_tax, sphere_of_safety_tax,
    };

    #[test]
    fn only_battlefield_creature_power_upper_bounds_are_admitted() {
        let mut restriction = BlockerRestriction {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                power: Some(PowerBound::AtMost(2)),
                ..ObjectPredicate::default()
            },
        };
        assert!(restriction.validate(4).is_ok());
        assert!(restriction.validate(5).is_ok());
        assert!(restriction.validate(3).is_err());
        restriction.predicate.power = Some(PowerBound::AtMost(3));
        assert!(restriction.validate(4).is_ok());
        restriction.predicate.power = Some(PowerBound::AtLeast(3));
        assert!(restriction.validate(4).is_err());
        restriction.predicate.power = Some(PowerBound::AtMost(3));
        restriction.predicate.subtypes_any.push("bear".into());
        assert!(restriction.validate(4).is_err());
    }

    #[test]
    fn forbids_blocker_evaluates_power_upper_bound_with_attacker_context() {
        use crate::game::state::{ObjectId, ObjectRef, SeatId};

        let facts = |id: u64, power: i32| CharacteristicFacts {
            reference: ObjectRef {
                id: ObjectId(id),
                incarnation: 1,
            },
            zone: Zone::Battlefield,
            controller: SeatId(if id == 1 { 0 } else { 1 }),
            name: format!("Creature {id}"),
            types: vec![CardType::Creature],
            subtypes: Vec::new(),
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            all_creature_types: false,
            colors: Vec::new(),
            mana_value: None,
            power: Some(power),
            toughness: Some(2),
            keywords: Vec::new(),
            protection: Vec::new(),
            hexproof_from: Vec::new(),
            hexproof_from_qualities: Vec::new(),
            toxic_value: 0,
            declaration_rules: Vec::new(),
            band_qualities: Vec::new(),
        };
        let restriction = BlockerRestriction {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                power: Some(PowerBound::AtMost(2)),
                ..ObjectPredicate::default()
            },
        };
        let attacker = facts(1, 3);
        assert!(restriction.forbids_blocker(&super::super::runtime_host::RuntimeCombatHost, &attacker, &facts(2, 2)));
        assert!(!restriction.forbids_blocker(&super::super::runtime_host::RuntimeCombatHost, &attacker, &facts(3, 3)));
    }

    #[test]
    fn attack_tax_ghostly_prison_propaganda_sphere_and_stacking() {
        use crate::game::combat::{AttackedObject, AttackedPermanent};
        use crate::game::state::{ObjectId, ObjectRef, SeatId};

        let def_b = SeatId(1);
        let def_c = SeatId(2);
        let atk_1 = AttackAssignment {
            attacker: ObjectRef {
                id: ObjectId(1),
                incarnation: 1,
            },
            defender: def_b,
            permanent: None,
        };
        let atk_pw_b = AttackAssignment {
            attacker: ObjectRef {
                id: ObjectId(2),
                incarnation: 1,
            },
            defender: def_b,
            permanent: Some(AttackedPermanent {
                object: ObjectRef {
                    id: ObjectId(10),
                    incarnation: 1,
                },
                kind: AttackedPermanentKind::Planeswalker,
            }),
        };
        let atk_battle_b = AttackAssignment {
            attacker: ObjectRef {
                id: ObjectId(3),
                incarnation: 1,
            },
            defender: def_b,
            permanent: Some(AttackedPermanent {
                object: ObjectRef {
                    id: ObjectId(11),
                    incarnation: 1,
                },
                kind: AttackedPermanentKind::Battle,
            }),
        };
        let atk_c = AttackAssignment {
            attacker: ObjectRef {
                id: ObjectId(4),
                incarnation: 1,
            },
            defender: def_c,
            permanent: None,
        };

        // Ghostly Prison + Propaganda protect only the player, not planeswalkers or battles.
        let player_taxes = [ghostly_prison_tax(def_b), propaganda_tax(def_b)];
        assert_eq!(attack_tax_per_attacker(&player_taxes, AttackRecipient::Player(def_b)), 4);
        assert_eq!(attack_tax_per_attacker(&player_taxes, atk_pw_b.recipient()), 0);
        assert_eq!(attack_tax_per_attacker(&player_taxes, atk_battle_b.recipient()), 0);
        assert_eq!(attack_tax_per_attacker(&player_taxes, AttackRecipient::Player(def_c)), 0);

        let quote = calculate_attack_tax(&player_taxes, &[atk_1, atk_pw_b, atk_battle_b, atk_c]);
        assert_eq!(
            quote,
            AttackTaxQuote {
                generic_mana: 4,
                taxed_attackers: 1,
            }
        );
        assert!(can_afford_attack_tax(&player_taxes, &[atk_1, atk_pw_b], 4));
        assert!(!can_afford_attack_tax(&player_taxes, &[atk_1, atk_pw_b], 3));

        // Sphere of Safety taxes player + planeswalkers they control, not battles,
        // and stacks additively with Ghostly Prison on player attacks.
        let sphere_plus_prison = [ghostly_prison_tax(def_b), sphere_of_safety_tax(def_b, 3)];
        assert_eq!(attack_tax_per_attacker(&sphere_plus_prison, atk_1.recipient()), 5);
        assert_eq!(attack_tax_per_attacker(&sphere_plus_prison, atk_pw_b.recipient()), 3);
        assert_eq!(attack_tax_per_attacker(&sphere_plus_prison, atk_battle_b.recipient()), 0);
        assert_eq!(
            calculate_attack_tax(&sphere_plus_prison, &[atk_1, atk_pw_b, atk_battle_b]),
            AttackTaxQuote {
                generic_mana: 8,
                taxed_attackers: 2,
            }
        );

        // Generalized tax scope also covers battles protected by that defender.
        let all_scope = [AttackTaxSource {
            defender: def_b,
            scope: AttackTaxScope::PlayerOrPlaneswalkerOrBattle,
            generic_mana_per_attacker: 1,
        }];
        let battle_recipient = AttackRecipient::Object(AttackedObject {
            permanent: atk_battle_b.permanent.unwrap(),
            defending_player: def_b,
        });
        assert_eq!(attack_tax_per_attacker(&all_scope, battle_recipient), 1);

        // Zero enchantments on Sphere of Safety imposes no tax.
        assert_eq!(
            calculate_attack_tax(&[sphere_of_safety_tax(def_b, 0)], &[atk_1, atk_pw_b]),
            AttackTaxQuote::default()
        );
    }

    #[test]
    fn attack_tax_planeswalker_only_taxes_only_defenders_planeswalkers() {
        use crate::game::combat::AttackedPermanent;
        use crate::game::state::{ObjectId, ObjectRef, SeatId};

        let def_b = SeatId(1);
        let def_c = SeatId(2);
        let atk_player_b = AttackAssignment {
            attacker: ObjectRef {
                id: ObjectId(1),
                incarnation: 1,
            },
            defender: def_b,
            permanent: None,
        };
        let atk_pw_b = AttackAssignment {
            attacker: ObjectRef {
                id: ObjectId(2),
                incarnation: 1,
            },
            defender: def_b,
            permanent: Some(AttackedPermanent {
                object: ObjectRef {
                    id: ObjectId(10),
                    incarnation: 1,
                },
                kind: AttackedPermanentKind::Planeswalker,
            }),
        };
        let atk_battle_b = AttackAssignment {
            attacker: ObjectRef {
                id: ObjectId(3),
                incarnation: 1,
            },
            defender: def_b,
            permanent: Some(AttackedPermanent {
                object: ObjectRef {
                    id: ObjectId(11),
                    incarnation: 1,
                },
                kind: AttackedPermanentKind::Battle,
            }),
        };
        let atk_pw_c = AttackAssignment {
            attacker: ObjectRef {
                id: ObjectId(4),
                incarnation: 1,
            },
            defender: def_c,
            permanent: Some(AttackedPermanent {
                object: ObjectRef {
                    id: ObjectId(12),
                    incarnation: 1,
                },
                kind: AttackedPermanentKind::Planeswalker,
            }),
        };

        let oathkeeper = [AttackTaxSource {
            defender: def_b,
            scope: AttackTaxScope::PlaneswalkerOnly,
            generic_mana_per_attacker: 1,
        }];
        assert_eq!(attack_tax_per_attacker(&oathkeeper, atk_pw_b.recipient()), 1);
        assert_eq!(attack_tax_per_attacker(&oathkeeper, atk_player_b.recipient()), 0);
        assert_eq!(attack_tax_per_attacker(&oathkeeper, atk_battle_b.recipient()), 0);
        assert_eq!(attack_tax_per_attacker(&oathkeeper, atk_pw_c.recipient()), 0);

        assert_eq!(
            calculate_attack_tax(&oathkeeper, &[atk_player_b, atk_pw_b, atk_battle_b, atk_pw_c]),
            AttackTaxQuote {
                generic_mana: 1,
                taxed_attackers: 1,
            }
        );
        assert!(can_afford_attack_tax(&oathkeeper, &[atk_player_b, atk_pw_b, atk_battle_b], 1));
        assert!(!can_afford_attack_tax(&oathkeeper, &[atk_player_b, atk_pw_b, atk_battle_b], 0));

        // Stacks with Sphere of Safety on planeswalkers only; player gets only Sphere, battle gets 0.
        let stacked = [oathkeeper[0], sphere_of_safety_tax(def_b, 2)];
        assert_eq!(attack_tax_per_attacker(&stacked, atk_player_b.recipient()), 2);
        assert_eq!(attack_tax_per_attacker(&stacked, atk_pw_b.recipient()), 3);
        assert_eq!(attack_tax_per_attacker(&stacked, atk_battle_b.recipient()), 0);
    }

    #[test]
    fn global_declaration_cap_applies_across_entire_combat_not_per_opponent() {
        let silent_arbiter = [
            GlobalDeclarationCap {
                kind: GlobalDeclarationCapKind::Attackers,
                maximum: 1,
            },
            GlobalDeclarationCap {
                kind: GlobalDeclarationCapKind::Blockers,
                maximum: 1,
            },
        ];
        assert_eq!(
            effective_global_declaration_cap(&silent_arbiter, GlobalDeclarationCapKind::Attackers),
            Some(1)
        );
        assert!(
            validate_global_declaration_cap(&silent_arbiter, GlobalDeclarationCapKind::Attackers, 1)
                .is_ok()
        );
        // Two attackers aimed at two different defenders still violate a global cap of 1.
        assert!(
            validate_global_declaration_cap(&silent_arbiter, GlobalDeclarationCapKind::Attackers, 2)
                .is_err()
        );
        assert!(
            validate_global_declaration_cap(&silent_arbiter, GlobalDeclarationCapKind::Blockers, 2)
                .is_err()
        );

        // Multiple caps intersect via the tightest (minimum) bound (Silent Arbiter + Caverns of Despair).
        let stacked = [
            GlobalDeclarationCap {
                kind: GlobalDeclarationCapKind::Attackers,
                maximum: 2,
            },
            silent_arbiter[0],
        ];
        assert_eq!(
            effective_global_declaration_cap(&stacked, GlobalDeclarationCapKind::Attackers),
            Some(1)
        );
        assert!(
            validate_global_declaration_cap(&stacked, GlobalDeclarationCapKind::Attackers, 2).is_err()
        );

        // Removing all sources restores uncapped declarations.
        assert_eq!(
            effective_global_declaration_cap(&[], GlobalDeclarationCapKind::Attackers),
            None
        );
        assert!(
            validate_global_declaration_cap(&[], GlobalDeclarationCapKind::Attackers, 3).is_ok()
        );
    }
}
