//! Thin forwarding shim wiring `np-rules-combat` into `np-rules-native`.

pub mod creature_damage;
pub mod declaration_rules;
pub(crate) mod enlist;
pub mod protection;
pub mod restrictions;
pub mod rule_modes;
pub(crate) mod runtime_host;
#[cfg(test)]
mod aims;
#[cfg(test)]
mod attack_obligations;
#[cfg(test)]
mod constraints;
#[cfg(test)]
mod damage;
#[cfg(test)]
mod declarations;
#[cfg(test)]
mod stabilization;

use std::collections::BTreeSet;

use runtime_host::RuntimeCombatHost;


np_rules_host_effects_board::define_combat_shims!();

#[cfg(test)]
pub(crate) fn test_obj(id: u64, incarnation: u32) -> ObjectRef {
    ObjectRef {
        id: super::state::ObjectId(id),
        incarnation,
    }
}

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::wire::{ChoiceValue, Target};
    use np_rules_combat::combat::{
        build_attack_choice_slot, dual_role_attack_objects, resolve_attack_choice,
    };

    #[test]
    fn dual_role_planeswalker_battle_aims_encode_and_resolve_deterministically() {
        let attacker = test_obj(1, 1);
        let hybrid = test_obj(42, 3);
        let single_pw = test_obj(99, 1);
        let pw_aim = AttackRecipient::Object(AttackedObject {
            permanent: AttackedPermanent {
                object: hybrid,
                kind: AttackedPermanentKind::Planeswalker,
            },
            defending_player: SeatId(1),
        });
        let battle_aim = AttackRecipient::Object(AttackedObject {
            permanent: AttackedPermanent {
                object: hybrid,
                kind: AttackedPermanentKind::Battle,
            },
            defending_player: SeatId(2),
        });
        let single_pw_aim = AttackRecipient::Object(AttackedObject {
            permanent: AttackedPermanent {
                object: single_pw,
                kind: AttackedPermanentKind::Planeswalker,
            },
            defending_player: SeatId(1),
        });
        let option = AttackOption {
            attacker,
            aims: vec![
                AttackRecipient::Player(SeatId(1)),
                pw_aim,
                battle_aim,
                single_pw_aim,
            ],
            required: false,
            band_leader: false,
        };
        let dual_roles = dual_role_attack_objects(&option.aims);
        assert_eq!(dual_roles, BTreeSet::from([hybrid]));

        let slot = build_attack_choice_slot(&option);
        let pw_option_id = attack_aim_option_id(hybrid, AttackedPermanentKind::Planeswalker);
        let battle_option_id = attack_aim_option_id(hybrid, AttackedPermanentKind::Battle);
        assert_eq!(
            parse_attack_aim_option_id(&pw_option_id),
            Some((hybrid, AttackedPermanentKind::Planeswalker))
        );
        assert_eq!(
            parse_attack_aim_option_id(&battle_option_id),
            Some((hybrid, AttackedPermanentKind::Battle))
        );
        assert_eq!(parse_attack_aim_option_id("aim:42:3:other"), None);
        assert_eq!(parse_attack_aim_option_id("aim:042:3:battle"), None);

        assert_eq!(
            slot.options,
            vec![
                ChoiceValue::Target {
                    target: Target::Player { seat: SeatId(1) },
                },
                ChoiceValue::Option {
                    id: pw_option_id.clone(),
                },
                ChoiceValue::Option {
                    id: battle_option_id.clone(),
                },
                ChoiceValue::Target {
                    target: Target::Object { object: single_pw },
                },
            ]
        );

        let chosen_pw = resolve_attack_choice(
            &option,
            &ChoiceValue::Option { id: pw_option_id },
            &dual_roles,
        )
        .expect("planeswalker role resolves");
        assert_eq!(chosen_pw.defender, SeatId(1));
        assert_eq!(
            chosen_pw.permanent,
            Some(AttackedPermanent {
                object: hybrid,
                kind: AttackedPermanentKind::Planeswalker,
            })
        );

        let chosen_battle = resolve_attack_choice(
            &option,
            &ChoiceValue::Option { id: battle_option_id },
            &dual_roles,
        )
        .expect("battle role resolves");
        assert_eq!(chosen_battle.defender, SeatId(2));
        assert_eq!(
            chosen_battle.permanent,
            Some(AttackedPermanent {
                object: hybrid,
                kind: AttackedPermanentKind::Battle,
            })
        );

        // Bare Target::Object for a dual-role permanent must remain rejected as ambiguous.
        assert_eq!(
            resolve_attack_choice(
                &option,
                &ChoiceValue::Target {
                    target: Target::Object { object: hybrid },
                },
                &dual_roles,
            ),
            None
        );

        // Single-role targets continue resolving as ChoiceValue::Target.
        assert_eq!(
            resolve_attack_choice(
                &option,
                &ChoiceValue::Target {
                    target: Target::Object { object: single_pw },
                },
                &dual_roles,
            )
            .map(AttackAssignment::recipient),
            Some(single_pw_aim)
        );
    }

    #[test]
    fn battle_and_planeswalker_attack_assignment_round_trips() {
        let attacker = test_obj(5, 1);
        let battle_obj = test_obj(50, 2);
        let pw_obj = test_obj(60, 1);

        let player_aim = AttackRecipient::Player(SeatId(1));
        let pw_aim = AttackRecipient::Object(AttackedObject {
            permanent: AttackedPermanent {
                object: pw_obj,
                kind: AttackedPermanentKind::Planeswalker,
            },
            defending_player: SeatId(1),
        });
        let battle_aim = AttackRecipient::Object(AttackedObject {
            permanent: AttackedPermanent {
                object: battle_obj,
                kind: AttackedPermanentKind::Battle,
            },
            defending_player: SeatId(2),
        });

        for (aim, expected_seat, expected_damage) in [
            (player_aim, SeatId(1), events::DamageTarget::Player(SeatId(1))),
            (pw_aim, SeatId(1), events::DamageTarget::Object(pw_obj)),
            (battle_aim, SeatId(2), events::DamageTarget::Object(battle_obj)),
        ] {
            let assignment = AttackAssignment::for_recipient(attacker, aim);
            assert_eq!(assignment.attacker, attacker);
            assert_eq!(assignment.defender, expected_seat);
            assert_eq!(assignment.recipient(), aim);
            assert_eq!(aim.defending_player(), expected_seat);
            assert_eq!(aim.damage_target(), expected_damage);
        }
    }
}
