//! Suspendable runtime execution for `Operation::ChooseOption` (CR 608.2d).
//!
//! Presents a public closed-domain scalar option prompt whose option IDs are
//! canonical string indices (`"0"`, `"1"`, ...) addressing the immutable
//! `options: Vec<Vec<Operation>>` branches in `catalog` at `self.path`.
//! All actor, anchor, target, and closed-domain reply checks run before any
//! state mutation.

use super::{
    EffectProgress, batch, bindings, completed, execute_v4_path, invalid_state, path,
};
use crate::game::artifacts::instruction::Operation;
use crate::game::artifacts::instruction_path::{InstructionBranch, InstructionPath};
use crate::game::artifacts::Catalog;
use crate::game::scheduler::StackEntry;
use crate::game::state::{SeatId, StackId, State};
use crate::game::wire::{
    ChoiceSlot, ChoiceValue, Error, ErrorCode, ErrorContext, Selection,
};
use serde::{Deserialize, Serialize};

/// Wire choice slot ID for `Operation::ChooseOption`.
pub(crate) const CHOOSE_OPTION: &str = "choose_option";

/// Held prompt state for `Operation::ChooseOption`.
///
/// Option branches stay immutable inside `catalog` at `path`; this continuation
/// carries only the authenticated stack anchor, instruction path, and actor.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct ChooseOptionRequest {
    stack: StackId,
    path: InstructionPath,
    actor: SeatId,
}

impl ChooseOptionRequest {
    /// Prepare a suspendable prompt for `Operation::ChooseOption`.
    ///
    /// Returns `Ok(None)` when the single bound chooser is no longer in the
    /// game or when an optional `target` slot no longer refers to a live
    /// object/player/stack item. Fails closed on schema < 6, unchecked
    /// preflight, invalid operands, multi-player recipients, or branch counts
    /// exceeding `InstructionBranch::OptionBranch`'s `u16` index space.
    pub(crate) fn prepare(
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        instruction_path: InstructionPath,
    ) -> Result<Option<Self>, Error> {
        if catalog.schema_version() < 6 {
            return Err(invalid_state(
                "choose_option requires artifact schema 6",
            ));
        }
        let (stack, root) = anchor(entry)?;
        if instruction_path.root() != root {
            return Err(invalid_state(
                "choose_option path does not match the active stack cursor",
            ));
        }
        let operation = path::operation_at(catalog, entry, &instruction_path)?;
        operation.validate()?;
        let Operation::ChooseOption {
            player,
            options,
            target,
        } = operation
        else {
            return Err(invalid_state(
                "choose_option continuation requires Operation::ChooseOption",
            ));
        };
        validate_option_count(options.len())?;
        if let Some(slot) = target
            && bindings::current_bound_target(state, entry, usize::from(*slot))?.is_none()
        {
            return Ok(None);
        }
        let Some(actor) = resolve_actor(state, catalog, entry, player)? else {
            return Ok(None);
        };
        Ok(Some(Self {
            stack,
            path: instruction_path,
            actor,
        }))
    }

    pub(crate) fn path(&self) -> &InstructionPath {
        &self.path
    }

    pub(crate) fn actor(&self) -> SeatId {
        self.actor
    }

    /// Re-verify stack anchor, schema, authored `ChooseOption`, live bound
    /// target (when present), and single live actor identity.
    pub(crate) fn validate(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        self.validate_option_count(state, catalog, entry).map(|_| ())
    }

    fn validate_option_count(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<usize, Error> {
        if catalog.schema_version() < 6 {
            return Err(invalid_state(
                "choose_option requires artifact schema 6",
            ));
        }
        let (stack, root) = anchor(entry)?;
        if self.stack != stack || self.path.root() != root {
            return Err(invalid_state(
                "choose_option continuation lost its active stack anchor",
            ));
        }
        let operation = path::operation_at(catalog, entry, &self.path)?;
        operation.validate()?;
        let Operation::ChooseOption {
            player,
            options,
            target,
        } = operation
        else {
            return Err(invalid_state(
                "choose_option continuation lost its authored parent",
            ));
        };
        validate_option_count(options.len())?;
        if let Some(slot) = target
            && bindings::current_bound_target(state, entry, usize::from(*slot))?.is_none()
        {
            return Err(invalid_state(
                "choose_option continuation lost its announced target",
            ));
        }
        let resolved = resolve_actor(state, catalog, entry, player)?;
        if resolved != Some(self.actor) {
            return Err(invalid_state(
                "choose_option reply belongs to a different or departed player",
            ));
        }
        Ok(options.len())
    }

    /// Build the public closed-domain prompt slot for this `ChooseOption`.
    pub(crate) fn slot(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error> {
        let option_count = self.validate_option_count(state, catalog, entry)?;
        Ok(build_slot(option_count))
    }

    /// Validate `actor` and `selection` against the closed option domain before
    /// any mutation, then execute the selected `InstructionBranch::OptionBranch`.
    ///
    /// Selecting an empty branch performs no mutation and advances past the
    /// `ChooseOption` node (running any following sibling in the enclosing
    /// path, or returning `Complete(Skipped)` when the root completes).
    pub(crate) fn resume(
        self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        actor: SeatId,
    ) -> Result<EffectProgress, Error> {
        let option_count = self.validate_option_count(state, catalog, entry)?;
        if actor != self.actor {
            return Err(Error::new(
                ErrorCode::ForeignPilot,
                "choose_option reply belongs to another player",
            )
            .with_context(ErrorContext {
                slot: Some(CHOOSE_OPTION.into()),
                source: entry.object.source,
                ability: entry.object.program.ability.clone(),
                controller: Some(entry.object.controller),
            }));
        }
        let index = decode_option_index(selection, option_count)?;
        let actual = path::operation_at(catalog, entry, &self.path)?;
        let branch = InstructionBranch::OptionBranch { index };
        if let Some(child) = path::enter_branch(actual, &self.path, branch)? {
            return execute_v4_path(state, catalog, entry, child);
        }
        if let Some(next) = path::after_child_commit(catalog, entry, &self.path)? {
            return execute_v4_path(state, catalog, entry, next);
        }
        Ok(completed(false))
    }
}

/// Build the public closed-domain `ChoiceSlot` for `option_count` branches.
///
/// Option IDs are canonical base-10 string indices (`"0"`, `"1"`, ...).
pub(crate) fn build_slot(option_count: usize) -> ChoiceSlot {
    ChoiceSlot {
        id: CHOOSE_OPTION.into(),
        min: 1,
        max: 1,
        options: (0..option_count)
            .map(|index| ChoiceValue::Option {
                id: index.to_string(),
            })
            .collect(),
    }
}

/// Strict closed-domain decoder for `Operation::ChooseOption`.
///
/// Rejects missing slots, extra slots, wrong slot names, empty values,
/// duplicate/extra values, non-`Option` values, non-canonical index encodings
/// (e.g. `"00"`, `"+0"`, `" 0"`), and out-of-range/forged option IDs.
pub(crate) fn decode_option_index(selection: &Selection, option_count: usize) -> Result<u16, Error> {
    validate_option_count(option_count)?;
    let values = match selection.choices.as_slice() {
        [choice] if choice.slot == CHOOSE_OPTION => choice.values.as_slice(),
        _ => {
            return Err(slot_error(
                "Expected exactly the offered choose_option slot",
            ));
        }
    };
    let [ChoiceValue::Option { id }] = values else {
        return Err(slot_error("Expected exactly one option choice"));
    };
    let index = id
        .parse::<u16>()
        .ok()
        .filter(|parsed| id == &parsed.to_string() && usize::from(*parsed) < option_count)
        .ok_or_else(|| slot_error("Option was not offered"))?;
    Ok(index)
}

fn anchor(entry: &StackEntry) -> Result<(StackId, usize), Error> {
    if !entry.targets_checked {
        return Err(invalid_state(
            "choose_option instruction has not reached resolution preflight",
        ));
    }
    Ok((entry.id, entry.instruction))
}

fn validate_option_count(option_count: usize) -> Result<(), Error> {
    if option_count == 0 {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "choose_option requires at least one option",
        ));
    }
    let last_index = option_count - 1;
    if u16::try_from(last_index).is_err() {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "choose_option option count exceeds the u16 branch index bound",
        ));
    }
    Ok(())
}

fn resolve_actor(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    player: &crate::game::artifacts::RecipientRef,
) -> Result<Option<SeatId>, Error> {
    let Some(seat) = batch::bound_player(state, catalog, entry, player)? else {
        return Ok(None);
    };
    let live = state.player(seat).map_err(invalid_state)?;
    Ok(live.in_game.then_some(seat))
}

fn slot_error(detail: &str) -> Error {
    Error::new(ErrorCode::InvalidSelection, detail).with_context(ErrorContext {
        slot: Some(CHOOSE_OPTION.into()),
        ..ErrorContext::default()
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::instruction_path::EffectCondition;
    use crate::game::artifacts::quantity::PublicCondition;
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, CardDefinition, CardProvenance, CardType, ManaColor,
        ManaCost, RecipientRef, TargetRequirement, TriggerEvent, fixture_catalog_v6,
    };
    use crate::game::effects::InstructionOutcome;
    use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, Zone};
    use crate::game::wire::{ChoiceInput, Target};

    const SOURCE_ID: &str = "60000000-0000-0000-0000-000000000001";

    fn choose_option_op(target: Option<u8>) -> Operation {
        Operation::ChooseOption {
            player: RecipientRef::Controller,
            options: vec![
                vec![Operation::GainLife { amount: 2 }],
                vec![Operation::GainLife { amount: 7 }],
                vec![],
            ],
            target,
        }
    }

    fn test_catalog(instructions: Vec<Operation>, targets: Vec<TargetRequirement>) -> Catalog {
        let pin = "1".repeat(64);
        fixture_catalog_v6(vec![CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: SOURCE_ID.into(),
            name: "Option Probe".into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: Some(1),
            toughness: Some(1),
            keywords: vec![],
            colors: vec![ManaColor::White],
            color_identity: vec![ManaColor::White],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [1, 0, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![
                AbilityDefinition {
                    id: format!("{SOURCE_ID}:spell"),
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
                AbilityDefinition {
                    id: format!("{SOURCE_ID}:trigger"),
                    kind: AbilityKind::Triggered {
                        event: TriggerEvent::SelfEnteredBattlefield,
                    },
                    targets,
                    instructions,
                    costs: None,
                    modes: vec![],
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: vec![],
                },
            ],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
                saga_final_chapter: None,
        }])
        .unwrap()
    }

    fn test_state(catalog: &Catalog, owner: SeatId) -> State {
        State::from_fixture(
            catalog,
            Fixture {
                game_id: "choose-option-test".into(),
                seed: 11,
                first_player: owner,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![FixtureCard {
                    definition: SOURCE_ID.into(),
                    owner,
                    controller: owner,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .unwrap()
    }

    fn test_entry(controller: SeatId, targets_checked: bool, targets: Vec<Target>) -> StackEntry {
        StackEntry {
            id: StackId(1),
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                controller,
                kind: StackKind::TriggeredAbility,
                source: None,
                program: ProgramRef {
                    card: SOURCE_ID.into(),
                    ability: Some(format!("{SOURCE_ID}:trigger")),
                },
                targets,
            },
            instruction: 0,
            targets_checked,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        }
    }

    fn option_reply(id: &str) -> Selection {
        Selection {
            choices: vec![ChoiceInput {
                slot: CHOOSE_OPTION.into(),
                values: vec![ChoiceValue::Option { id: id.into() }],
            }],
        }
    }

    #[test]
    fn slot_generation_emits_closed_canonical_index_domain() {
        let catalog = test_catalog(vec![choose_option_op(None)], vec![]);
        let state = test_state(&catalog, SeatId(0));
        let entry = test_entry(SeatId(0), true, vec![]);
        let path = InstructionPath::flat(0).unwrap();

        let request = ChooseOptionRequest::prepare(&state, &catalog, &entry, path)
            .unwrap()
            .unwrap();
        let slot = request.slot(&state, &catalog, &entry).unwrap();

        assert_eq!(slot.id, CHOOSE_OPTION);
        assert_eq!(slot.min, 1);
        assert_eq!(slot.max, 1);
        assert_eq!(
            slot.options,
            vec![
                ChoiceValue::Option { id: "0".into() },
                ChoiceValue::Option { id: "1".into() },
                ChoiceValue::Option { id: "2".into() },
            ]
        );
    }

    #[test]
    fn valid_choice_routes_to_selected_option_branch() {
        let catalog = test_catalog(vec![choose_option_op(None)], vec![]);
        let entry = test_entry(SeatId(0), true, vec![]);
        let path = InstructionPath::flat(0).unwrap();

        let mut state_zero = test_state(&catalog, SeatId(0));
        let req_zero =
            ChooseOptionRequest::prepare(&state_zero, &catalog, &entry, path.clone())
                .unwrap()
                .unwrap();
        let progress_zero = req_zero
            .resume(&mut state_zero, &catalog, &entry, &option_reply("0"), SeatId(0))
            .unwrap();
        assert!(matches!(
            progress_zero,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state_zero.player(SeatId(0)).unwrap().life, 42);
        assert_eq!(state_zero.player(SeatId(1)).unwrap().life, 40);

        let mut state_one = test_state(&catalog, SeatId(0));
        let req_one = ChooseOptionRequest::prepare(&state_one, &catalog, &entry, path)
            .unwrap()
            .unwrap();
        let progress_one = req_one
            .resume(&mut state_one, &catalog, &entry, &option_reply("1"), SeatId(0))
            .unwrap();
        assert!(matches!(
            progress_one,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state_one.player(SeatId(0)).unwrap().life, 47);
        assert_eq!(state_one.player(SeatId(1)).unwrap().life, 40);
    }

    #[test]
    fn rejects_wrong_actor_and_malformed_or_forged_choices_without_mutation() {
        let catalog = test_catalog(vec![choose_option_op(None)], vec![]);
        let mut state = test_state(&catalog, SeatId(0));
        let entry = test_entry(SeatId(0), true, vec![]);
        let path = InstructionPath::flat(0).unwrap();
        let request = ChooseOptionRequest::prepare(&state, &catalog, &entry, path)
            .unwrap()
            .unwrap();

        // Wrong actor is rejected with ForeignPilot before any mutation.
        let wrong_actor = request
            .clone()
            .resume(&mut state, &catalog, &entry, &option_reply("0"), SeatId(1))
            .unwrap_err();
        assert_eq!(wrong_actor.code, ErrorCode::ForeignPilot);
        assert_eq!(state.player(SeatId(0)).unwrap().life, 40);

        let invalid_replies = vec![
            // Missing slot.
            Selection { choices: vec![] },
            // Wrong slot ID.
            Selection {
                choices: vec![ChoiceInput {
                    slot: "other_slot".into(),
                    values: vec![ChoiceValue::Option { id: "0".into() }],
                }],
            },
            // Extra slot.
            Selection {
                choices: vec![
                    ChoiceInput {
                        slot: CHOOSE_OPTION.into(),
                        values: vec![ChoiceValue::Option { id: "0".into() }],
                    },
                    ChoiceInput {
                        slot: "extra".into(),
                        values: vec![ChoiceValue::Option { id: "0".into() }],
                    },
                ],
            },
            // Empty values.
            Selection {
                choices: vec![ChoiceInput {
                    slot: CHOOSE_OPTION.into(),
                    values: vec![],
                }],
            },
            // Duplicate / extra values in the slot.
            Selection {
                choices: vec![ChoiceInput {
                    slot: CHOOSE_OPTION.into(),
                    values: vec![
                        ChoiceValue::Option { id: "0".into() },
                        ChoiceValue::Option { id: "0".into() },
                    ],
                }],
            },
            // Non-Option value variant.
            Selection {
                choices: vec![ChoiceInput {
                    slot: CHOOSE_OPTION.into(),
                    values: vec![ChoiceValue::Number { value: 0 }],
                }],
            },
            // Out-of-range, non-canonical, and forged option IDs.
            option_reply("3"),
            option_reply("99"),
            option_reply("00"),
            option_reply("+0"),
            option_reply(" 0"),
            option_reply("bogus"),
        ];

        for reply in invalid_replies {
            let err = request
                .clone()
                .resume(&mut state, &catalog, &entry, &reply, SeatId(0))
                .unwrap_err();
            assert_eq!(err.code, ErrorCode::InvalidSelection);
            assert_eq!(state.player(SeatId(0)).unwrap().life, 40);
            assert_eq!(state.player(SeatId(1)).unwrap().life, 40);
        }
    }

    #[test]
    fn empty_branch_is_a_clean_noop_and_advances_sequence_sibling() {
        let standalone_catalog = test_catalog(vec![choose_option_op(None)], vec![]);
        let mut standalone_state = test_state(&standalone_catalog, SeatId(0));
        let entry = test_entry(SeatId(0), true, vec![]);
        let root = InstructionPath::flat(0).unwrap();

        let standalone_req = ChooseOptionRequest::prepare(
            &standalone_state,
            &standalone_catalog,
            &entry,
            root.clone(),
        )
        .unwrap()
        .unwrap();
        let standalone_progress = standalone_req
            .resume(
                &mut standalone_state,
                &standalone_catalog,
                &entry,
                &option_reply("2"),
                SeatId(0),
            )
            .unwrap();
        assert!(matches!(
            standalone_progress,
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        assert_eq!(standalone_state.player(SeatId(0)).unwrap().life, 40);

        let seq_catalog = test_catalog(
            vec![Operation::Conditional {
                condition: EffectCondition::PublicCondition(
                    PublicCondition::ControllerControlsOwnCommander,
                ),
                then_body: vec![choose_option_op(None), Operation::GainLife { amount: 5 }],
                else_body: vec![],
            }],
            vec![],
        );
        let mut seq_state = test_state(&seq_catalog, SeatId(0));
        let child_path = root.child(InstructionBranch::Then, 0).unwrap();
        let seq_req = ChooseOptionRequest::prepare(&seq_state, &seq_catalog, &entry, child_path)
            .unwrap()
            .unwrap();
        let seq_progress = seq_req
            .resume(
                &mut seq_state,
                &seq_catalog,
                &entry,
                &option_reply("2"),
                SeatId(0),
            )
            .unwrap();
        assert!(matches!(
            seq_progress,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(seq_state.player(SeatId(0)).unwrap().life, 45);
    }

    #[test]
    fn prepare_skips_gone_target_and_rejects_unchecked_or_wrong_anchor() {
        let catalog = test_catalog(vec![choose_option_op(Some(0))], vec![TargetRequirement::Player]);
        let state = test_state(&catalog, SeatId(0));
        let path = InstructionPath::flat(0).unwrap();

        // Preflight must have completed.
        let unchecked = test_entry(SeatId(0), false, vec![Target::Player { seat: SeatId(1) }]);
        assert!(ChooseOptionRequest::prepare(&state, &catalog, &unchecked, path.clone()).is_err());

        // Absent target cleanly skips without prompting.
        let gone_target = test_entry(SeatId(0), true, vec![Target::Player { seat: SeatId(99) }]);
        assert!(
            ChooseOptionRequest::prepare(&state, &catalog, &gone_target, path.clone())
                .unwrap()
                .is_none()
        );

        // Live target prepares and validates; changing the stack ID invalidates.
        let live_entry = test_entry(SeatId(0), true, vec![Target::Player { seat: SeatId(1) }]);
        let request = ChooseOptionRequest::prepare(&state, &catalog, &live_entry, path)
            .unwrap()
            .unwrap();
        request.validate(&state, &catalog, &live_entry).unwrap();

        let mut wrong_stack = live_entry;
        wrong_stack.id = StackId(999);
        assert!(request.validate(&state, &catalog, &wrong_stack).is_err());
    }

    #[test]
    fn request_round_trips_through_json() {
        let request = ChooseOptionRequest {
            stack: StackId(7),
            path: InstructionPath::flat(0)
                .unwrap()
                .child(InstructionBranch::Sequence, 1)
                .unwrap(),
            actor: SeatId(2),
        };
        let encoded = serde_json::to_value(&request).unwrap();
        let decoded: ChooseOptionRequest = serde_json::from_value(encoded).unwrap();
        assert_eq!(decoded, request);
    }
}
