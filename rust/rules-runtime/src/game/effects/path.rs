//! Traverse the compiled child path without interpreting an effect body twice.

use super::invalid_state;
use crate::game::artifacts::instruction_path::{
    EffectCondition, InstructionBranch, InstructionPath, MAX_CHILD_DEPTH,
};
use crate::game::artifacts::{Catalog, Operation};
use crate::game::scheduler::StackEntry;
use crate::game::state::State;
use crate::game::wire::Error;

fn children(operation: &Operation, branch: InstructionBranch) -> Result<&[Operation], Error> {
    branch
        .body(operation)
        .ok_or_else(|| invalid_state("child path does not match the actual authored branch"))
}

pub(crate) fn operation_at<'a>(
    catalog: &'a Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
) -> Result<&'a Operation, Error> {
    let current = super::current_instruction(catalog, entry)?
        .ok_or_else(|| invalid_state("instruction path has no active root"))?;
    if path.root() != current.path.root() || path.children().len() > MAX_CHILD_DEPTH {
        return Err(invalid_state(
            "instruction path is outside the active stack cursor",
        ));
    }
    let mut operation = current.operation;
    for child in path.children() {
        if let Operation::Conditional {
            condition: EffectCondition::PaidKicker,
            ..
        } = operation
            && paid_kicker_branch(catalog, entry)? != child.branch
        {
            return Err(invalid_state(
                "restored branch contradicts its paid declaration",
            ));
        }
        operation = children(operation, child.branch)?
            .get(usize::from(child.slot))
            .ok_or_else(|| invalid_state("instruction path names an absent authored child"))?;
    }
    Ok(operation)
}

/// Condition selection runs only when the parent is first evaluated.
/// Pending child requests retain the selected path, never the predicate.
pub(super) fn select_branch(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    operation: &Operation,
    path: &InstructionPath,
) -> Result<Option<InstructionPath>, Error> {
    let branch = match operation {
        Operation::Sequence { .. } => InstructionBranch::Sequence,
        Operation::Conditional { condition, .. } => {
            conditional_branch(state, catalog, entry, condition)?
        }
        _ => {
            return Err(invalid_state(
                "instruction does not select a mandatory child branch",
            ));
        }
    };
    enter_branch(operation, path, branch)
}

fn conditional_branch(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    condition: &EffectCondition,
) -> Result<InstructionBranch, Error> {
    let matches = match condition {
        EffectCondition::PaidKicker => return paid_kicker_branch(catalog, entry),
        EffectCondition::PriorZoneCardType {
            slot,
            origin,
            card_type,
        } => super::zone_results::prior_zone_has_card_type(
            state,
            catalog,
            entry,
            usize::from(*slot),
            *origin,
            *card_type,
        )?,
        EffectCondition::PriorZonePermanentCard { slot, origin } => {
            super::zone_results::prior_zone_is_permanent_card(
                state,
                catalog,
                entry,
                usize::from(*slot),
                *origin,
            )?
        }
        EffectCondition::PublicCondition(cond) => crate::game::layers::public_condition_holds(
            state,
            catalog,
            cond,
            crate::game::layers::MatchContext {
                controller: entry.object.controller,
                source: entry.object.source,
            },
            None,
        )?,
    };
    Ok(if matches {
        InstructionBranch::Then
    } else {
        InstructionBranch::Else
    })
}

pub(super) fn validate_held_conditions(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    active: &InstructionPath,
) -> Result<(), Error> {
    let mut parent = InstructionPath::flat(active.root())
        .ok_or_else(|| invalid_state("invalid held instruction root"))?;
    for step in active.children() {
        if let Operation::Conditional { condition, .. } = operation_at(catalog, entry, &parent)?
            && !matches!(condition, EffectCondition::PublicCondition(_))
            && conditional_branch(state, catalog, entry, condition)? != step.branch
        {
            return Err(invalid_state(
                "held branch contradicts its authenticated condition",
            ));
        }
        parent = parent
            .child(step.branch, usize::from(step.slot))
            .ok_or_else(|| invalid_state("invalid held child"))?;
    }
    let _ = operation_at(catalog, entry, active)?;
    Ok(())
}

fn paid_kicker_branch(catalog: &Catalog, entry: &StackEntry) -> Result<InstructionBranch, Error> {
    let (costs, declaration) = super::bindings::paid_spell_declaration(catalog, entry)?;
    if costs.kicker.is_none() {
        return Err(invalid_state(
            "conditional instruction lacks its authored kicker cost",
        ));
    }
    Ok(if declaration.kicker_paid {
        InstructionBranch::Then
    } else {
        InstructionBranch::Else
    })
}

/// Optional callers use this only after scheduler validates and consumes
/// the authorized Apply response. It cannot switch a running branch.
pub(super) fn enter_branch(
    operation: &Operation,
    path: &InstructionPath,
    branch: InstructionBranch,
) -> Result<Option<InstructionPath>, Error> {
    if children(operation, branch)?.is_empty() {
        return Ok(None);
    }
    path.child(branch, 0)
        .map(Some)
        .ok_or_else(|| invalid_state("authored child exceeds the admitted continuation depth"))
}

/// Enter the `Then` or `Else` branch of `Operation::OfferOptionalManaPayment`
/// only after the player's payment decision has been validated and consumed.
#[allow(dead_code)]
pub(super) fn enter_optional_mana_branch(
    operation: &Operation,
    path: &InstructionPath,
    paid: bool,
) -> Result<Option<InstructionPath>, Error> {
    if !matches!(operation, Operation::OfferOptionalManaPayment { .. }) {
        return Err(invalid_state(
            "optional mana branch requires OfferOptionalManaPayment",
        ));
    }
    let branch = if paid {
        InstructionBranch::Then
    } else {
        InstructionBranch::Else
    };
    enter_branch(operation, path, branch)
}

/// Advance only after the ordinary executor reports Applied or Skipped.
/// None means the whole root completed and scheduler may advance it once.
/// Sibling lookup stays in the chosen branch, including Then/Else.
pub(super) fn after_child_commit(
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
) -> Result<Option<InstructionPath>, Error> {
    operation_at(catalog, entry, path)?;
    let mut current = path.clone();
    while let Some(child) = current.children().last().copied() {
        let parent = current
            .parent()
            .ok_or_else(|| invalid_state("child path lost its parent"))?;
        let parent_operation = operation_at(catalog, entry, &parent)?;
        let next = usize::from(child.slot) + 1;
        if next < children(parent_operation, child.branch)?.len() {
            return parent
                .child(child.branch, next)
                .map(Some)
                .ok_or_else(|| invalid_state("next sibling exceeds the admitted path"));
        }
        current = parent;
    }
    Ok(None)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::quantity::PublicCondition;
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, CardDefinition, CardProvenance, CardType, CounterKind,
        ManaColor, ManaCost, TriggerEvent, fixture_catalog_v6,
    };
    use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
    use crate::game::state::{
        Fixture, FixtureCard, FixturePlayer, GameConfig, ObjectRef, SeatId, StackId, Zone,
    };

    const SOURCE_ID: &str = "50000000-0000-0000-0000-000000000001";

    fn conditional_op() -> Operation {
        Operation::Conditional {
            condition: EffectCondition::PublicCondition(PublicCondition::SourceCounterAtLeast {
                counter: CounterKind::PlusOnePlusOne,
                minimum: 1,
            }),
            then_body: vec![Operation::GainLife { amount: 2 }],
            else_body: vec![Operation::GainLife { amount: 1 }],
        }
    }

    fn test_catalog() -> Catalog {
        let pin = "1".repeat(64);
        fixture_catalog_v6(vec![CardDefinition {
            snow: false,
            world: false,
            id: SOURCE_ID.into(),
            name: "Counter Probe".into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: Some(1),
            toughness: Some(1),
            keywords: vec![],
            colors: vec![ManaColor::Green],
            color_identity: vec![ManaColor::Green],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 0, 0, 0, 1, 0],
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
                    target_groups: vec![],
                },
                AbilityDefinition {
                    id: format!("{SOURCE_ID}:trigger"),
                    kind: AbilityKind::Triggered {
                        event: TriggerEvent::SelfEnteredBattlefield,
                    },
                    targets: vec![],
                    instructions: vec![conditional_op()],
                    costs: None,
                    modes: vec![],
                    mode_count: None,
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

    fn test_state(catalog: &Catalog, owner: SeatId) -> (State, ObjectRef) {
        let state = State::from_fixture(
            catalog,
            Fixture {
                game_id: "path-public-condition-test".into(),
                seed: 7,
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
        .unwrap();
        let source_id = state.objects_in(owner, Zone::Battlefield)[0];
        let source = state.card(source_id).unwrap().reference();
        (state, source)
    }

    fn test_entry(controller: SeatId, source: Option<ObjectRef>) -> StackEntry {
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
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                controller,
                kind: StackKind::TriggeredAbility,
                source,
                program: ProgramRef {
                    card: SOURCE_ID.into(),
                    ability: Some(format!("{SOURCE_ID}:trigger")),
                },
                targets: vec![],
            },
            instruction: 0,
            targets_checked: true,
        }
    }

    #[test]
    fn public_condition_selects_then_or_else_from_live_state() {
        let catalog = test_catalog();
        let owner = SeatId(0);
        let (mut state, source) = test_state(&catalog, owner);
        let entry = test_entry(owner, Some(source));
        let root = InstructionPath::flat(0).unwrap();
        let op = conditional_op();

        assert_eq!(
            select_branch(&state, &catalog, &entry, &op, &root).unwrap(),
            root.child(InstructionBranch::Else, 0)
        );

        state.add_counters(source, "+1/+1", 1).unwrap();
        assert_eq!(
            select_branch(&state, &catalog, &entry, &op, &root).unwrap(),
            root.child(InstructionBranch::Then, 0)
        );
    }

    #[test]
    fn validate_held_conditions_skips_public_condition_after_board_mutation() {
        let catalog = test_catalog();
        let owner = SeatId(0);
        let (mut state, source) = test_state(&catalog, owner);
        let entry = test_entry(owner, Some(source));
        let root = InstructionPath::flat(0).unwrap();
        let held_then = root.child(InstructionBranch::Then, 0).unwrap();
        let held_else = root.child(InstructionBranch::Else, 0).unwrap();

        // Live counter is absent, yet a held `Then` path must remain valid on resume.
        validate_held_conditions(&state, &catalog, &entry, &held_then).unwrap();

        // Live counter is present, yet a held `Else` path must remain valid on resume.
        state.add_counters(source, "+1/+1", 1).unwrap();
        validate_held_conditions(&state, &catalog, &entry, &held_else).unwrap();
    }
}
