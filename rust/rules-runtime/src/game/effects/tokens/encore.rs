//! CR 702.141a (Encore): create one token copy per living opponent with
//! zone-object haste, a per-turn mandatory attack duty against that opponent,
//! and delayed sacrifice at the beginning of the next end step.

use serde::{Deserialize, Serialize};

use super::{
    CopyPlan, finalize_created_tokens, plan_graveyard_copy, resolve_token_creation_count,
    verified_graveyard_exile_departure,
};
use crate::game::artifacts::instruction::{TokenCleanup, TokenCopyException};
use crate::game::artifacts::{Catalog, Keyword};
use crate::game::effects::{EffectProgress, completed, effect_error, invalid_state};
use crate::game::scheduler::{self, StackEntry};
use crate::game::state::{CopiedTokenForm, ObjectKind, ObjectRef, SeatId, State, Zone};
use crate::game::wire::{Error, ErrorCode};

/// Per-turn mandatory attack assignment produced by Encore (CR 702.141a):
/// `attacker` must attack `defender` directly during `turn` if able.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct ForcedAttackTarget {
    pub(crate) attacker: ObjectRef,
    pub(crate) defender: SeatId,
    pub(crate) turn: u64,
}

/// Resolve `Operation::EncoreTokens` (CR 702.141a).
///
/// Requires catalog schema v6+, source provenance, and a verified paid
/// graveyard-to-exile departure receipt for the source card (matching
/// Embalm/Eternalize's `verified_graveyard_exile_departure`).
pub(crate) fn execute_encore_tokens(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<EffectProgress, Error> {
    if catalog.schema_version() < 6 {
        return Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "encore_tokens requires catalog schema v6 or newer",
        ));
    }
    if entry.object.source.is_none() {
        return Err(invalid_state("encore_tokens requires source provenance"));
    }
    let Some(receipt) = verified_graveyard_exile_departure(state, entry) else {
        return Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "encore_tokens requires a verified paid graveyard-to-exile departure receipt",
        ));
    };
    let exiled_ref = receipt.arrival;
    let exiled = state
        .object(exiled_ref)
        .map_err(|error| effect_error(entry, error))?;
    if exiled.zone != Zone::Exile
        || exiled.kind != ObjectKind::Card
        || exiled.face_down
        || exiled.definition != receipt.before.definition
    {
        return Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "encore_tokens departed graveyard card is no longer available in exile",
        ));
    }
    let actor = entry.object.controller;
    if !state.player(actor).is_ok_and(|player| player.in_game) {
        return Ok(completed(false));
    }
    let opponents: Vec<SeatId> = state
        .players()
        .iter()
        .filter(|player| player.id != actor && player.in_game)
        .map(|player| player.id)
        .collect();
    if opponents.is_empty() {
        return Ok(completed(false));
    }
    let form = CopiedTokenForm {
        definition: exiled.definition.clone(),
        source: exiled_ref,
        additional_type: None,
        exception: Some(TokenCopyException {
            add_keywords: vec![Keyword::Haste],
            ..TokenCopyException::default()
        }),
    };
    let CopyPlan::GraveyardCopiedForm(form) = plan_graveyard_copy(state, catalog, entry, form)?
    else {
        return Err(invalid_state(
            "encore_tokens expected GraveyardCopiedForm copy plan",
        ));
    };
    let (card_types, subtypes) = catalog
        .card(&form.definition)
        .map(|def| (def.card_types.clone(), def.subtypes.clone()))
        .unwrap_or_default();
    let per_opponent =
        resolve_token_creation_count(state, catalog, actor, 1, card_types, subtypes)?;
    if per_opponent == 0 {
        return Ok(completed(false));
    }
    let capacity = opponents
        .len()
        .saturating_mul(usize::try_from(per_opponent).unwrap_or(0));
    let mut created = Vec::with_capacity(capacity);
    let mut assigned = Vec::with_capacity(capacity);
    for opponent in opponents {
        for _ in 0..per_opponent {
            let token = state
                .create_copied_token(catalog, actor, actor, form.clone())
                .map_err(|error| effect_error(entry, error))?;
            created.push(token);
            assigned.push((token, opponent));
        }
    }
    let created = finalize_created_tokens(
        state,
        catalog,
        entry,
        actor,
        created,
        false,
        None,
        Some(TokenCleanup::SacrificeAtEndStep),
        false,
    )?;
    let current_turn = scheduler::turn(state).number;
    for (token, defender) in assigned {
        if created.contains(&token)
            && state
                .object(token)
                .is_ok_and(|card| card.zone == Zone::Battlefield && card.controller == actor)
        {
            state.forced_attack_targets.push(ForcedAttackTarget {
                attacker: token,
                defender,
                turn: current_turn,
            });
        }
    }
    Ok(completed(!created.is_empty()))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::cost::{CostDeclaration, CostSlotId, PaidCostReceipt, PaidObjectCost};
    use crate::game::artifacts::{
        AbilityKind, CardDefinition, CardProvenance, CardType, ManaColor, ManaCost,
        fixture_ability, fixture_catalog_v6,
    };
    use crate::game::combat::{AttackDuty, AttackRecipient, attack_objective};
    use crate::game::events::{self, DepartureCause, DepartureDemand, PaidDepartureKind, ZoneProposal};
    use crate::game::layers;
    use crate::game::scheduler::{DelayedCleanupKind, ProgramRef, StackKind, StackObject, Step};
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, StackId};
    use std::collections::BTreeSet;

    const ENCORE_CARD_ID: &str = "30000000-0000-0000-0000-000000000141";

    fn encore_creature() -> CardDefinition {
        let pin = "1".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: ENCORE_CARD_ID.into(),
            name: "Encore Test Creature".into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec!["spirit".into()],
            power: Some(3),
            toughness: Some(2),
            keywords: vec![],
            colors: vec![ManaColor::White],
            color_identity: vec![ManaColor::White],
            mana_cost: Some(ManaCost {
                generic: 3,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![fixture_ability(
                format!("{ENCORE_CARD_ID}:encore"),
                AbilityKind::Spell,
                vec![],
                vec![],
            )],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    fn setup_state(
        catalog: &Catalog,
        player_count: usize,
        step: Step,
        turn_number: u64,
        pay_exile: bool,
    ) -> (State, ObjectRef, StackEntry) {
        let players: Vec<FixturePlayer> = (0..player_count)
            .map(|idx| FixturePlayer {
                label: format!("P{idx}"),
                life: 40,
            })
            .collect();
        let mut state = State::from_fixture(
            catalog,
            Fixture {
                game_id: "encore-tokens-test".into(),
                seed: 141,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players,
                cards: vec![FixtureCard {
                    definition: ENCORE_CARD_ID.into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone: Zone::Graveyard,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .unwrap();
        state.scheduler.turn.number = turn_number;
        state.scheduler.turn.step = step;
        let grave_id = state.objects_in(SeatId(0), Zone::Graveyard)[0];
        let grave_ref = state.card(grave_id).unwrap().reference();
        let ability_id = format!("{ENCORE_CARD_ID}:encore");
        let paid_cost = if pay_exile {
            let arrivals = events::move_zones_for_cost(
                &mut state,
                catalog,
                vec![(
                    ZoneProposal {
                        object: grave_ref,
                        origin: Zone::Graveyard,
                        owner: SeatId(0),
                        destination: Zone::Exile,
                        controller: None,
                        discard_actor: None,
                    },
                    DepartureCause::PaidCost {
                        payer: SeatId(0),
                        ability: ability_id.clone(),
                        cost_slot: CostSlotId::SOURCE,
                        operation: PaidDepartureKind::Exile,
                    },
                    DepartureDemand::default(),
                )],
            )
            .unwrap();
            Some(PaidCostReceipt {
                payer: SeatId(0),
                announced_source: grave_ref,
                ability: ability_id.clone(),
                declaration: CostDeclaration::default(),
                mana_spent: [0; 6],
                spent_sources: vec![],
                default_destination: None,
                intrinsic_counter_prohibition: false,
                objects: vec![],
                source_damage: None,
                source_payment: Some(PaidObjectCost {
                    slot: CostSlotId::SOURCE,
                    occurrence: 0,
                    object: grave_ref,
                    departure_event: arrivals[0].event,
                    tap_paid: false,
                }),
                counter: None,
                activation_price: None,
                granted_play: None,
            })
        } else {
            None
        };
        let entry = StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost,
            previous_effect_result: None,
            action_announcement: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            object: StackObject {
                controller: SeatId(0),
                kind: StackKind::ActivatedAbility,
                source: Some(grave_ref),
                program: ProgramRef {
                    card: ENCORE_CARD_ID.into(),
                    ability: Some(ability_id),
                },
                targets: vec![],
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        };
        (state, grave_ref, entry)
    }

    #[test]
    fn encore_creates_hasted_forced_attacker_per_living_opponent_with_end_step_sacrifice() {
        let catalog = fixture_catalog_v6(vec![encore_creature()]).unwrap();
        let (mut state, _grave, entry) =
            setup_state(&catalog, 4, Step::PrecombatMain, 3, true);

        let progress = execute_encore_tokens(&mut state, &catalog, &entry).unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(crate::game::effects::InstructionOutcome::Applied)
        ));

        let tokens: Vec<ObjectRef> = state
            .battlefield()
            .filter(|card| card.kind == ObjectKind::Token && card.controller == SeatId(0))
            .map(|card| card.reference())
            .collect();
        assert_eq!(tokens.len(), 3);

        // Each token has zone-object haste and is scheduled for sacrifice at this turn's end step.
        let cleanups = state.scheduler.end_cleanups.entries();
        assert_eq!(cleanups.len(), 3);
        let mut assigned_defenders = BTreeSet::new();
        for token in &tokens {
            let facts = layers::current_characteristics(&state, &catalog, *token)
                .unwrap()
                .expect("token characteristics");
            assert!(facts.has_keyword(Keyword::Haste));
            assert_eq!(facts.power, Some(3));
            assert_eq!(facts.toughness, Some(2));
            let cleanup = cleanups
                .iter()
                .find(|row| row.object == *token)
                .expect("scheduled end-step sacrifice");
            assert_eq!(cleanup.kind, DelayedCleanupKind::TokenSacrificeAtEndStep);
            assert_eq!(cleanup.due_turn, 3);
            let opp = state
                .forced_attack_player(*token, 3)
                .expect("forced attack target on turn 3");
            assert_ne!(opp, SeatId(0));
            assert!(assigned_defenders.insert(opp));
            assert_eq!(state.forced_attack_player(*token, 4), None);

            // AttackDuty::AttacksPlayerIfAble narrows the legal aim to that exact opponent.
            let choices = [
                AttackRecipient::Player(SeatId(1)),
                AttackRecipient::Player(SeatId(2)),
                AttackRecipient::Player(SeatId(3)),
            ];
            let reqs = attack_objective(*token, &choices, [AttackDuty::AttacksPlayerIfAble(opp)]);
            assert_eq!(reqs.len(), 1);
            assert_eq!(reqs[0].acceptable.len(), 1);
            assert_eq!(
                reqs[0].acceptable.iter().next().unwrap().opponent,
                AttackRecipient::Player(opp)
            );
        }
        assert_eq!(
            assigned_defenders,
            BTreeSet::from([SeatId(1), SeatId(2), SeatId(3)])
        );

        // Eliminating an opponent drops the forced-attack target without touching others.
        state.player_mut(SeatId(2)).unwrap().in_game = false;
        let active_forced = tokens
            .iter()
            .filter_map(|t| state.forced_attack_player(*t, 3))
            .collect::<BTreeSet<_>>();
        assert_eq!(active_forced, BTreeSet::from([SeatId(1), SeatId(3)]));
    }

    #[test]
    fn encore_skips_eliminated_opponents_and_rolls_end_step_cleanup_past_end_step() {
        let catalog = fixture_catalog_v6(vec![encore_creature()]).unwrap();
        let (mut state, _grave, entry) = setup_state(&catalog, 3, Step::End, 5, true);
        state.player_mut(SeatId(1)).unwrap().in_game = false;

        let progress = execute_encore_tokens(&mut state, &catalog, &entry).unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(crate::game::effects::InstructionOutcome::Applied)
        ));
        let tokens: Vec<ObjectRef> = state
            .battlefield()
            .filter(|card| card.kind == ObjectKind::Token)
            .map(|card| card.reference())
            .collect();
        assert_eq!(tokens.len(), 1);
        assert_eq!(state.forced_attack_player(tokens[0], 5), Some(SeatId(2)));
        assert_eq!(state.scheduler.end_cleanups.entries()[0].due_turn, 6);
    }

    #[test]
    fn encore_returns_false_with_zero_living_opponents() {
        let catalog = fixture_catalog_v6(vec![encore_creature()]).unwrap();
        let (mut state, _grave, entry) =
            setup_state(&catalog, 2, Step::PrecombatMain, 1, true);
        state.player_mut(SeatId(1)).unwrap().in_game = false;

        let progress = execute_encore_tokens(&mut state, &catalog, &entry).unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(crate::game::effects::InstructionOutcome::Skipped)
        ));
        assert!(state.forced_attack_targets.is_empty());
        assert!(state.scheduler.end_cleanups.is_empty());
    }

    #[test]
    fn encore_rejects_missing_paid_departure_source_and_schema_v5() {
        let catalog_v6 = fixture_catalog_v6(vec![encore_creature()]).unwrap();

        // Missing paid graveyard-to-exile departure receipt.
        let (mut state, _grave, entry_unpaid) =
            setup_state(&catalog_v6, 2, Step::PrecombatMain, 1, false);
        let err = execute_encore_tokens(&mut state, &catalog_v6, &entry_unpaid).unwrap_err();
        assert_eq!(err.code, ErrorCode::UnsupportedCapability);

        // Missing source provenance.
        let (mut state, _grave, mut entry_no_src) =
            setup_state(&catalog_v6, 2, Step::PrecombatMain, 1, true);
        entry_no_src.object.source = None;
        assert!(execute_encore_tokens(&mut state, &catalog_v6, &entry_no_src).is_err());

        // Schema v3 (< 6) rejected.
        let catalog_v3 = crate::game::artifacts::fixture_catalog(vec![encore_creature()]).unwrap();
        let (mut state_v3, _grave, entry_v3) =
            setup_state(&catalog_v3, 2, Step::PrecombatMain, 1, true);
        let err_v3 = execute_encore_tokens(&mut state_v3, &catalog_v3, &entry_v3).unwrap_err();
        assert_eq!(err_v3.code, ErrorCode::UnsupportedCapability);
    }
}
