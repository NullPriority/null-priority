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

pub use np_rules_combat::combat::{
    Attack, AttackAssignment, AttackAssignmentExt, AttackBand, AttackDeclaration,
    AttackOption, AttackRecipient, AttackRecipientExt, AttackedObject, AttackedPermanent,
    AttackedPermanentKind, BandQuality, Block, BlockAssignment, BlockOption,
    BlockingRequirement, BlockingRequirementExt, CheckedEnteringAttack, CombatDamageTraits,
    CombatError, CombatEvent, CombatPrompt, CombatRuleModesExt, CombatState, CombatStateExt,
    DamageAssignment, DamageAssignmentOption, DamageOutcomeBreakdown, DamageRecipientKind,
    DamageStageFacts, DeclaredAttack, DeclaredBlockPair, DeclaredCommander, DeclaredPlayerAttack,
    EnlistReceipt, EnteringAttack, EntryAim, NinjutsuReturnCandidate, PaidUnblockedDeparture,
    attack_aim_option_id, attack_choice_values, attack_recipient,
    attack_recipient_for_declaration, attack_scope_receipt, begin_combat,
    begin_combat_with_receipt, beginning_combat_receipt, compute_damage_outcome_breakdown,
    compute_damage_outcome_for_recipient, current_attackers, damage_actors,
    damage_stage_facts, damage_suppression_this_turn, declaration_id, declaration_slot_id,
    declared_attacked_players, declared_player_attacks, finish_damage_step, has_attackers,
    has_second_damage_step, in_first_strike_step, install_attack_tax, last_declared_attacks,
    no_combat_damage_attackers, parse_attack_aim_option_id, pending_damage_actor,
    public_damage_step, remove_from_combat, require_blocking_this_combat,
    token_attack_performed, validate_removal_from_combat,
};
pub use super::sba::CommanderZoneDecision;

use super::artifacts::Catalog;
use super::events::{self, EventId};
use super::state::{ObjectRef, SeatId, State};
use super::wire::{Offer, Selection};

pub fn install_battlefield_attack_taxes(
    catalog: &Catalog,
    state: &mut State,
) -> Result<usize, CombatError> {
    np_rules_combat::combat::install_battlefield_attack_taxes(&RuntimeCombatHost, catalog, state)
}

pub fn begin_combat_with_taxes(catalog: &Catalog, state: &mut State) -> Result<(), CombatError> {
    np_rules_combat::combat::begin_combat_with_taxes(&RuntimeCombatHost, catalog, state)
}

pub fn begin_combat_with_receipt_and_taxes(
    catalog: &Catalog,
    state: &mut State,
    beginning: EventId,
) -> Result<(), CombatError> {
    np_rules_combat::combat::begin_combat_with_receipt_and_taxes(
        &RuntimeCombatHost,
        catalog,
        state,
        beginning,
    )
}

pub fn suppress_combat_damage(
    state: &mut State,
    source: ObjectRef,
    cause: EventId,
) -> Result<bool, CombatError> {
    np_rules_combat::combat::suppress_combat_damage(&RuntimeCombatHost, state, source, cause)
}

pub fn end_combat(state: &mut State) -> Result<(), CombatError> {
    np_rules_combat::combat::end_combat(&RuntimeCombatHost, state)
}

pub fn defending_players(state: &State) -> Vec<SeatId> {
    np_rules_combat::combat::defending_players(&RuntimeCombatHost, state)
}

pub fn blocker_cursor(state: &State) -> usize {
    np_rules_combat::combat::blocker_cursor(&RuntimeCombatHost, state)
}

pub fn defenders(state: &State) -> Vec<SeatId> {
    np_rules_combat::combat::defenders(&RuntimeCombatHost, state)
}

pub(crate) fn become_blocked_by_effect(
    state: &mut State,
    catalog: &Catalog,
    attacker: ObjectRef,
    cause: Option<EventId>,
) -> Result<bool, CombatError> {
    np_rules_combat::combat::become_blocked_by_effect(
        &RuntimeCombatHost,
        state,
        catalog,
        attacker,
        cause,
    )
}

pub(crate) fn is_blocking_step_ready(state: &State) -> bool {
    np_rules_combat::combat::is_blocking_step_ready(&RuntimeCombatHost, state)
}

pub fn validate_checkpoint(catalog: &Catalog, state: &State) -> Result<(), CombatError> {
    np_rules_combat::combat::validate_checkpoint(&RuntimeCombatHost, catalog, state)
}

pub fn attacking_entry_candidates(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
) -> Result<Vec<AttackRecipient>, CombatError> {
    np_rules_combat::combat::attacking_entry_candidates(&RuntimeCombatHost, state, catalog, actor)
}

pub fn offer(
    catalog: &Catalog,
    state: &State,
    actor: SeatId,
    prompt: CombatPrompt,
) -> Result<Offer, CombatError> {
    np_rules_combat::combat::offer(&RuntimeCombatHost, catalog, state, actor, prompt)
}

pub fn submit(
    catalog: &Catalog,
    state: &mut State,
    actor: SeatId,
    prompt: CombatPrompt,
    selection: &Selection,
) -> Result<(), CombatError> {
    np_rules_combat::combat::submit(&RuntimeCombatHost, catalog, state, actor, prompt, selection)
}

pub fn prepare_attacking_entry(
    state: &State,
    catalog: &Catalog,
    input: EnteringAttack,
) -> Result<Option<CheckedEnteringAttack>, CombatError> {
    np_rules_combat::combat::prepare_attacking_entry(&RuntimeCombatHost, state, catalog, input)
}

pub fn commit_attacking_entry(
    state: &mut State,
    catalog: &Catalog,
    input: EnteringAttack,
) -> Result<Option<EventId>, CombatError> {
    np_rules_combat::combat::commit_attacking_entry(&RuntimeCombatHost, state, catalog, input)
}

pub fn ninjutsu_return_candidates(
    catalog: &Catalog,
    state: &State,
    actor: SeatId,
) -> Result<Vec<NinjutsuReturnCandidate>, CombatError> {
    np_rules_combat::combat::ninjutsu_return_candidates(&RuntimeCombatHost, catalog, state, actor)
}

pub fn finalized_block_pairs(
    state: &State,
    declaration: EventId,
) -> Result<Vec<BlockAssignment>, CombatError> {
    np_rules_combat::combat::finalized_block_pairs(&RuntimeCombatHost, state, declaration)
}

pub fn publish_blocking_outcome(
    catalog: &Catalog,
    state: &mut State,
) -> Result<(), CombatError> {
    np_rules_combat::combat::publish_blocking_outcome(&RuntimeCombatHost, catalog, state)
}

pub fn publish_unblocked_attackers(state: &mut State) -> Result<(), CombatError> {
    np_rules_combat::combat::publish_unblocked_attackers(&RuntimeCombatHost, state)
}

pub fn mentor_eligible_target(
    catalog: &Catalog,
    state: &State,
    declaration: EventId,
    source: ObjectRef,
    target: ObjectRef,
) -> Result<bool, CombatError> {
    np_rules_combat::combat::mentor_eligible_target(
        &RuntimeCombatHost,
        catalog,
        state,
        declaration,
        source,
        target,
    )
}

pub fn install_created_attack_grants(
    state: &mut State,
    catalog: &Catalog,
    beginning: EventId,
    controller: SeatId,
    recipients: &[ObjectRef],
) -> Result<(), CombatError> {
    np_rules_combat::combat::install_created_attack_grants(
        &RuntimeCombatHost,
        state,
        catalog,
        beginning,
        controller,
        recipients,
    )
}

pub fn assign_damage(
    catalog: &Catalog,
    state: &mut State,
    actor: SeatId,
    assignments: &[DamageAssignment],
) -> Result<(), CombatError> {
    np_rules_combat::combat::assign_damage(&RuntimeCombatHost, catalog, state, actor, assignments)
}

pub fn automatic_damage(
    catalog: &Catalog,
    state: &State,
    actor: SeatId,
) -> Result<Option<Vec<DamageAssignment>>, CombatError> {
    np_rules_combat::combat::automatic_damage(&RuntimeCombatHost, catalog, state, actor)
}

pub fn begin_damage_step(catalog: &Catalog, state: &mut State) -> Result<(), CombatError> {
    np_rules_combat::combat::begin_damage_step(&RuntimeCombatHost, catalog, state)
}

pub fn damage_offers(
    catalog: &Catalog,
    state: &State,
    actor: SeatId,
) -> Result<Vec<DamageAssignmentOption>, CombatError> {
    np_rules_combat::combat::damage_offers(&RuntimeCombatHost, catalog, state, actor)
}

pub fn damage_proposals(
    catalog: &Catalog,
    state: &State,
) -> Result<Vec<np_rules_state_data::events::DamageProposal>, CombatError> {
    np_rules_combat::combat::damage_proposals(&RuntimeCombatHost, catalog, state)
}

pub fn finish_damage_step_with_receipt(
    state: &mut State,
    damage: Vec<EventId>,
) -> Result<Option<EventId>, CombatError> {
    np_rules_combat::combat::finish_damage_step_with_receipt(&RuntimeCombatHost, state, damage)
}

pub fn attacker_offers(
    catalog: &Catalog,
    state: &State,
    actor: SeatId,
) -> Result<Vec<AttackOption>, CombatError> {
    np_rules_combat::combat::attacker_offers(&RuntimeCombatHost, catalog, state, actor)
}

pub fn blocker_offers(
    catalog: &Catalog,
    state: &State,
    actor: SeatId,
) -> Result<Vec<BlockOption>, CombatError> {
    np_rules_combat::combat::blocker_offers(&RuntimeCombatHost, catalog, state, actor)
}

pub fn declare_attackers(
    catalog: &Catalog,
    state: &mut State,
    actor: SeatId,
    assignments: &[AttackAssignment],
) -> Result<(), CombatError> {
    np_rules_combat::combat::declare_attackers(&RuntimeCombatHost, catalog, state, actor, assignments)
}

pub fn declare_attackers_with_exert(
    catalog: &Catalog,
    state: &mut State,
    actor: SeatId,
    assignments: &[AttackAssignment],
    exert_choices: &[(ObjectRef, String)],
) -> Result<(), CombatError> {
    np_rules_combat::combat::declare_attackers_with_exert(
        &RuntimeCombatHost,
        catalog,
        state,
        actor,
        assignments,
        exert_choices,
    )
}

pub fn declare_blockers(
    catalog: &Catalog,
    state: &mut State,
    actor: SeatId,
    assignments: &[BlockAssignment],
) -> Result<(), CombatError> {
    np_rules_combat::combat::declare_blockers(&RuntimeCombatHost, catalog, state, actor, assignments)
}

pub fn enlist_candidates(
    catalog: &Catalog,
    state: &State,
    actor: SeatId,
    chosen_attackers: &BTreeSet<ObjectRef>,
) -> Result<Vec<ObjectRef>, CombatError> {
    np_rules_combat::combat::enlist_candidates(
        &RuntimeCombatHost,
        catalog,
        state,
        actor,
        chosen_attackers,
    )
}

pub fn exert_offers(
    catalog: &Catalog,
    state: &State,
    attacker: ObjectRef,
) -> Result<Vec<crate::game::artifacts::ExertAsAttacksSpec>, CombatError> {
    np_rules_combat::combat::exert_offers(&RuntimeCombatHost, catalog, state, attacker)
}

pub fn reconcile_after_departure(
    catalog: &Catalog,
    state: &mut State,
) -> Result<(), CombatError> {
    np_rules_combat::combat::reconcile_after_departure(&RuntimeCombatHost, catalog, state)
}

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
