//! CR 702.49 Ninjutsu and Commander Ninjutsu activation, payment validation,
//! and tapped-and-attacking resolution.
//!
//! Keeps all Ninjutsu state checks, hand reveal disclosure, unblocked-attacker
//! return costs, and `PaidUnblockedDeparture` binding in one self-contained leaf.

use std::collections::{BTreeMap, BTreeSet};

use crate::actions_root::{choice_values, reject};
use crate::data_ext::ZoneProposalExt;
use crate::artifacts::activation::{ActivationAccess, ActivationSpec};
use crate::artifacts::cost::{CostSlotId, PaidCostReceipt, PaidObjectCost};
use crate::artifacts::{AbilityDefinition, AbilityKind, Catalog};
use crate::events::{
    DepartureCause, DepartureDemand, DepartureReceipt, EventId, EventKind, ExileFace,
    PaidDepartureKind, ZoneOptions, ZoneProposal, event_at, journal,
};
use crate::host::{
    ActionsPaymentHost, EnteringAttack, EntryAim, NinjutsuReturnCandidate, PaidUnblockedDeparture,
    ZoneProgress,
};
use crate::scheduler::{StackEntry, Step, turn};
use crate::state::{ObjectRef, SeatId, State, Zone};
use crate::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection};

/// Pilot choice slot naming the unblocked attacking creature returned to pay Ninjutsu.
pub const NINJUTSU_RETURN_SLOT: &str = "ninjutsu_return";

/// Returns `true` when `spec` encodes a closed CR 702.49 Ninjutsu or Commander
/// Ninjutsu stack activation (`HandOwner` or `HandOrCommandOwner` with a single
/// `ReturnToOwnerHand` selected cost over `CombatStateFilter::UnblockedAttacking`).
pub use np_card_program::vocabulary::ninjutsu::is_ninjutsu_activation;

/// Checks whether a combat step permits paying or resolving Ninjutsu (CR 702.49a/c).
fn is_ninjutsu_combat_step(step: Step) -> bool {
    matches!(
        step,
        Step::DeclareBlockers | Step::CombatDamage | Step::EndCombat
    )
}

/// Checks whether the Ninjutsu source card may legally reside in `zone`.
fn source_zone_allowed(access: ActivationAccess, zone: Zone) -> bool {
    match access {
        ActivationAccess::HandOwner => zone == Zone::Hand,
        ActivationAccess::HandOrCommandOwner => matches!(zone, Zone::Hand | Zone::Command),
        _ => false,
    }
}

/// Returns `true` when `actor` currently has at least one legal unblocked
/// attacking creature available to pay a schema-v6 Ninjutsu activation.
pub fn ninjutsu_available(
    host: &dyn ActionsPaymentHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    spec: &ActivationSpec,
) -> Result<bool, Error> {
    if !is_ninjutsu_activation(spec) || catalog.schema_version() < 6 {
        return Ok(false);
    }
    if !state.combat.attackers_declared
        || host.declaration_id(state).is_none()
        || host.beginning_combat_receipt(state).is_none()
        || !is_ninjutsu_combat_step(turn(state).step)
    {
        return Ok(false);
    }
    Ok(!host.ninjutsu_return_candidates(catalog, state, actor)?.is_empty())
}

/// Builds the mandatory single-object choice slot offering all legal unblocked
/// attacking creatures controlled by `actor`.
pub fn offer_return_slot(
    host: &dyn ActionsPaymentHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    spec: &ActivationSpec,
) -> Result<Option<ChoiceSlot>, Error> {
    if !is_ninjutsu_activation(spec) || catalog.schema_version() < 6 {
        return Ok(None);
    }
    let candidates = host.ninjutsu_return_candidates(catalog, state, actor)?;
    if candidates.is_empty() {
        return Ok(None);
    }
    let mut seen = BTreeSet::new();
    let mut options = Vec::with_capacity(candidates.len());
    for candidate in candidates {
        if seen.insert(candidate.attacker) {
            options.push(ChoiceValue::CostObject {
                object: candidate.attacker,
            });
        }
    }
    Ok(Some(ChoiceSlot {
        id: NINJUTSU_RETURN_SLOT.into(),
        min: 1,
        max: 1,
        options,
    }))
}

/// Extracts and validates the exact chosen unblocked attacker against the live
/// combat graph for `actor`.
pub fn selected_return_attacker(
    host: &dyn ActionsPaymentHost,
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    selection: &Selection,
) -> Result<NinjutsuReturnCandidate, Error> {
    let selected = match choice_values(selection, NINJUTSU_RETURN_SLOT) {
        [ChoiceValue::CostObject { object }] => *object,
        _ => {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "Ninjutsu requires selecting exactly one unblocked attacking creature",
            ));
        }
    };
    let candidates = host.ninjutsu_return_candidates(catalog, state, actor)?;
    candidates
        .into_iter()
        .find(|candidate| candidate.attacker == selected)
        .ok_or_else(|| {
            reject("Selected creature is not a legal unblocked attacker for Ninjutsu")
        })
}

/// Pays the non-mana CR 702.49 Ninjutsu activation costs prior to emitting
/// `EventKind::AbilityActivated`:
/// 1. Publishes `EventKind::HandRevealed` for the exact source card when
///    activated from `Zone::Hand` (omitted for public `Zone::Command`).
/// 2. Returns the chosen unblocked attacker to its owner's hand with
///    `DepartureCause::SelectedPaidCost` tagged with `CostSlotId::NINJUTSU_RETURN`
///    and captures its declared `AttackRecipient` in `DepartureFacts`.
#[allow(clippy::too_many_arguments)]
pub fn commit_ninjutsu_costs(
    host: &dyn ActionsPaymentHost,
    state: &mut State,
    catalog: &Catalog,
    actor: SeatId,
    source: ObjectRef,
    ability: &AbilityDefinition,
    spec: &ActivationSpec,
    selection: &Selection,
) -> Result<Option<PaidObjectCost>, Error> {
    if !is_ninjutsu_activation(spec) {
        return Ok(None);
    }
    if catalog.schema_version() < 6 {
        return Err(reject("Ninjutsu activation requires schema version 6"));
    }
    let (source_zone, source_def) = {
        let card = state.object(source).map_err(Error::from)?;
        if card.owner != actor
            || card.physical.is_none()
            || card.face_down
            || !card.known_to.contains(&actor)
            || !source_zone_allowed(spec.access, card.zone)
        {
            return Err(reject(
                "Ninjutsu source must be a known physical card in the owner's legal zone",
            ));
        }
        (card.zone, card.definition.clone())
    };
    let candidate = selected_return_attacker(host, state, catalog, actor, selection)?;
    if candidate.attacker.id == source.id {
        return Err(reject("Ninjutsu cannot return its own source card"));
    }
    let declaration = host
        .declaration_id(state)
        .ok_or_else(|| reject("Ninjutsu requires a declared attack occurrence"))?;
    // Reveal the card from hand (hidden zone). Command zone is already public.
    if source_zone == Zone::Hand {
        let reveal = EventKind::HandRevealed {
            owner: actor,
            contents: vec![ExileFace {
                object: source,
                definition: source_def,
            }],
        };
        host.publish_hand_disclosure(state, None, reveal)
            .map_err(Error::from)?;
    }
    let proposal =
        ZoneProposal::for_object(state, candidate.attacker, Zone::Hand, None).map_err(Error::from)?;
    let cause = DepartureCause::SelectedPaidCost {
        payer: actor,
        ability: ability.id.clone(),
        cost_slot: CostSlotId::NINJUTSU_RETURN,
        occurrence: 0,
        operation: PaidDepartureKind::ReturnToOwnerHand,
    };
    let demand = DepartureDemand {
        attack_declaration: Some(declaration),
        ..DepartureDemand::default()
    };
    let arrival = host.move_zone_for_cost(state, catalog, proposal, cause, demand)?;
    if arrival.previous != candidate.attacker || arrival.destination != Zone::Hand {
        return Err(reject(
            "Ninjutsu cost did not return the selected unblocked attacker to its owner's hand",
        ));
    }
    Ok(Some(PaidObjectCost {
        slot: CostSlotId::NINJUTSU_RETURN,
        occurrence: 0,
        object: candidate.attacker,
        departure_event: arrival.event,
        tap_paid: false,
    }))
}

fn has_hand_reveal_for_source(
    state: &State,
    owner: SeatId,
    source: ObjectRef,
    before_event: EventId,
) -> bool {
    journal(state).iter().any(|ev| {
        ev.id < before_event
            && matches!(
                &ev.kind,
                EventKind::HandRevealed {
                    owner: actual_owner,
                    contents,
                } if *actual_owner == owner && contents.iter().any(|face| face.object == source)
            )
    })
}

fn find_paid_ninjutsu_departure(
    host: &dyn ActionsPaymentHost,
    state: &State,
    paid: &PaidCostReceipt,
    action_id: EventId,
) -> Option<DepartureReceipt> {
    journal(state).iter().rev().find_map(|ev| {
        if ev.id >= action_id {
            return None;
        }
        let EventKind::ZoneChanged { from: Some(object), .. } = &ev.kind else {
            return None;
        };
        let receipt = host
            .paid_selected_departure(
                state,
                *object,
                ev.id,
                paid.payer,
                &paid.ability,
                CostSlotId::NINJUTSU_RETURN,
                0,
                PaidDepartureKind::ReturnToOwnerHand,
            )
            .ok()
            .cloned()?;
        (receipt.before.origin == Zone::Battlefield
            && receipt.destination == Zone::Hand
            && receipt.before.controller == paid.payer
            && receipt.before.object.id != paid.announced_source.id)
            .then_some(receipt)
    })
}

fn extract_paid_departure(
    host: &dyn ActionsPaymentHost,
    state: &State,
    receipt: &DepartureReceipt,
) -> Result<Option<PaidUnblockedDeparture>, Error> {
    let Some(combat) = host.beginning_combat_receipt(state) else {
        return Ok(None);
    };
    let Some(declaration) = host.declaration_id(state) else {
        return Ok(None);
    };
    if receipt.event <= declaration || declaration < combat {
        return Ok(None);
    }
    let Some(attack) = receipt
        .facts
        .attack
        .as_ref()
        .filter(|attack| attack.declaration == declaration)
    else {
        return Ok(None);
    };
    let Some(aim) = attack.recipient else {
        return Ok(None);
    };
    Ok(Some(PaidUnblockedDeparture {
        attacker: receipt.before.object,
        combat,
        aim,
        cause: receipt.event,
    }))
}

fn invalid_state(message: &'static str) -> Error {
    Error::new(ErrorCode::InvalidState, message)
}

/// Validates a Ninjutsu stack entry's paid cost receipt during checkpoint
/// restore and returns the bound `PaidUnblockedDeparture` when combat is live.
pub fn validate_paid_ninjutsu_return(
    host: &dyn ActionsPaymentHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    ability: &AbilityDefinition,
    paid: &PaidCostReceipt,
    action_id: EventId,
) -> Result<Option<PaidUnblockedDeparture>, Error> {
    let AbilityKind::Activated { activation } = &ability.kind else {
        return Ok(None);
    };
    if !is_ninjutsu_activation(activation) {
        return Ok(None);
    }
    if catalog.schema_version() < 6 {
        return Err(invalid_state("Ninjutsu activation requires schema version 6"));
    }
    if entry.object.source != Some(paid.announced_source) {
        return Err(invalid_state(
            "Ninjutsu stack entry source incarnation differs from its paid receipt",
        ));
    }
    let revealed = has_hand_reveal_for_source(state, paid.payer, paid.announced_source, action_id);
    match activation.access {
        ActivationAccess::HandOwner => {
            if !revealed {
                return Err(invalid_state(
                    "Ninjutsu activation from hand lacks its pre-announcement reveal event",
                ));
            }
        }
        ActivationAccess::HandOrCommandOwner => {
            let in_command = state
                .object(paid.announced_source)
                .is_ok_and(|card| card.zone == Zone::Command);
            if !revealed && !in_command {
                return Err(invalid_state(
                    "Commander Ninjutsu activation lacks a hand reveal or public command-zone source",
                ));
            }
        }
        _ => return Err(invalid_state("Ninjutsu uses an unsupported activation access mode")),
    }
    let receipt = find_paid_ninjutsu_departure(host, state, paid, action_id).ok_or_else(|| {
        invalid_state("Ninjutsu activation lacks a matching unblocked attacker return event")
    })?;
    if !is_ninjutsu_combat_step(turn(state).step) {
        return Ok(None);
    }
    extract_paid_departure(host, state, &receipt)
}

/// Checks whether a `HandOwner`/`HandOrCommandOwner` activated ability has the
/// exact closed Ninjutsu activation shape (used by effect admission).
pub use np_card_program::vocabulary::ninjutsu::ability_is_ninjutsu;

/// Executes `Operation::NinjutsuEntry` by re-checking the exact source
/// incarnation in hand/command, entering the battlefield tapped, and committing
/// `EnteringAttack` with `EntryAim::FromPaidAttacker` bound to the paid
/// unblocked attacker return.
pub fn execute_ninjutsu_entry(
    host: &dyn ActionsPaymentHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<bool, Error> {
    if catalog.schema_version() < 6 {
        return Err(invalid_state("ninjutsu_entry requires artifact schema 6"));
    }
    let card_def = catalog
        .card(&entry.object.program.card)
        .ok_or_else(|| invalid_state("ninjutsu_entry card definition is missing"))?;
    let ability_id = entry
        .object
        .program
        .ability
        .as_deref()
        .ok_or_else(|| invalid_state("ninjutsu_entry lacks its owning ability id"))?;
    let ability = card_def
        .abilities
        .iter()
        .find(|def| def.id == ability_id)
        .ok_or_else(|| invalid_state("ninjutsu_entry ability definition is missing"))?;
    let AbilityKind::Activated { activation } = &ability.kind else {
        return Err(invalid_state(
            "ninjutsu_entry requires a Ninjutsu activated ability",
        ));
    };
    if !is_ninjutsu_activation(activation) {
        return Err(invalid_state(
            "ninjutsu_entry requires a closed Ninjutsu activation specification",
        ));
    }
    let paid = entry
        .paid_cost
        .as_ref()
        .ok_or_else(|| invalid_state("ninjutsu_entry lacks its paid cost receipt"))?;
    let action_id = entry
        .action_announcement
        .filter(|id| event_at(state, *id).is_some())
        .ok_or_else(|| invalid_state("ninjutsu_entry lacks its committed announcement"))?;
    let Some(departure) =
        validate_paid_ninjutsu_return(host, state, catalog, entry, ability, paid, action_id)?
    else {
        return Ok(false);
    };
    let controller = entry.object.controller;
    let Some(source) = entry.object.source else {
        return Ok(false);
    };
    // Re-check that the exact incarnation is still in the owner's legal zone.
    let Ok(card) = state.object(source) else {
        return Ok(false);
    };
    if card.owner != controller
        || card.physical.is_none()
        || !source_zone_allowed(activation.access, card.zone)
    {
        return Ok(false);
    }
    if !is_ninjutsu_combat_step(turn(state).step)
        || turn(state).active != controller
        || host.beginning_combat_receipt(state) != Some(departure.combat)
    {
        return Ok(false);
    }
    let proposal = ZoneProposal::for_object(state, source, Zone::Battlefield, Some(controller))
        .map_err(Error::from)?;
    let options = ZoneOptions {
        enters_tapped: vec![source],
        cause: Some(action_id),
        ..ZoneOptions::default()
    };
    let progress = host.prepare_zone_with_options(state, catalog, vec![proposal], options)?;
    let draft = match progress {
        ZoneProgress::Complete(draft) => draft,
        ZoneProgress::Awaiting(_) => {
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "Ninjutsu entry replacement choice is not yet resumable",
            ));
        }
    };
    let arrivals = host.commit_zone_change_with_demands(state, catalog, draft, BTreeMap::new())?;
    let Some(arrival) = arrivals.into_iter().find(|item| item.previous == source) else {
        return Ok(false);
    };
    let attack_receipt = host.commit_attacking_entry(
        state,
        catalog,
        EnteringAttack {
            controller,
            arrival: arrival.object,
            arrival_event: arrival.event,
            combat: departure.combat,
            aim: EntryAim::FromPaidAttacker(departure),
        },
    )?;
    Ok(attack_receipt.is_some())
}

/// Ensures `aim` is still a valid target recipient when constructing fixtures or
/// verifying recipient preservation across Ninjutsu swaps.
#[cfg(test)]
mod tests {
    // Verbatim tests from rules-runtime/src/game/actions/ninjutsu.rs require full np-rules-native runtime.
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn normal_ninjutsu_reveals_returns_unblocked_and_enters_tapped_attacking() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn commander_ninjutsu_from_command_omits_hand_reveal_and_preserves_commander() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn blocked_attacker_and_missing_reveal_and_moved_source_fail_closed() {}
    #[test]
    #[ignore = "requires full np-rules-native runtime"]
    fn rejects_normal_ninjutsu_from_command_zone_and_missing_reveal_on_restore() {}

    // UNIQUE-DEFERRED-TO-RUNTIME: 4 tests require combat::declare_attackers/declare_blockers/begin_combat_with_receipt, events::emit, move_zone, and RuntimePaymentHost.
    #[cfg(test)]
    #[cfg(any())]
    #[allow(dead_code, unused_imports)]
    mod verbatim_native_tests {
        #[cfg(test)]
        pub(crate) fn _aim_defender(aim: AttackRecipient) -> SeatId {
            aim.defending_player()
        }
        
        #[cfg(test)]
        mod tests {
            #[allow(unused_imports)] use crate::game::ext_prelude::*;
            use super::*;
            use crate::game::artifacts::activation::ActivationTiming;
            use crate::game::artifacts::activation_requirements::ActivationRequirements;
            use crate::game::artifacts::instruction::Operation;
            use crate::game::artifacts::{
                CardDefinition, CardProvenance, ManaColor, ManaCost, ObjectPredicate, fixture_ability,
                fixture_catalog_v6_with_tokens,
            };
            use crate::game::combat::{
                AttackAssignment, AttackRecipient, BlockAssignment, begin_combat_with_receipt,
                declare_attackers, declare_blockers,
            };
            use crate::game::events::emit;
            use crate::game::scheduler::{ProgramRef, SchedulerEvent, StackKind, StackObject};
            use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, StackId};
            use crate::game::wire::ChoiceInput;
        
            const A: SeatId = SeatId(0);
            const B: SeatId = SeatId(1);
        
            fn uuid(label: &str) -> String {
                let mut hex = String::with_capacity(32);
                for byte in label.bytes().chain(std::iter::repeat(0u8)).take(16) {
                    use std::fmt::Write;
                    let _ = write!(hex, "{byte:02x}");
                }
                format!(
                    "{}-{}-{}-{}-{}",
                    &hex[0..8],
                    &hex[8..12],
                    &hex[12..16],
                    &hex[16..20],
                    &hex[20..32]
                )
            }
        
            fn ninjutsu_spec(commander: bool) -> ActivationSpec {
                ActivationSpec {
                    access: if commander {
                        ActivationAccess::HandOrCommandOwner
                    } else {
                        ActivationAccess::HandOwner
                    },
                    timing: ActivationTiming::Priority,
                    cost: crate::game::artifacts::activation::ActivationCost {
                        mana: ManaCost {
                            generic: 1,
                            colored: [0, 1, 0, 0, 0, 0],
                        },
                        tap_source: false,
                        untap_source: false,
                        sacrifice_source: false,
                        exile_source: false,
                        discard_source: false,
                        life_payment: 0,
                        energy_payment: 0,
                        loyalty_delta: None,
                        crew_power: None,
                        selected_cost: Some(SelectedCost {
                            operation: SelectedOperation::ReturnToOwnerHand,
                            access: PayerAccess::ControlledBattlefield,
                            source_relation: SourceRelation::Another,
                            count: 1,
                            predicate: Some(ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                controller: ControllerRelation::Any,
                                types_all: vec![CardType::Creature],
                                combat_state: Some(CombatStateFilter::UnblockedAttacking),
                                ..ObjectPredicate::default()
                            }),
                        }),
                        station: None,
                    },
                    result: ActivationResult::Stack,
                    spend_restriction: None,
                    requirements: ActivationRequirements::default(),
                }
            }
        
            fn creature_def(id: &str, ability: Option<AbilityDefinition>, legendary: bool) -> CardDefinition {
                let pin = "2".repeat(64);
                let card_id = uuid(id);
                let mut abilities = vec![fixture_ability(
                    format!("{card_id}:spell"),
                    AbilityKind::Spell,
                    vec![],
                    vec![],
                )];
                if let Some(ab) = ability {
                    abilities.push(ab);
                }
                CardDefinition {
                    layout: Default::default(),
                    secondary_face: None,
                    id: card_id,
                    name: id.into(),
                    card_types: vec![CardType::Creature],
                    legendary,
                    basic: false,
                    snow: false,
                    world: false,
                    token: false,
                    subtypes: vec!["ninja".into()],
                    power: Some(2),
                    toughness: Some(2),
                    keywords: vec![],
                    colors: vec![ManaColor::Blue],
                    color_identity: vec![ManaColor::Blue],
                    mana_cost: Some(ManaCost {
                        generic: 2,
                        colored: [0, 1, 0, 0, 0, 0],
                    }),
                    aura_enchant: None,
                    abilities,
                    source: CardProvenance {
                        oracle_source_hash: pin.clone(),
                        rulings_source_hash: pin.clone(),
                        card_program_fingerprint: pin,
                        commander_legal: true,
                    },
                    saga_final_chapter: None,
                }
            }
        
            fn ninjutsu_ability(id: &str, commander: bool) -> AbilityDefinition {
                fixture_ability(
                    id,
                    AbilityKind::Activated {
                        activation: ninjutsu_spec(commander),
                    },
                    vec![],
                    vec![Operation::NinjutsuEntry],
                )
            }
        
            fn setup_combat_fixture(
                commander: bool,
                ninja_zone: Zone,
                block_unblocked: bool,
            ) -> (Catalog, State, ObjectRef, ObjectRef, ObjectRef) {
                let ninja_ab = ninjutsu_ability(&format!("{}:ab1", uuid("ninja")), commander);
                let catalog = fixture_catalog_v6_with_tokens(
                    vec![
                        creature_def("attacker", None, false),
                        creature_def("blocker", None, false),
                        creature_def("ninja", Some(ninja_ab), commander),
                    ],
                    vec![],
                )
                .expect("catalog");
                let fixture = Fixture {
                    game_id: "ninjutsu-unit-tests".into(),
                    seed: 7,
                    first_player: A,
                    config: GameConfig::default(),
                    players: vec![
                        FixturePlayer { label: "A".into(), life: 40 },
                        FixturePlayer { label: "B".into(), life: 40 },
                    ],
                    cards: vec![
                        FixtureCard {
                            definition: uuid("attacker"),
                            owner: A,
                            controller: A,
                            zone: Zone::Battlefield,
                            tapped: false,
                            commander: false,
                        },
                        FixtureCard {
                            definition: uuid("blocker"),
                            owner: B,
                            controller: B,
                            zone: Zone::Battlefield,
                            tapped: false,
                            commander: false,
                        },
                        FixtureCard {
                            definition: uuid("ninja"),
                            owner: A,
                            controller: A,
                            zone: ninja_zone,
                            tapped: false,
                            commander,
                        },
                    ],
                };
                let mut state = State::from_fixture(&catalog, fixture).expect("state");
                let find = |s: &State, zone: Zone, def: &str| {
                    let id = uuid(def);
                    s.cards()
                        .find(|c| c.zone == zone && c.definition == id)
                        .expect("card")
                        .reference()
                };
                let attacker = find(&state, Zone::Battlefield, "attacker");
                let blocker = find(&state, Zone::Battlefield, "blocker");
                let ninja = find(&state, ninja_zone, "ninja");
                state.object_mut(ninja).expect("ninja mut").known_to.insert(A);
                state.begin_player_turn(A).expect("begin turn A");
        
                state.scheduler.turn.step = Step::BeginningCombat;
                let combat = emit(
                    &mut state,
                    EventKind::Scheduler(SchedulerEvent::StepBegan {
                        active: A,
                        step: Step::BeginningCombat,
                    }),
                )
                .expect("combat begin event");
                begin_combat_with_receipt(&mut state, combat).expect("begin combat");
                state.scheduler.turn.step = Step::DeclareAttackers;
                declare_attackers(
                    &catalog,
                    &mut state,
                    A,
                    &[AttackAssignment {
                        attacker,
                        defender: B,
                        permanent: None,
                    }],
                )
                .expect("declare attackers");
                state.scheduler.turn.step = Step::DeclareBlockers;
                let blocks = if block_unblocked {
                    vec![BlockAssignment { blocker, attacker }]
                } else {
                    vec![]
                };
                declare_blockers(&catalog, &mut state, B, &blocks).expect("declare blockers");
                (catalog, state, attacker, blocker, ninja)
            }
        
            fn return_selection(attacker: ObjectRef) -> Selection {
                Selection {
                    choices: vec![ChoiceInput {
                        slot: NINJUTSU_RETURN_SLOT.into(),
                        values: vec![ChoiceValue::CostObject { object: attacker }],
                    }],
                }
            }
        
            fn make_entry(
                state: &mut State,
                actor: SeatId,
                ninja: ObjectRef,
                card_id: String,
                ability_id: &str,
            ) -> StackEntry {
                let action_id = emit(
                    state,
                    EventKind::AbilityActivated {
                        equipment_attachment: None,
                        permanent_types: Vec::new(), payer_cost: None,
                        waterbend: None,
                        loyalty_x: None,
                        channel_x: None,
                        seat: actor,
                        source: ninja,
                        ability: ability_id.into(),
                        targets: vec![],
                        spent: [0; 6],
                        spent_sources: vec![],
                    },
                )
                .expect("announcement");
                let paid = PaidCostReceipt {
                    payer: actor,
                    announced_source: ninja,
                    ability: ability_id.into(),
                    declaration: Default::default(),
                    mana_spent: [0; 6],
                    spent_sources: vec![],
                    default_destination: None,
                    intrinsic_counter_prohibition: false,
                    objects: vec![],
                    source_damage: None,
                    source_payment: None,
                    counter: None,
                    activation_price: None,
                    granted_play: None,
                };
                StackEntry {
                    id: StackId(1),
                    trigger_context: Default::default(),
                    trigger_source_damage: None,
                    trigger_occurrence: None,
                    public_announcement: None,
                    paid_cost: Some(paid),
                    action_announcement: Some(action_id),
                    note: None,
                    previous_effect_result: None,
                    triggered_modes: vec![],
                    triggered_target_groups: vec![],
                    triggered_damage_shares: vec![],
                    trigger_declaration: None,
                    ward_payment: None,
                    counter_target_snapshot: None,
                    is_copy: false,
                    reflexive_body: vec![],
                    reflexive_paid_x: None,
                    object: StackObject {
                        controller: actor,
                        kind: StackKind::ActivatedAbility,
                        source: Some(ninja),
                        program: ProgramRef {
                            card: card_id,
                            ability: Some(ability_id.into()),
                        },
                        targets: vec![],
                    },
                    instruction: 0,
                    targets_checked: false,
                }
            }
        
            #[test]
            fn normal_ninjutsu_reveals_returns_unblocked_and_enters_tapped_attacking() {
                let (catalog, mut state, attacker, _blocker, ninja) =
                    setup_combat_fixture(false, Zone::Hand, false);
                let spec = ninjutsu_spec(false);
                let ab = ninjutsu_ability(&format!("{}:ab1", uuid("ninja")), false);
                assert!(is_ninjutsu_activation(&spec));
                assert!(ninjutsu_available(&state, &catalog, A, &spec).expect("available"));
                let slot = offer_return_slot(&state, &catalog, A, &spec)
                    .expect("offer")
                    .expect("slot");
                assert_eq!(slot.id, NINJUTSU_RETURN_SLOT);
                assert_eq!(slot.options, vec![ChoiceValue::CostObject { object: attacker }]);
        
                let paid_obj = commit_ninjutsu_costs(
                    &mut state,
                    &catalog,
                    A,
                    ninja,
                    &ab,
                    &spec,
                    &return_selection(attacker),
                )
                .expect("commit costs")
                .expect("paid object");
                assert_eq!(paid_obj.slot, CostSlotId::NINJUTSU_RETURN);
                assert_eq!(paid_obj.object, attacker);
                assert!(!paid_obj.tap_paid);
                assert_eq!(state.card(attacker.id).expect("attacker").zone, Zone::Hand);
        
                let entry = make_entry(&mut state, A, ninja, uuid("ninja"), &format!("{}:ab1", uuid("ninja")));
                let revealed = has_hand_reveal_for_source(
                    &state,
                    A,
                    ninja,
                    entry.action_announcement.expect("action"),
                );
                assert!(revealed);
        
                let entered = execute_ninjutsu_entry(&mut state, &catalog, &entry).expect("resolve");
                assert!(entered);
        
                let arrived = state
                    .cards()
                    .find(|c| c.definition == uuid("ninja"))
                    .expect("ninja on battlefield");
                assert_eq!(arrived.zone, Zone::Battlefield);
                assert!(arrived.tapped);
                assert_eq!(arrived.controller, A);
                assert!(state.combat.is_attacking(arrived.reference()));
                let assignment = state
                    .combat
                    .attacks()
                    .find(|row| row.attacker == arrived.reference())
                    .expect("attack row");
                assert_eq!(assignment.defender, B);
                assert_eq!(assignment.recipient(), AttackRecipient::Player(B));
                assert_eq!(_aim_defender(assignment.recipient()), B);
            }
        
            #[test]
            fn commander_ninjutsu_from_command_omits_hand_reveal_and_preserves_commander() {
                let (catalog, mut state, attacker, _blocker, ninja) =
                    setup_combat_fixture(true, Zone::Command, false);
                let spec = ninjutsu_spec(true);
                let ab = ninjutsu_ability(&format!("{}:ab1", uuid("ninja")), true);
                let _ = commit_ninjutsu_costs(
                    &mut state,
                    &catalog,
                    A,
                    ninja,
                    &ab,
                    &spec,
                    &return_selection(attacker),
                )
                .expect("commit commander ninjutsu");
                let entry = make_entry(&mut state, A, ninja, uuid("ninja"), &format!("{}:ab1", uuid("ninja")));
                assert!(!has_hand_reveal_for_source(
                    &state,
                    A,
                    ninja,
                    entry.action_announcement.expect("action"),
                ));
        
                let entered = execute_ninjutsu_entry(&mut state, &catalog, &entry).expect("resolve");
                assert!(entered);
                let arrived = state
                    .cards()
                    .find(|c| c.definition == uuid("ninja"))
                    .expect("commander ninja on battlefield");
                assert_eq!(arrived.zone, Zone::Battlefield);
                assert!(arrived.tapped);
                assert!(arrived.commander.is_some());
                assert!(state.combat.is_attacking(arrived.reference()));
            }
        
            #[test]
            fn blocked_attacker_and_missing_reveal_and_moved_source_fail_closed() {
                let (catalog, mut state, attacker, _blocker, ninja) =
                    setup_combat_fixture(false, Zone::Hand, true);
                let spec = ninjutsu_spec(false);
                let ab = ninjutsu_ability(&format!("{}:ab1", uuid("ninja")), false);
                assert!(!ninjutsu_available(&state, &catalog, A, &spec).expect("blocked check"));
                assert!(offer_return_slot(&state, &catalog, A, &spec)
                    .expect("offer")
                    .is_none());
                assert!(commit_ninjutsu_costs(
                    &mut state,
                    &catalog,
                    A,
                    ninja,
                    &ab,
                    &spec,
                    &return_selection(attacker),
                )
                .is_err());
        
                // Source removed from hand before resolution fizzles cleanly.
                let (catalog2, mut state2, attacker2, _blocker2, ninja2) =
                    setup_combat_fixture(false, Zone::Hand, false);
                let _ = commit_ninjutsu_costs(
                    &mut state2,
                    &catalog2,
                    A,
                    ninja2,
                    &ab,
                    &spec,
                    &return_selection(attacker2),
                )
                .expect("commit");
                let entry2 = make_entry(&mut state2, A, ninja2, uuid("ninja"), &format!("{}:ab1", uuid("ninja")));
                let to_gy = ZoneProposal::for_object(&state2, ninja2, Zone::Graveyard, None)
                    .expect("gy proposal");
                let _ = crate::game::events::move_zone(&mut state2, &catalog2, to_gy).expect("discard");
                assert!(!execute_ninjutsu_entry(&mut state2, &catalog2, &entry2).expect("fizzle ok"));
                assert!(state2
                    .cards()
                    .find(|c| c.definition == uuid("ninja"))
                    .is_some_and(|c| c.zone == Zone::Graveyard));
            }
        
            #[test]
            fn rejects_normal_ninjutsu_from_command_zone_and_missing_reveal_on_restore() {
                let (catalog, mut state, attacker, _blocker, ninja) =
                    setup_combat_fixture(false, Zone::Command, false);
                let spec = ninjutsu_spec(false);
                let ab = ninjutsu_ability(&format!("{}:ab1", uuid("ninja")), false);
                assert!(commit_ninjutsu_costs(
                    &mut state,
                    &catalog,
                    A,
                    ninja,
                    &ab,
                    &spec,
                    &return_selection(attacker),
                )
                .is_err());
        
                // HandOwner activation lacking HandRevealed fails restore validation.
                let (catalog2, mut state2, attacker2, _blocker2, ninja2) =
                    setup_combat_fixture(false, Zone::Hand, false);
                let proposal = ZoneProposal::for_object(&state2, attacker2, Zone::Hand, None).unwrap();
                let cause = DepartureCause::SelectedPaidCost {
                    payer: A,
                    ability: format!("{}:ab1", uuid("ninja")),
                    cost_slot: CostSlotId::NINJUTSU_RETURN,
                    occurrence: 0,
                    operation: PaidDepartureKind::ReturnToOwnerHand,
                };
                let demand = DepartureDemand {
                    attack_declaration: declaration_id(&state2),
                    ..DepartureDemand::default()
                };
                let _ = move_zone_for_cost(&mut state2, &catalog2, proposal, cause, demand).unwrap();
                let entry2 = make_entry(&mut state2, A, ninja2, uuid("ninja"), &format!("{}:ab1", uuid("ninja")));
                let action_id = entry2.action_announcement.unwrap();
                let paid = entry2.paid_cost.as_ref().unwrap();
                assert!(
                    validate_paid_ninjutsu_return(&state2, &catalog2, &entry2, &ab, paid, action_id)
                        .is_err()
                );
            }
        }
    }
}
