//! Execution helper for `Operation::AddMana`.
//!
//! Covers all six `ManaColor` values (WUBRGC), fixed and dynamic `AmountExpr`
//! magnitudes, `ManaRetention` boundaries (`end_of_step`, `end_of_combat`,
//! `end_of_turn`), `ManaSpendRestriction`, and both `$controller` and
//! `$context.player` recipients.
//!
//! The mana production event owner commits each lot and its receipt together.

use super::{EffectProgress, completed, effect_error, invalid_state};
use crate::game::artifacts::quantity::AmountExpr;
use crate::game::artifacts::{
    AbilityId, Catalog, ManaBundle, ManaColor, ManaRetention, ManaSpendRestriction,
};
use crate::game::events::{self, EventId, EventKind};
use crate::game::scheduler::StackEntry;
use crate::game::state::{ObjectRef, SeatId, State};
use crate::game::wire::{Error, ErrorCode};

/// Target player binding for `Operation::AddMana`.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub(super) enum ManaRecipient {
    /// `$controller`: the controller of the resolving stack object.
    #[default]
    Controller,
    /// `$context.player`: the player bound to the triggering event occurrence.
    ContextPlayer,
}

/// Distilled record of a committed `Operation::AddMana` execution.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(super) struct ManaEffectOutcome {
    pub(super) seat: SeatId,
    pub(super) source: ObjectRef,
    pub(super) ability: Option<AbilityId>,
    pub(super) bundle: ManaBundle,
    pub(super) retain_until: ManaRetention,
    pub(super) spend_restriction: Option<ManaSpendRestriction>,
    pub(super) snow: bool,
    pub(super) treasure: bool,
    pub(super) cause: Option<EventId>,
}

/// Execute `Operation::AddMana` for the resolving entry's controller.
pub(super) fn execute(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    color: ManaColor,
    amount: &AmountExpr,
    retain_until: ManaRetention,
    spend_restriction: Option<ManaSpendRestriction>,
) -> Result<EffectProgress, Error> {
    execute_for_recipient(
        state,
        catalog,
        entry,
        color,
        amount,
        retain_until,
        spend_restriction,
        ManaRecipient::Controller,
    )
    .map(|outcome| completed(outcome.is_some()))
}

/// Execute `Operation::AddMana` for an explicit `ManaRecipient`
/// (`$controller` or `$context.player`).
pub(super) fn execute_for_recipient(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    color: ManaColor,
    amount: &AmountExpr,
    retain_until: ManaRetention,
    spend_restriction: Option<ManaSpendRestriction>,
    recipient: ManaRecipient,
) -> Result<Option<ManaEffectOutcome>, Error> {
    if catalog.schema_version() < 6 {
        return Err(Error::unsupported(
            "mana.effect.add_mana",
            entry
                .object
                .program
                .ability
                .as_deref()
                .unwrap_or(&entry.object.program.card),
            "Operation::AddMana requires schema version 6",
        ));
    }
    if spend_restriction
        .as_ref()
        .is_some_and(ManaSpendRestriction::requires_v6)
        && catalog.schema_version() < 6
    {
        return Err(Error::unsupported(
            "mana.effect.spend_restriction",
            entry
                .object
                .program
                .ability
                .as_deref()
                .unwrap_or(&entry.object.program.card),
            "mana spend restriction requires schema version 6",
        ));
    }
    let seat = resolve_recipient(state, entry, recipient)?;
    if !state.player(seat).map_err(|e| effect_error(entry, e))?.in_game {
        return Ok(None);
    }
    let units = resolve_amount(state, catalog, entry, amount)?;
    if units == 0 {
        return Ok(None);
    }
    let source = entry
        .object
        .source
        .ok_or_else(|| invalid_state("add mana effect lacks its exact source object"))?;
    let bundle = mana_bundle(color, units);
    let event = events::produce_fixed_effect_mana(
        state, catalog, entry, seat, bundle, retain_until, spend_restriction.clone(),
    )
    .map_err(|error| effect_error(entry, error))?;
    let receipt = events::event_at(state, event)
        .ok_or_else(|| invalid_state("missing committed effect mana event"))?;
    let EventKind::ManaProduced { snow, treasure, .. } = &receipt.kind else {
        return Err(invalid_state("unexpected effect mana receipt kind"));
    };

    Ok(Some(ManaEffectOutcome {
        seat,
        source,
        ability: entry.object.program.ability.clone(),
        bundle,
        retain_until,
        spend_restriction,
        snow: *snow,
        treasure: *treasure,
        cause: receipt.cause,
    }))
}

/// Build a single-color `ManaBundle` for any of the six WUBRGC colors.
pub(super) const fn mana_bundle(color: ManaColor, amount: u32) -> ManaBundle {
    let mut bundle = [0u32; 6];
    bundle[color.index()] = amount;
    bundle
}

/// Evaluate a fixed or dynamic `AmountExpr` to a non-negative mana magnitude.
pub(super) fn resolve_amount(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    amount: &AmountExpr,
) -> Result<u32, Error> {
    super::amounts::magnitude(state, catalog, entry, amount)
}

/// Resolve `$controller` or `$context.player` for an `AddMana` instruction.
pub(super) fn resolve_recipient(
    state: &State,
    entry: &StackEntry,
    recipient: ManaRecipient,
) -> Result<SeatId, Error> {
    match recipient {
        ManaRecipient::Controller => Ok(entry.object.controller),
        ManaRecipient::ContextPlayer => {
            let receipt = entry.trigger_occurrence.ok_or_else(|| {
                Error::new(
                    ErrorCode::InvalidState,
                    "$context.player mana requires a triggering occurrence receipt",
                )
            })?;
            let event_id = receipt.discovery.unwrap_or(receipt.cause);
            let event = events::event_at(state, event_id).ok_or_else(|| {
                Error::new(
                    ErrorCode::InvalidState,
                    "$context.player mana occurrence event is missing from journal",
                )
            })?;
            event_context_player(&event.kind).ok_or_else(|| {
                Error::new(
                    ErrorCode::InvalidState,
                    "$context.player mana triggering event carries no player",
                )
            })
        }
    }
}

/// Extract the acting/subject player from a triggering `EventKind`.
fn event_context_player(kind: &EventKind) -> Option<SeatId> {
    match kind {
        EventKind::Scheduler(crate::game::scheduler::SchedulerEvent::TurnBegan {
            active, ..
        }) => Some(*active),
        EventKind::Scheduler(crate::game::scheduler::SchedulerEvent::StepBegan {
            active, ..
        }) => Some(*active),
        EventKind::SpellCast { seat, .. }
        | EventKind::AbilityActivated { seat, .. }
        | EventKind::ManaProduced { seat, .. }
        | EventKind::TriggeredManaProduced { seat, .. } => Some(*seat),
        EventKind::Combat(crate::game::combat::CombatEvent::AttackersDeclared {
            player, ..
        }) => Some(*player),
        _ => None,
    }
}

/// Determine whether a lot with `retain_until` survives clearing at `boundary`.
///
/// Clearing order within a turn: `EndOfStep` < `EndOfCombat` < `EndOfTurn`.
pub(super) const fn retention_survives(
    retain_until: ManaRetention,
    boundary: ManaRetention,
) -> bool {
    match (retain_until, boundary) {
        (ManaRetention::EndOfStep, _) => false,
        (ManaRetention::EndOfCombat, ManaRetention::EndOfStep) => true,
        (ManaRetention::EndOfCombat, ManaRetention::EndOfCombat | ManaRetention::EndOfTurn) => false,
        (ManaRetention::EndOfTurn, ManaRetention::EndOfStep | ManaRetention::EndOfCombat) => true,
        (ManaRetention::EndOfTurn, ManaRetention::EndOfTurn) => false,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::quantity::{ObjectRead, QueryDomain, QueryQuantity, QueryReduction};
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, CardDefinition, CardProvenance, CardType, ManaCost,
        ObjectPredicate, Operation, fixture_catalog_v6_with_tokens,
    };
    use crate::game::events::{TriggerContext, TriggerId, TriggerReceiptId};
    use crate::game::scheduler::{ProgramRef, StackKind, StackObject, Step};
    use crate::game::state::{
        Fixture, FixtureCard, FixturePlayer, GameConfig, StackId, Zone,
    };

    const A: SeatId = SeatId(0);
    const B: SeatId = SeatId(1);
    const SPELL_ID: &str = "20000000-0000-0000-0000-000000000001";
    const CREATURE_ID: &str = "20000000-0000-0000-0000-000000000002";

    fn card_def(id: &str, name: &str, card_type: CardType, ability: AbilityDefinition) -> CardDefinition {
        let pin = "1".repeat(64);
        let is_creature = card_type == CardType::Creature;
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: name.into(),
            card_types: vec![card_type],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: is_creature.then_some(2),
            toughness: is_creature.then_some(2),
            keywords: vec![],
            colors: vec![ManaColor::Black],
            color_identity: vec![ManaColor::Black],
            mana_cost: Some(ManaCost {
                generic: 0,
                colored: [0, 0, 1, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![ability],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
                saga_final_chapter: None,
        }
    }

    fn setup_state(op: Operation) -> (Catalog, State, StackEntry) {
        let spell = card_def(
            SPELL_ID,
            "Dark Ritual Fixture",
            CardType::Instant,
            AbilityDefinition {
                id: format!("{SPELL_ID}:spell"),
                kind: AbilityKind::Spell,
                targets: vec![],
                instructions: vec![op],
                costs: None,
                modes: vec![],
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: vec![],
            },
        );
        let creature = card_def(
            CREATURE_ID,
            "Firebender Fixture",
            CardType::Creature,
            AbilityDefinition {
                id: format!("{CREATURE_ID}:spell"),
                kind: AbilityKind::Spell,
                targets: vec![],
                instructions: vec![],
                costs: None,
                modes: vec![],
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: vec![],
            },
        );
        let catalog = fixture_catalog_v6_with_tokens(vec![spell, creature], vec![])
            .expect("valid mana_op fixture catalog");
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "mana-op-unit".into(),
                seed: 42,
                first_player: A,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer { label: "A".into(), life: 40 },
                    FixturePlayer { label: "B".into(), life: 40 },
                ],
                cards: vec![
                    FixtureCard {
                        definition: SPELL_ID.into(),
                        owner: A,
                        controller: A,
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: CREATURE_ID.into(),
                        owner: A,
                        controller: A,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .expect("valid mana_op fixture state");
        let hand_id = state.objects_in(A, Zone::Hand)[0];
        let hand_ref = state.card(hand_id).unwrap().reference();
        let source = state
            .move_object(hand_ref, Zone::Stack, Some(A))
            .expect("move fixture spell to stack");
        let entry = StackEntry {
            id: StackId(1),
            trigger_context: TriggerContext::None,
            trigger_source_damage: None,
            trigger_occurrence: None,
            public_announcement: None,
            paid_cost: None,
            action_announcement: None,
            note: None,
            previous_effect_result: None,
            triggered_modes: vec![],
            triggered_target_groups: vec![],
            triggered_damage_shares: vec![],
            trigger_declaration: None,
            ward_payment: None,
            counter_target_snapshot: None,
            is_copy: false,
            object: StackObject {
                kind: StackKind::Spell,
                controller: A,
                source: Some(source),
                program: ProgramRef {
                    card: SPELL_ID.into(),
                    ability: Some(format!("{SPELL_ID}:spell")),
                },
                targets: vec![],
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        };
        (catalog, state, entry)
    }

    #[test]
    fn dark_ritual_adds_three_black_mana_end_of_step() {
        let op = Operation::AddMana {
            color: ManaColor::Black,
            amount: AmountExpr::Fixed(3),
            retain_until: ManaRetention::EndOfStep,
            spend_restriction: None,
            recipient: None,
        };
        let (catalog, mut state, entry) = setup_state(op);

        let outcome = execute_for_recipient(
            &mut state,
            &catalog,
            &entry,
            ManaColor::Black,
            &AmountExpr::Fixed(3),
            ManaRetention::EndOfStep,
            None,
            ManaRecipient::Controller,
        )
        .expect("Dark Ritual execution succeeds")
        .expect("produced mana");

        assert_eq!(outcome.seat, A);
        assert_eq!(outcome.bundle, [0, 0, 3, 0, 0, 0]);
        assert_eq!(outcome.retain_until, ManaRetention::EndOfStep);
        assert_eq!(outcome.spend_restriction, None);
        assert_eq!(state.player(A).unwrap().mana, [0, 0, 3, 0, 0, 0]);
        let lots = state.mana_source_lots(A).unwrap();
        assert_eq!(lots.len(), 1);
        assert_eq!(lots[0].bundle, [0, 0, 3, 0, 0, 0]);
        assert_eq!(lots[0].restriction, None);
        let event = lots[0].production_event.expect("mana must carry its production event");
        assert!(matches!(
            &events::event_at(&state, event).unwrap().kind,
            EventKind::ManaProduced { seat, source, ability, bundle, restriction: None, .. }
                if *seat == A && *source == outcome.source
                    && Some(ability) == outcome.ability.as_ref() && *bundle == outcome.bundle
        ));

        // Verify all 6 WUBRGC bundle slots map cleanly.
        assert_eq!(mana_bundle(ManaColor::White, 1), [1, 0, 0, 0, 0, 0]);
        assert_eq!(mana_bundle(ManaColor::Blue, 2), [0, 2, 0, 0, 0, 0]);
        assert_eq!(mana_bundle(ManaColor::Black, 3), [0, 0, 3, 0, 0, 0]);
        assert_eq!(mana_bundle(ManaColor::Red, 4), [0, 0, 0, 4, 0, 0]);
        assert_eq!(mana_bundle(ManaColor::Green, 5), [0, 0, 0, 0, 5, 0]);
        assert_eq!(mana_bundle(ManaColor::Colorless, 6), [0, 0, 0, 0, 0, 6]);
    }

    #[test]
    fn fixed_triggered_mana_requires_an_occurrence_before_credit() {
        let op = Operation::AddMana {
            color: ManaColor::Red,
            amount: AmountExpr::Fixed(2),
            retain_until: ManaRetention::EndOfCombat,
            spend_restriction: None,
            recipient: None,
        };
        let (catalog, mut state, mut entry) = setup_state(op);
        entry.object.kind = StackKind::TriggeredAbility;
        let execute = |state: &mut State, entry: &StackEntry| {
            execute_for_recipient(
                state, &catalog, entry, ManaColor::Red, &AmountExpr::Fixed(2),
                ManaRetention::EndOfCombat, None, ManaRecipient::Controller,
            )
        };
        assert!(execute(&mut state, &entry).is_err());
        assert_eq!(state.player(A).unwrap().mana, [0; 6]);
        assert!(state.mana_source_lots(A).unwrap().is_empty());
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = A;
        state.scheduler.turn.step = Step::PrecombatMain;
        state.scheduler.step_occurrence = 1;
        let cause = events::publish_step(&mut state, &catalog, 1, A, Step::PrecombatMain).unwrap();
        entry.trigger_occurrence = Some(TriggerReceiptId { id: TriggerId(1), cause, discovery: None });
        let outcome = execute(&mut state, &entry).unwrap().unwrap();
        let lot = &state.mana_source_lots(A).unwrap()[0];
        assert_eq!(lot.retain_until, Some(crate::game::state::ManaRetention::EndOfCombat));
        assert_eq!(outcome.cause, Some(cause));
        assert_eq!(events::event_at(&state, lot.production_event.unwrap()).unwrap().cause, Some(cause));
    }

    #[test]
    fn firebending_end_of_combat_retention_and_pool_commit() {
        assert!(!retention_survives(ManaRetention::EndOfStep, ManaRetention::EndOfStep));
        assert!(retention_survives(ManaRetention::EndOfCombat, ManaRetention::EndOfStep));
        assert!(!retention_survives(ManaRetention::EndOfCombat, ManaRetention::EndOfCombat));
        assert!(!retention_survives(ManaRetention::EndOfCombat, ManaRetention::EndOfTurn));
        assert!(retention_survives(ManaRetention::EndOfTurn, ManaRetention::EndOfStep));
        assert!(retention_survives(ManaRetention::EndOfTurn, ManaRetention::EndOfCombat));
        assert!(!retention_survives(ManaRetention::EndOfTurn, ManaRetention::EndOfTurn));

        let op = Operation::AddMana {
            color: ManaColor::Red,
            amount: AmountExpr::Fixed(2),
            retain_until: ManaRetention::EndOfCombat,
            spend_restriction: None,
            recipient: None,
        };
        let (catalog, mut state, entry) = setup_state(op);

        let outcome = execute_for_recipient(
            &mut state,
            &catalog,
            &entry,
            ManaColor::Red,
            &AmountExpr::Fixed(2),
            ManaRetention::EndOfCombat,
            None,
            ManaRecipient::Controller,
        )
        .expect("Firebending execution succeeds")
        .expect("produced mana");

        assert_eq!(outcome.bundle, [0, 0, 0, 2, 0, 0]);
        assert_eq!(outcome.retain_until, ManaRetention::EndOfCombat);
        assert_eq!(state.player(A).unwrap().mana, [0, 0, 0, 2, 0, 0]);
        assert_eq!(state.mana_source_lots(A).unwrap().len(), 1);
    }

    #[test]
    fn spend_restriction_records_nonartifact_prohibited_and_creature_only() {
        let op = Operation::AddMana {
            color: ManaColor::Colorless,
            amount: AmountExpr::Fixed(2),
            retain_until: ManaRetention::EndOfStep,
            spend_restriction: Some(ManaSpendRestriction::NonartifactSpellProhibited),
            recipient: None,
        };
        let (catalog, mut state, entry) = setup_state(op);

        let outcome = execute_for_recipient(
            &mut state,
            &catalog,
            &entry,
            ManaColor::Colorless,
            &AmountExpr::Fixed(2),
            ManaRetention::EndOfStep,
            Some(ManaSpendRestriction::NonartifactSpellProhibited),
            ManaRecipient::Controller,
        )
        .expect("restricted mana execution succeeds")
        .expect("produced restricted mana");

        assert_eq!(
            outcome.spend_restriction,
            Some(ManaSpendRestriction::NonartifactSpellProhibited)
        );
        let tiers = state.restricted_mana_tiers(A).unwrap();
        assert_eq!(tiers.nonartifact_prohibited, [0, 0, 0, 0, 0, 2]);
        assert_eq!(tiers.creature_only, [0, 0, 0, 0, 0, 0]);

        execute_for_recipient(
            &mut state,
            &catalog,
            &entry,
            ManaColor::Green,
            &AmountExpr::Fixed(1),
            ManaRetention::EndOfStep,
            Some(ManaSpendRestriction::CreatureSpellOnly),
            ManaRecipient::Controller,
        )
        .expect("creature-only mana execution succeeds")
        .expect("produced creature-only mana");

        let tiers = state.restricted_mana_tiers(A).unwrap();
        assert_eq!(tiers.nonartifact_prohibited, [0, 0, 0, 0, 0, 2]);
        assert_eq!(tiers.creature_only, [0, 0, 0, 0, 1, 0]);
        assert_eq!(state.player(A).unwrap().mana, [0, 0, 0, 0, 1, 2]);
    }

    #[test]
    fn context_player_recipient_resolves_from_trigger_occurrence() {
        let op = Operation::AddMana {
            color: ManaColor::Red,
            amount: AmountExpr::Fixed(1),
            retain_until: ManaRetention::EndOfStep,
            spend_restriction: None,
            recipient: None,
        };
        let (catalog, mut state, mut entry) = setup_state(op);

        // Missing trigger receipt must fail closed.
        assert!(resolve_recipient(&state, &entry, ManaRecipient::ContextPlayer).is_err());

        // Publish a StepBegan event for seat B and bind it to trigger_occurrence.
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = B;
        state.scheduler.turn.step = Step::PrecombatMain;
        state.scheduler.step_occurrence = 1;
        let step_event = events::publish_step(&mut state, &catalog, 1, B, Step::PrecombatMain)
            .expect("publish StepBegan");
        entry.trigger_occurrence = Some(TriggerReceiptId {
            id: TriggerId(1),
            cause: step_event,
            discovery: None,
        });

        let resolved = resolve_recipient(&state, &entry, ManaRecipient::ContextPlayer)
            .expect("resolve $context.player to seat B");
        assert_eq!(resolved, B);

        let outcome = execute_for_recipient(
            &mut state,
            &catalog,
            &entry,
            ManaColor::Red,
            &AmountExpr::Fixed(1),
            ManaRetention::EndOfStep,
            None,
            ManaRecipient::ContextPlayer,
        )
        .expect("execute for $context.player")
        .expect("produced mana for seat B");
        assert_eq!(outcome.seat, B);
        assert_eq!(state.player(B).unwrap().mana, [0, 0, 0, 1, 0, 0]);
        assert_eq!(state.player(A).unwrap().mana, [0, 0, 0, 0, 0, 0]);
    }

    #[test]
    fn dynamic_amount_zero_produces_no_lot() {
        let dynamic_zero = AmountExpr::PublicQuery {
            quantity: QueryQuantity {
                domain: QueryDomain::Battlefield,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Artifact],
                    ..ObjectPredicate::default()
                },
                reduction: QueryReduction::Count,
            },
            read: ObjectRead::Current,
        };
        let op = Operation::AddMana {
            color: ManaColor::Red,
            amount: dynamic_zero.clone(),
            retain_until: ManaRetention::EndOfStep,
            spend_restriction: None,
            recipient: None,
        };
        let (catalog, mut state, entry) = setup_state(op);

        let outcome = execute_for_recipient(
            &mut state,
            &catalog,
            &entry,
            ManaColor::Red,
            &dynamic_zero,
            ManaRetention::EndOfStep,
            None,
            ManaRecipient::Controller,
        )
        .expect("dynamic zero query succeeds");

        assert!(outcome.is_none());
        assert_eq!(state.player(A).unwrap().mana, [0; 6]);
        assert!(state.mana_source_lots(A).unwrap().is_empty());
    }
}

pub(super) fn execute_entry_land_subtype(
    state:&mut State,catalog:&Catalog,entry:&StackEntry,color:ManaColor,subtype:&str,
) -> Result<Option<ManaEffectOutcome>, Error> {
    let (land, _) = super::bindings::bound_entry_controller(state,entry)?;
    let present=crate::game::layers::current_characteristics(state,catalog,land)?;
    let facts=present.as_ref().or_else(|| crate::game::events::departure(state,land)
        .and_then(|receipt|receipt.effective()));
    if !facts.is_some_and(|facts| facts.subtypes.iter().any(|name| name.eq_ignore_ascii_case(subtype))) {
        return Ok(None);
    }
    execute_for_recipient(state,catalog,entry,color,&AmountExpr::Fixed(1),
        ManaRetention::EndOfStep,None,ManaRecipient::Controller)
}
