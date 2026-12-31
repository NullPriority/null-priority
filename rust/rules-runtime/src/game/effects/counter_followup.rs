//! Execute `Operation::CounterStackFollowup { target, body }` with pre-counter
//! LKI snapshots, CR 701.5a uncounterable handling, and optional destination
//! replacements that always route physical cards to their owner's zone.

use super::{EffectProgress, InstructionOutcome, bindings, completed, invalid_state};
use crate::game::actions;
use crate::game::artifacts::instruction_path::InstructionPath;
use crate::game::artifacts::{Catalog, Operation};
use crate::game::events::{
    self, EventKind, LibraryPlacement, ZoneArrival, ZoneOptions, ZoneProgress, ZoneProposal,
};
use crate::game::layers;
use crate::game::scheduler::types::CounterTargetSnapshot;
use crate::game::scheduler::{
    self, SchedulerEvent, StackConclusion, StackEntry, StackKind, stack,
};
use crate::game::state::{LibraryPosition, SeatId, StackId, State, Zone};
use crate::game::wire::{Error, ErrorCode, Target};

/// Replacement destination for a countered physical spell card (CR 701.5a).
#[allow(dead_code)]
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub(super) enum CounterDestination {
    /// Standard CR 701.5a destination: owner's graveyard.
    #[default]
    Graveyard,
    /// Exile instead of graveyard (e.g. Dissipate / Void Shatter).
    Exile,
    /// Return to owner's hand instead of graveyard (e.g. Remand).
    OwnerHand,
    /// Put on top of owner's library (e.g. Hinder top).
    OwnerLibraryTop,
    /// Put on bottom of owner's library (e.g. Hinder bottom).
    OwnerLibraryBottom,
}

impl CounterDestination {
    fn zone(self) -> Zone {
        match self {
            Self::Graveyard => Zone::Graveyard,
            Self::Exile => Zone::Exile,
            Self::OwnerHand => Zone::Hand,
            Self::OwnerLibraryTop | Self::OwnerLibraryBottom => Zone::Library,
        }
    }

    fn library_position(self) -> Option<LibraryPosition> {
        match self {
            Self::OwnerLibraryTop => Some(LibraryPosition::Top),
            Self::OwnerLibraryBottom => Some(LibraryPosition::Bottom),
            Self::Graveyard | Self::Exile | Self::OwnerHand => None,
        }
    }
}

/// Controls whether follow-up instructions run when the target cannot be countered.
#[allow(dead_code)]
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub(super) enum CounterFollowupPolicy {
    /// Run follow-ups only when the target was actually countered
    /// ("if it is countered this way" / replacement-only clauses).
    #[default]
    OnlyIfCountered,
    /// Run follow-ups whenever the target was legally present on the stack,
    /// even if a counter prohibition prevented countering (CR 608.2h; e.g.
    /// An Offer You Can't Refuse, Ionize, Dream Fracture, Mana Drain).
    AlwaysIfTargeted,
}

/// Structured outcome of attempting to counter a bound stack object.
#[allow(dead_code)]
#[derive(Clone, Debug, Eq, PartialEq)]
pub(super) enum CounterOutcome {
    /// The target was no longer on the stack (fizzle — no counter, no follow-up).
    Missing,
    /// The target was present on the stack, but a sealed counter prohibition
    /// prevented it from being countered (CR 701.5a). It remains on the stack.
    Uncounterable { snapshot: CounterTargetSnapshot },
    /// The target was actually countered and removed from the stack.
    Countered {
        snapshot: CounterTargetSnapshot,
        destination: CounterDestination,
        owner: Option<SeatId>,
        arrival: Option<ZoneArrival>,
    },
}

/// Shared authorization guard for explicit announced stack-target counters.
/// Reused by `scheduler::counter_stack` so both entry points enforce the exact
/// same top-of-stack, checked-target, and announced-binding invariants.
pub(crate) fn authorize_stack_counter_target(
    state: &State,
    resolving: &StackEntry,
    target: StackId,
) -> Result<(), Error> {
    if !resolving.targets_checked || stack(state).last() != Some(resolving) {
        return Err(invalid_state(
            "Counter followup instruction is outside its resolving stack item",
        ));
    }
    if target == resolving.id
        || !resolving
            .object
            .targets
            .contains(&Target::Stack { stack: target })
    {
        return Err(Error::new(
            ErrorCode::IllegalAction,
            "Counter target is outside the announced binding",
        ));
    }
    Ok(())
}

/// Validate the resolving stack context and capture the target's controller and
/// mana value *before* it is removed from the stack.
pub(super) fn snapshot_stack_target(
    state: &State,
    catalog: &Catalog,
    resolving: &StackEntry,
    target: StackId,
) -> Result<Option<CounterTargetSnapshot>, Error> {
    authorize_stack_counter_target(state, resolving, target)?;
    snapshot_authorized_stack_target(state, catalog, target)
}

/// Validate a non-targeted `CounterContextStack` resolution against the
/// resolving entry's authenticated trigger provenance.
fn authorize_context_stack_counter_target(
    state: &State,
    resolving: &StackEntry,
    target: StackId,
) -> Result<(), Error> {
    if !resolving.targets_checked || stack(state).last() != Some(resolving) {
        return Err(invalid_state(
            "Counter context instruction is outside its resolving stack item",
        ));
    }
    if target == resolving.id {
        return Err(Error::new(
            ErrorCode::IllegalAction,
            "Counter context target cannot be the resolving stack item",
        ));
    }
    match resolving.trigger_context {
        crate::game::events::TriggerContext::Cast { spell, .. } => {
            if let Some(item) = stack(state).iter().find(|item| item.id == target) {
                if item.object.kind != StackKind::Spell || item.object.source != Some(spell) {
                    return Err(Error::new(
                        ErrorCode::IllegalAction,
                        "Counter context target does not match its Cast provenance",
                    ));
                }
            }
            Ok(())
        }
        _ => Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "counter_context_stack requires TriggerContext::Cast or BecameTarget provenance",
        )),
    }
}

fn snapshot_authorized_stack_target(
    state: &State,
    catalog: &Catalog,
    target: StackId,
) -> Result<Option<CounterTargetSnapshot>, Error> {
    let Some(target_entry) = stack(state).iter().find(|item| item.id == target) else {
        return Ok(None);
    };
    let (mana_value, types, subtypes, legendary, paid_mana) =
        match (target_entry.object.kind, target_entry.object.source) {
            (StackKind::Spell, Some(source)) => {
                let (mv, types, subtypes, legendary) =
                    match layers::current_characteristics(state, catalog, source)? {
                        Some(facts) => (
                            facts.mana_value.unwrap_or(0),
                            facts.types,
                            facts.subtypes,
                            facts.legendary,
                        ),
                        None => (0, Vec::new(), Vec::new(), false),
                    };
                let paid = target_entry
                    .paid_cost
                    .as_ref()
                    .map(|c| {
                        c.mana_spent
                            .iter()
                            .copied()
                            .try_fold(0u32, u32::checked_add)
                            .ok_or_else(|| {
                                invalid_state("counter target paid mana exceeds u32 range")
                            })
                    })
                    .transpose()?;
                (mv, types, subtypes, legendary, paid)
            }
            _ => (0, Vec::new(), Vec::new(), false, None),
        };
    Ok(Some(CounterTargetSnapshot {
        stack: target,
        controller: target_entry.object.controller,
        mana_value,
        countered: false,
        types,
        subtypes,
        legendary,
        paid_mana,
    }))
}

/// Persist `snapshot` on the live resolving `StackEntry` so follow-up
/// operations using `RecipientRef::TargetController` resolve cleanly.
pub(super) fn record_snapshot(
    state: &mut State,
    resolving_id: StackId,
    snapshot: CounterTargetSnapshot,
) -> Result<(), Error> {
    let entry = state
        .scheduler
        .stack
        .iter_mut()
        .find(|item| item.id == resolving_id)
        .ok_or_else(|| invalid_state("resolving stack item disappeared before snapshot write"))?;
    entry.counter_target_snapshot = Some(snapshot);
    Ok(())
}

/// Attempt to counter `target` using `destination` for physical spell cards.
///
/// Always routes moved physical spell cards to their **owner's** zone
/// (`controller: None` on `ZoneProposal`), matching CR 701.5a and replacement
/// effects such as Dissipate, Remand, and Hinder.
pub(super) fn counter_target_with_destination(
    catalog: &Catalog,
    state: &mut State,
    resolving: &StackEntry,
    target: StackId,
    destination: CounterDestination,
) -> Result<CounterOutcome, Error> {
    let Some(snapshot) = snapshot_stack_target(state, catalog, resolving, target)? else {
        return Ok(CounterOutcome::Missing);
    };
    counter_authorized_target_with_destination(
        catalog,
        state,
        resolving,
        target,
        destination,
        snapshot,
    )
}

/// Attempt to counter a non-targeted context-bound stack item (used by
/// `Operation::CounterContextStack`) after validating provenance.
#[allow(dead_code)]
pub(super) fn counter_context_target_with_destination(
    catalog: &Catalog,
    state: &mut State,
    resolving: &StackEntry,
    target: StackId,
    destination: CounterDestination,
) -> Result<CounterOutcome, Error> {
    authorize_context_stack_counter_target(state, resolving, target)?;
    let Some(snapshot) = snapshot_authorized_stack_target(state, catalog, target)? else {
        return Ok(CounterOutcome::Missing);
    };
    counter_authorized_target_with_destination(
        catalog,
        state,
        resolving,
        target,
        destination,
        snapshot,
    )
}

fn counter_authorized_target_with_destination(
    catalog: &Catalog,
    state: &mut State,
    resolving: &StackEntry,
    target: StackId,
    destination: CounterDestination,
    mut snapshot: CounterTargetSnapshot,
) -> Result<CounterOutcome, Error> {
    let Some((index, target_entry)) = stack(state)
        .iter()
        .enumerate()
        .find(|(_, item)| item.id == target)
        .map(|(index, item)| (index, item.clone()))
    else {
        return Ok(CounterOutcome::Missing);
    };

    if (target_entry.object.kind == StackKind::Spell
        && actions::sealed_counter_prohibition(&target_entry))
        || static_uncounterable(state, catalog, &target_entry)?
    {
        return Ok(CounterOutcome::Uncounterable { snapshot });
    }

    let owner = match target_entry.object.source {
        Some(source) if target_entry.object.kind == StackKind::Spell => {
            Some(state.object(source).map_err(invalid_state)?.owner)
        }
        _ => None,
    };

    // Reuse `scheduler::counter_stack` verbatim for standard graveyard counters.
    if destination == CounterDestination::Graveyard {
        let countered = scheduler::counter_stack(catalog, state, resolving, target)?;
        if !countered {
            return Ok(CounterOutcome::Uncounterable { snapshot });
        }
        snapshot.countered = true;
        return Ok(CounterOutcome::Countered {
            snapshot,
            destination,
            owner,
            arrival: None,
        });
    }

    // Replacement destination (Exile / OwnerHand / OwnerLibraryTop / OwnerLibraryBottom).
    let arrival = match target_entry.object.kind {
        StackKind::Spell => {
            let source = target_entry
                .object
                .source
                .ok_or_else(|| invalid_state("Spell has no source card"))?;
            let proposal = ZoneProposal::for_object(state, source, destination.zone(), None)?;
            if proposal.origin != Zone::Stack {
                return Err(invalid_state("Spell source is no longer on the stack"));
            }
            let library_positions = match destination.library_position() {
                Some(position) => vec![LibraryPlacement {
                    object: source,
                    position,
                }],
                None => Vec::new(),
            };
            let cause = if catalog.schema_version() >= 5 {
                target_entry.action_announcement
            } else {
                None
            };
            let ZoneProgress::Complete(draft) = events::prepare_zone_with_options(
                state,
                catalog,
                vec![proposal],
                ZoneOptions {
                    cause,
                    library_positions,
                    ..ZoneOptions::default()
                },
            )?
            else {
                return Err(Error::unsupported(
                    "resolution.counter_followup.zone_choice",
                    "counter_followup",
                    "counter replacement destination still requires a zone choice",
                ));
            };
            let arrival = events::commit_stack_spell_zone(state, catalog, &target_entry, draft)?
                .pop()
                .ok_or_else(|| invalid_state("counter replacement move produced no arrival"))?;
            Some(arrival)
        }
        StackKind::ActivatedAbility | StackKind::TriggeredAbility => None,
    };

    state.scheduler.stack.remove(index);
    let terminal = events::emit(
        state,
        EventKind::Scheduler(SchedulerEvent::StackCountered {
            stack: target,
            by: resolving.id,
        }),
    )?;
    if catalog.schema_version() >= 5 {
        let conclusion = StackConclusion {
            stack: target_entry.id,
            controller: target_entry.object.controller,
            kind: target_entry.object.kind,
            announcement: target_entry.public_announcement,
            source: target_entry.object.source,
            arrival: arrival.as_ref().map(|a| a.event),
            effect_cause: super::cause(&target_entry),
        };
        events::emit_caused(
            state,
            terminal,
            EventKind::Scheduler(SchedulerEvent::StackConcluded { conclusion }),
        )?;
    }

    snapshot.countered = true;
    Ok(CounterOutcome::Countered {
        snapshot,
        destination,
        owner,
        arrival,
    })
}

/// Default entry point for `Operation::CounterStackFollowup { target, body }`:
/// counters to owner's graveyard and executes `body` only when actually countered.
///
/// Use [`execute_with_options`] when a card specifies a replacement destination
/// (e.g. Exile / OwnerHand / OwnerLibraryTop / OwnerLibraryBottom) or
/// [`CounterFollowupPolicy::AlwaysIfTargeted`].
#[allow(dead_code)]
pub(super) fn execute(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    target_slot: usize,
    body: &[Operation],
    path: &InstructionPath,
) -> Result<EffectProgress, Error> {
    execute_with_options(
        state,
        catalog,
        entry,
        target_slot,
        body,
        path,
        CounterDestination::Graveyard,
        CounterFollowupPolicy::OnlyIfCountered,
    )
}

/// Execute `Operation::CounterStackFollowup` with an explicit destination
/// replacement and uncounterable follow-up policy.
#[allow(clippy::too_many_arguments)]
pub(super) fn execute_with_options(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    target_slot: usize,
    body: &[Operation],
    path: &InstructionPath,
    destination: CounterDestination,
    policy: CounterFollowupPolicy,
) -> Result<EffectProgress, Error> {
    let Some(target) = bindings::current_bound_target(state, entry, target_slot)? else {
        return Ok(completed(false));
    };
    let Target::Stack { stack: target_id } = target else {
        return Err(invalid_state(
            "counter followup operation requires a stack target",
        ));
    };

    let outcome = counter_target_with_destination(catalog, state, entry, target_id, destination)?;
    let (snapshot, run_followup) = match outcome {
        CounterOutcome::Missing => return Ok(completed(false)),
        CounterOutcome::Uncounterable { snapshot } => {
            (snapshot, policy == CounterFollowupPolicy::AlwaysIfTargeted)
        }
        CounterOutcome::Countered { snapshot, .. } => (snapshot, true),
    };

    record_snapshot(state, entry.id, snapshot)?;
    if !run_followup {
        return Ok(completed(false));
    }

    let updated_entry = state
        .scheduler
        .stack
        .iter()
        .find(|item| item.id == entry.id)
        .cloned()
        .ok_or_else(|| invalid_state("resolving stack item disappeared during followup"))?;

    let mut applied = false;
    for (slot, operation) in body.iter().enumerate() {
        let child_path = path
            .child(crate::game::artifacts::instruction_path::InstructionBranch::Then, slot)
            .ok_or_else(|| invalid_state("counter followup instruction exceeds authored depth"))?;
        match super::execute_instruction(state, catalog, &updated_entry, operation, &child_path)? {
            EffectProgress::Complete(InstructionOutcome::Applied) => {
                applied = true;
            }
            EffectProgress::Complete(
                InstructionOutcome::Skipped | InstructionOutcome::Exhausted,
            ) => {}
            EffectProgress::CompleteWithReceipt { outcome, .. } => {
                if outcome == InstructionOutcome::Applied {
                    applied = true;
                }
            }
            pending @ EffectProgress::Pending(_) => return Ok(pending),
        }
    }
    Ok(completed(applied))
}

/// Evaluate static battlefield `cast.static.rule` uncounterable grants
/// against `target_entry`. Returns immediately with zero heap allocations
/// when no phased-in battlefield permanent carries an `Uncounterable` rule.
fn static_uncounterable(
    state: &State,
    catalog: &Catalog,
    target_entry: &StackEntry,
) -> Result<bool, Error> {
    use super::cast_permissions::{
        CastRuleWorld, SpellQueryView, StackItemKind, StackItemView, StaticCastRuleKind,
        stack_uncounterable_query,
    };
    use std::collections::BTreeSet;

    let mut rules = Vec::new();
    for card in state.battlefield() {
        if card.phased_out
            || card.face_down
            || state.synthetic_token_form(card.reference()).is_some()
        {
            continue;
        }
        let Some(definition) = catalog.card(&card.definition) else {
            continue;
        };
        for spec in definition.cast_static_rules() {
            if spec.kind != StaticCastRuleKind::Uncounterable {
                continue;
            }
            rules.push(spec.bind(
                card.reference(),
                card.controller,
                card.tapped,
                String::new(),
                None,
                false,
                BTreeSet::new(),
            ));
        }
    }
    if rules.is_empty() {
        return Ok(false);
    }

    let kind = match target_entry.object.kind {
        StackKind::Spell => StackItemKind::Spell,
        StackKind::ActivatedAbility | StackKind::TriggeredAbility => StackItemKind::Ability,
    };
    let spell = match (target_entry.object.kind, target_entry.object.source) {
        (StackKind::Spell, Some(source)) => {
            let Some(facts) = layers::current_characteristics(state, catalog, source)? else {
                return Ok(false);
            };
            Some(SpellQueryView {
                printed_name: facts.name,
                types: facts.types.into_iter().collect(),
                subtypes: facts.subtypes.into_iter().collect(),
                colors: facts.colors.into_iter().collect(),
                legendary: facts.legendary,
                base_mana_value: facts.mana_value.unwrap_or(0),
                effective_power: facts.power,
                ..SpellQueryView::default()
            })
        }
        _ => None,
    };
    let active_seats = state
        .players()
        .iter()
        .filter(|player| player.in_game)
        .map(|player| player.id)
        .collect();
    let world = CastRuleWorld {
        rules,
        active_seats,
        active_player: state.scheduler.turn.active,
        step: state.scheduler.turn.step,
        ..CastRuleWorld::default()
    };
    let item = StackItemView {
        kind,
        controller: target_entry.object.controller,
        object: target_entry.object.source,
        spell,
    };
    Ok(stack_uncounterable_query(&world, &item))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::cost::{CostDeclaration, PaidCostReceipt};
    use crate::game::artifacts::quantity::AmountExpr;
    use crate::game::artifacts::recipient::{CompanionGain, LifeBatch};
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, CardDefinition, CardProvenance, CardType, ManaColor,
        ManaCost, Operation, RecipientRef, TargetRequirement, fixture_catalog_v6_with_tokens,
    };
    use crate::game::scheduler::{ProgramRef, StackObject};
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

    const CASTER: SeatId = SeatId(0);
    const OPPONENT: SeatId = SeatId(1);
    const COUNTER_CARD: &str = "20000000-0000-0000-0000-000000000001";
    const TARGET_SPELL: &str = "20000000-0000-0000-0000-000000000002";

    fn spell_def(
        id: &str,
        targets: Vec<TargetRequirement>,
        instructions: Vec<Operation>,
    ) -> CardDefinition {
        let pin = "2".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: format!("Spell {id}"),
            card_types: vec![CardType::Instant],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: None,
            toughness: None,
            keywords: vec![],
            colors: vec![ManaColor::Blue],
            color_identity: vec![ManaColor::Blue],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 1, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{id}:spell"),
                kind: AbilityKind::Spell,
                targets,
                instructions,
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
                saga_final_chapter: None,
        }
    }

    fn setup_stack(
        followup_body: Vec<Operation>,
        target_owner: SeatId,
        target_controller: SeatId,
        uncounterable: bool,
    ) -> (Catalog, State, StackEntry, StackId) {
        let counter_def = spell_def(
            COUNTER_CARD,
            vec![TargetRequirement::StackSpell {
                exclude_self: true,
                predicate: None,
            }],
            vec![Operation::CounterStackFollowup {
                target: 0,
                body: followup_body,
                destination:
                    crate::game::artifacts::instruction::CounterTargetDestination::Graveyard,
            }],
        );
        let target_def = spell_def(TARGET_SPELL, vec![], vec![Operation::Draw { amount: 1 }]);
        let catalog =
            fixture_catalog_v6_with_tokens(vec![counter_def, target_def], vec![]).unwrap();
        let fixture = Fixture {
            game_id: "counter-followup-test".into(),
            seed: 11,
            first_player: CASTER,
            config: GameConfig::default(),
            players: vec![
                FixturePlayer {
                    label: "Caster".into(),
                    life: 40,
                },
                FixturePlayer {
                    label: "Opponent".into(),
                    life: 40,
                },
            ],
            cards: vec![
                FixtureCard {
                    definition: TARGET_SPELL.into(),
                    owner: target_owner,
                    controller: target_owner,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                FixtureCard {
                    definition: COUNTER_CARD.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
            ],
        };
        let mut state = State::from_fixture(&catalog, fixture).unwrap();
        let target_hand_id = state.objects_in(target_owner, Zone::Hand)[0];
        let target_hand_ref = state.card(target_hand_id).unwrap().reference();
        let target_source = state
            .move_object(target_hand_ref, Zone::Stack, Some(target_owner))
            .unwrap();
        let counter_hand_id = state
            .objects_in(CASTER, Zone::Hand)
            .iter()
            .copied()
            .find(|&id| id != target_hand_id)
            .unwrap();
        let counter_hand_ref = state.card(counter_hand_id).unwrap().reference();
        let counter_source = state
            .move_object(counter_hand_ref, Zone::Stack, Some(CASTER))
            .unwrap();

        let target_id = StackId(1);
        let paid_cost = uncounterable.then(|| PaidCostReceipt {
            payer: target_controller,
            announced_source: target_source,
            ability: format!("{TARGET_SPELL}:spell"),
            declaration: CostDeclaration::default(),
            mana_spent: [0; 6],
            spent_sources: Vec::new(),
            default_destination: None,
            intrinsic_counter_prohibition: true,
            objects: Vec::new(),
            source_damage: None,
            source_payment: None,
            counter: None,
            activation_price: None,
            granted_play: None,
        });
        let target_entry = StackEntry {
            id: target_id,
            note: None,
            public_announcement: None,
            paid_cost,
            previous_effect_result: None,
            action_announcement: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                controller: target_controller,
                kind: StackKind::Spell,
                source: Some(target_source),
                program: ProgramRef {
                    card: TARGET_SPELL.into(),
                    ability: Some(format!("{TARGET_SPELL}:spell")),
                },
                targets: Vec::new(),
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        };
        let counter_entry = StackEntry {
            id: StackId(2),
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                controller: CASTER,
                kind: StackKind::Spell,
                source: Some(counter_source),
                program: ProgramRef {
                    card: COUNTER_CARD.into(),
                    ability: Some(format!("{COUNTER_CARD}:spell")),
                },
                targets: vec![Target::Stack { stack: target_id }],
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        };
        state.scheduler.stack.push(target_entry);
        state.scheduler.stack.push(counter_entry.clone());
        (catalog, state, counter_entry, target_id)
    }

    fn lose_life_followup(amount: i32) -> Vec<Operation> {
        vec![Operation::LifeBatch {
            batch: LifeBatch {
                amount: AmountExpr::Fixed(amount),
                losers: RecipientRef::TargetController { slot: 0 },
                gain: CompanionGain::None,
            },
        }]
    }

    #[test]
    fn countered_spell_triggers_followup() {
        let body = lose_life_followup(3);
        let (catalog, mut state, entry, target_id) =
            setup_stack(body.clone(), OPPONENT, OPPONENT, false);
        let path = InstructionPath::flat(0).unwrap();

        let progress = execute(&mut state, &catalog, &entry, 0, &body, &path).unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert!(!state.scheduler.stack.iter().any(|item| item.id == target_id));
        assert_eq!(state.objects_in(OPPONENT, Zone::Graveyard).len(), 1);
        assert_eq!(state.player(OPPONENT).unwrap().life, 37);
        assert_eq!(
            state.scheduler.stack.last().unwrap().counter_target_snapshot,
            Some(CounterTargetSnapshot {
                stack: target_id,
                controller: OPPONENT,
                mana_value: 2,
                countered: true,
                types: vec![CardType::Instant],
                subtypes: Vec::new(),
                legendary: false,
                paid_mana: None,
            })
        );
    }

    #[test]
    fn uncounterable_spell_skips_followup() {
        let body = lose_life_followup(3);
        let (catalog, mut state, entry, target_id) =
            setup_stack(body.clone(), OPPONENT, OPPONENT, true);
        let path = InstructionPath::flat(0).unwrap();

        let progress = execute(&mut state, &catalog, &entry, 0, &body, &path).unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        assert!(state.scheduler.stack.iter().any(|item| item.id == target_id));
        assert!(state.objects_in(OPPONENT, Zone::Graveyard).is_empty());
        assert_eq!(state.player(OPPONENT).unwrap().life, 40);
        assert_eq!(
            state.scheduler.stack.last().unwrap().counter_target_snapshot,
            Some(CounterTargetSnapshot {
                stack: target_id,
                controller: OPPONENT,
                mana_value: 2,
                countered: false,
                types: vec![CardType::Instant],
                subtypes: Vec::new(),
                legendary: false,
                paid_mana: Some(0),
            })
        );
    }

    #[test]
    fn uncounterable_spell_runs_followup_under_always_policy() {
        let body = lose_life_followup(2);
        let (catalog, mut state, entry, target_id) =
            setup_stack(body.clone(), OPPONENT, OPPONENT, true);
        let path = InstructionPath::flat(0).unwrap();

        let progress = execute_with_options(
            &mut state,
            &catalog,
            &entry,
            0,
            &body,
            &path,
            CounterDestination::Graveyard,
            CounterFollowupPolicy::AlwaysIfTargeted,
        )
        .unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert!(state.scheduler.stack.iter().any(|item| item.id == target_id));
        assert!(state.objects_in(OPPONENT, Zone::Graveyard).is_empty());
        assert_eq!(state.player(OPPONENT).unwrap().life, 38);
    }

    #[test]
    fn exiled_replacement_moves_spell_to_exile_instead_of_graveyard() {
        let (catalog, mut state, entry, target_id) =
            setup_stack(vec![Operation::Draw { amount: 1 }], OPPONENT, OPPONENT, false);

        let outcome = counter_target_with_destination(
            &catalog,
            &mut state,
            &entry,
            target_id,
            CounterDestination::Exile,
        )
        .unwrap();
        assert!(matches!(
            outcome,
            CounterOutcome::Countered {
                destination: CounterDestination::Exile,
                owner: Some(OPPONENT),
                snapshot: CounterTargetSnapshot {
                    countered: true,
                    ..
                },
                ..
            }
        ));
        assert!(!state.scheduler.stack.iter().any(|item| item.id == target_id));
        assert!(state.objects_in(OPPONENT, Zone::Graveyard).is_empty());
        assert_eq!(state.objects_in(OPPONENT, Zone::Exile).len(), 1);
    }

    #[test]
    fn owner_not_equal_controller_routes_to_owners_zone() {
        for (destination, expected_zone) in [
            (CounterDestination::Graveyard, Zone::Graveyard),
            (CounterDestination::Exile, Zone::Exile),
            (CounterDestination::OwnerHand, Zone::Hand),
            (CounterDestination::OwnerLibraryTop, Zone::Library),
            (CounterDestination::OwnerLibraryBottom, Zone::Library),
        ] {
            // Opponent owns the spell, but CASTER controls it.
            let (catalog, mut state, entry, target_id) =
                setup_stack(vec![Operation::Draw { amount: 1 }], OPPONENT, CASTER, false);
            let outcome = counter_target_with_destination(
                &catalog,
                &mut state,
                &entry,
                target_id,
                destination,
            )
            .unwrap();
            assert!(matches!(
                outcome,
                CounterOutcome::Countered {
                    owner: Some(OPPONENT),
                    ..
                }
            ));
            assert_eq!(
                state.objects_in(OPPONENT, expected_zone).len(),
                1,
                "expected {destination:?} to route spell to owner's {expected_zone:?}"
            );
            assert!(
                state.objects_in(CASTER, expected_zone).is_empty(),
                "expected {destination:?} NOT to route spell to controller's {expected_zone:?}"
            );
        }
    }

    #[test]
    fn missing_target_fizzles_without_followup() {
        let body = lose_life_followup(3);
        let (catalog, mut state, entry, target_id) =
            setup_stack(body.clone(), OPPONENT, OPPONENT, false);
        state.scheduler.stack.retain(|item| item.id != target_id);
        let path = InstructionPath::flat(0).unwrap();

        let progress = execute(&mut state, &catalog, &entry, 0, &body, &path).unwrap();
        assert!(matches!(
            progress,
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        assert_eq!(state.player(OPPONENT).unwrap().life, 40);
    }

    #[test]
    fn authorize_stack_counter_target_rejects_self_and_unannounced_targets() {
        let (_catalog, mut state, entry, _target_id) =
            setup_stack(vec![Operation::Draw { amount: 1 }], OPPONENT, OPPONENT, false);

        let self_err = authorize_stack_counter_target(&state, &entry, entry.id).unwrap_err();
        assert_eq!(self_err.code, ErrorCode::IllegalAction);

        let wrong_err = authorize_stack_counter_target(&state, &entry, StackId(99)).unwrap_err();
        assert_eq!(wrong_err.code, ErrorCode::IllegalAction);

        let mut unchecked = entry.clone();
        unchecked.targets_checked = false;
        assert!(authorize_stack_counter_target(&state, &unchecked, StackId(1)).is_err());

        state.scheduler.stack.pop();
        assert!(authorize_stack_counter_target(&state, &entry, StackId(1)).is_err());
    }

    #[test]
    fn context_counter_requires_matching_provenance_and_handles_missing_item() {
        let (catalog, mut state, mut entry, target_id) =
            setup_stack(vec![Operation::Draw { amount: 1 }], OPPONENT, OPPONENT, false);
        let spell = state.scheduler.stack[0].object.source.unwrap();
        let counter_source = entry.object.source.unwrap();
        entry.object.targets.clear();
        entry.trigger_context = crate::game::events::TriggerContext::Cast {
            spell: counter_source,
            caster: OPPONENT,
        };
        state.scheduler.stack[1] = entry.clone();
        let mismatch = counter_context_target_with_destination(
            &catalog,
            &mut state,
            &entry,
            target_id,
            CounterDestination::Graveyard,
        )
        .unwrap_err();
        assert_eq!(mismatch.code, ErrorCode::IllegalAction);

        entry.trigger_context = crate::game::events::TriggerContext::Cast {
            spell,
            caster: OPPONENT,
        };
        state.scheduler.stack[1] = entry.clone();
        state.scheduler.stack.retain(|item| item.id != target_id);
        let outcome = counter_context_target_with_destination(
            &catalog,
            &mut state,
            &entry,
            target_id,
            CounterDestination::Graveyard,
        )
        .unwrap();
        assert_eq!(outcome, CounterOutcome::Missing);
    }

    #[test]
    fn snapshot_captures_types_subtypes_legendary_and_paid_mana() {
        let counter_def = spell_def(
            COUNTER_CARD,
            vec![TargetRequirement::StackSpell {
                exclude_self: true,
                predicate: None,
            }],
            vec![Operation::CounterStackFollowup {
                target: 0,
                body: lose_life_followup(1),
                destination:
                    crate::game::artifacts::instruction::CounterTargetDestination::Graveyard,
            }],
        );
        let mut target_def = spell_def(TARGET_SPELL, vec![], vec![]);
        target_def.card_types = vec![CardType::Creature];
        target_def.subtypes = vec!["Wizard".into()];
        target_def.legendary = true;
        target_def.power = Some(2);
        target_def.toughness = Some(2);
        target_def.mana_cost = Some(ManaCost {
            generic: 2,
            colored: [0, 1, 0, 0, 0, 0],
        });
        let catalog =
            fixture_catalog_v6_with_tokens(vec![counter_def, target_def], vec![]).unwrap();
        let fixture = Fixture {
            game_id: "counter-snapshot-facts-test".into(),
            seed: 12,
            first_player: CASTER,
            config: GameConfig::default(),
            players: vec![
                FixturePlayer {
                    label: "Caster".into(),
                    life: 40,
                },
                FixturePlayer {
                    label: "Opponent".into(),
                    life: 40,
                },
            ],
            cards: vec![FixtureCard {
                definition: TARGET_SPELL.into(),
                owner: OPPONENT,
                controller: OPPONENT,
                zone: Zone::Hand,
                tapped: false,
                commander: false,
            }],
        };
        let mut state = State::from_fixture(&catalog, fixture).unwrap();
        let target_hand_id = state.objects_in(OPPONENT, Zone::Hand)[0];
        let target_hand_ref = state.card(target_hand_id).unwrap().reference();
        let target_source = state
            .move_object(target_hand_ref, Zone::Stack, Some(OPPONENT))
            .unwrap();
        let target_id = StackId(1);
        state.scheduler.stack.push(StackEntry {
            id: target_id,
            note: None,
            public_announcement: None,
            paid_cost: Some(PaidCostReceipt {
                payer: OPPONENT,
                announced_source: target_source,
                ability: format!("{TARGET_SPELL}:spell"),
                declaration: CostDeclaration::default(),
                mana_spent: [1, 2, 0, 0, 0, 0],
                spent_sources: Vec::new(),
                default_destination: None,
                intrinsic_counter_prohibition: false,
                objects: Vec::new(),
                source_damage: None,
                source_payment: None,
                counter: None,
                activation_price: None,
                granted_play: None,
            }),
            previous_effect_result: None,
            action_announcement: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                controller: OPPONENT,
                kind: StackKind::Spell,
                source: Some(target_source),
                program: ProgramRef {
                    card: TARGET_SPELL.into(),
                    ability: Some(format!("{TARGET_SPELL}:spell")),
                },
                targets: Vec::new(),
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        });

        let snapshot = snapshot_authorized_stack_target(&state, &catalog, target_id)
            .unwrap()
            .expect("stack spell snapshot");
        assert_eq!(
            snapshot,
            CounterTargetSnapshot {
                stack: target_id,
                controller: OPPONENT,
                mana_value: 3,
                countered: false,
                types: vec![CardType::Creature],
                subtypes: vec!["Wizard".into()],
                legendary: true,
                paid_mana: Some(3),
            }
        );
    }
}
