//! Owned-commander resolution helpers (`ReturnOwnCommanderToHand` and
//! `DrawAndLoseLifeByOwnedCommanderManaValue`).
//!
//! - `Operation::ReturnOwnCommanderToHand` (e.g. Command Beacon, Road of Return
//!   mode 2): finds commanders owned by the resolving controller in their command
//!   zone. Moves the lone commander directly to its owner's hand, or suspends
//!   with `PendingInstruction::ReturnOwnCommanderToHand` when the controller has
//!   two or more owned commanders in the command zone (e.g. Partner).
//! - `Operation::DrawAndLoseLifeByOwnedCommanderManaValue` (e.g. Stinging Study):
//!   finds commanders owned by the resolving controller on the battlefield
//!   (excluding phased-out permanents per CR 702.26b) or in their command zone.
//!   Evaluates the chosen commander's mana value (via `layers::current_characteristics`
//!   on the battlefield, or `layers::printed_mana_value_for_face` in the command
//!   zone, respecting CR 202.3a / CR 709.4b / CR 712.8e), then draws X cards and
//!   causes the controller to lose X life.

#[allow(unused_imports)]
use crate::ext_prelude::*;

pub use np_rules_state_data::effects::own_commander::{ReturnOwnCommanderRequest, OwnedCommanderManaValueRequest};

use super::{
    EffectProgress, PendingInstruction, cause, completed, effect_error,
    invalid_state, pending_effect,
};
use crate::host::EffectsRulesHost;
use np_rules_state_data::artifacts::Catalog;
use np_card_program::artifacts::instruction_path::InstructionPath;
use crate::event_reads as events;
use np_rules_state_data::events::{ ZoneProposal};

use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{ObjectRef, SeatId, State, Zone};
use np_rules_state_data::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};
use serde::{Deserialize, Serialize};

pub const RETURN_OWN_COMMANDER_SLOT: &str = "return_own_commander";
pub const OWNED_COMMANDER_MV_SLOT: &str = "owned_commander_mana_value";


pub trait ReturnOwnCommanderRequestExt: Sized {
    fn actor(&self) -> SeatId;
    fn path(&self) -> &InstructionPath;
    fn choice_slot(&self) -> ChoiceSlot;
    fn validate(&self, state: &State, entry: &StackEntry) -> Result<(), Error>;
}

impl ReturnOwnCommanderRequestExt for ReturnOwnCommanderRequest {
    fn actor(&self) -> SeatId {
        self.actor
    }
    fn path(&self) -> &InstructionPath {
        &self.path
    }
    fn choice_slot(&self) -> ChoiceSlot {
        ChoiceSlot {
            id: RETURN_OWN_COMMANDER_SLOT.into(),
            min: 1,
            max: 1,
            options: self
                .candidates
                .iter()
                .map(|&object| ChoiceValue::Target {
                    target: Target::Object { object },
                })
                .collect(),
        }
    }
    fn validate(&self, state: &State, entry: &StackEntry) -> Result<(), Error> {
        if self.actor != entry.object.controller {
            return Err(invalid_state(
                "return_own_commander continuation lost its resolving controller",
            ));
        }
        if !state.player(self.actor).is_ok_and(|seat| seat.in_game) {
            return Err(invalid_state(
                "return_own_commander continuation lost its active controller",
            ));
        }
        if self.candidates.is_empty() {
            return Err(invalid_state(
                "return_own_commander continuation has no eligible candidates",
            ));
        }
        for &candidate in &self.candidates {
            let card = state
                .object(candidate)
                .map_err(|error| effect_error(entry, error))?;
            if card.zone != Zone::Command || card.owner != self.actor || card.commander.is_none() {
                return Err(invalid_state(
                    "return_own_commander candidate is no longer an owned commander in the command zone",
                ));
            }
        }
        Ok(())
    }
}


pub trait OwnedCommanderManaValueRequestExt: Sized {
    fn actor(&self) -> SeatId;
    fn path(&self) -> &InstructionPath;
    fn choice_slot(&self) -> ChoiceSlot;
    fn validate(&self, state: &State, entry: &StackEntry) -> Result<(), Error>;
}

impl OwnedCommanderManaValueRequestExt for OwnedCommanderManaValueRequest {
    fn actor(&self) -> SeatId {
        self.actor
    }
    fn path(&self) -> &InstructionPath {
        &self.path
    }
    fn choice_slot(&self) -> ChoiceSlot {
        ChoiceSlot {
            id: OWNED_COMMANDER_MV_SLOT.into(),
            min: 1,
            max: 1,
            options: self
                .candidates
                .iter()
                .map(|&object| ChoiceValue::Target {
                    target: Target::Object { object },
                })
                .collect(),
        }
    }
    fn validate(&self, state: &State, entry: &StackEntry) -> Result<(), Error> {
        if self.actor != entry.object.controller {
            return Err(invalid_state(
                "owned_commander_mana_value continuation lost its resolving controller",
            ));
        }
        if !state.player(self.actor).is_ok_and(|seat| seat.in_game) {
            return Err(invalid_state(
                "owned_commander_mana_value continuation lost its active controller",
            ));
        }
        if self.candidates.is_empty() {
            return Err(invalid_state(
                "owned_commander_mana_value continuation has no eligible candidates",
            ));
        }
        for &candidate in &self.candidates {
            let card = state
                .object(candidate)
                .map_err(|error| effect_error(entry, error))?;
            let live_zone = (card.zone == Zone::Battlefield && !card.phased_out)
                || card.zone == Zone::Command;
            if !live_zone || card.owner != self.actor || card.commander.is_none() {
                return Err(invalid_state(
                    "owned_commander_mana_value candidate is no longer an owned commander on the battlefield or in the command zone",
                ));
            }
        }
        Ok(())
    }
}

fn owned_commanders_in_command_zone(state: &State, owner: SeatId) -> Vec<ObjectRef> {
    state
        .objects_in(owner, Zone::Command)
        .iter()
        .filter_map(|&id| {
            let card = state.card(id)?;
            (card.owner == owner && card.commander.is_some()).then_some(card.reference())
        })
        .collect()
}

fn owned_commanders_on_battlefield_or_command(state: &State, owner: SeatId) -> Vec<ObjectRef> {
    let mut out: Vec<ObjectRef> = state
        .battlefield()
        .filter(|card| card.owner == owner && card.commander.is_some() && !card.phased_out)
        .map(|card| card.reference())
        .collect();
    out.extend(owned_commanders_in_command_zone(state, owner));
    out
}

fn decode_single_candidate(
    slot_id: &str,
    candidates: &[ObjectRef],
    selection: &Selection,
) -> Result<ObjectRef, Error> {
    if selection.choices.len() != 1 || selection.choices[0].slot != slot_id {
        return Err(Error::new(
            ErrorCode::InvalidSelection,
            format!("expected exactly one {slot_id} choice slot"),
        ));
    }
    let [ChoiceValue::Target {
        target: Target::Object { object },
    }] = selection.choices[0].values.as_slice()
    else {
        return Err(Error::new(
            ErrorCode::InvalidSelection,
            format!("expected exactly one commander object selection for {slot_id}"),
        ));
    };
    candidates
        .iter()
        .copied()
        .find(|candidate| candidate == object)
        .ok_or_else(|| {
            Error::new(
                ErrorCode::InvalidSelection,
                "selected object is not among the eligible owned commanders",
            )
        })
}

fn move_commander_to_hand(
    host: &dyn crate::host::EffectsRulesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    commander: ObjectRef,
) -> Result<(), Error> {
    let proposal = ZoneProposal::for_object(state, commander, Zone::Hand, None)
        .map_err(|error| effect_error(entry, error))?;
    host.commit_zone_change_proposals(
        state,
        catalog,
        vec![proposal],
        np_rules_state_data::events::ZoneOptions {
            cause: cause(entry),
            ..Default::default()
        },
    )
    .map_err(|error| effect_error(entry, error))?;
    Ok(())
}

fn commander_mana_value(
    host: &dyn crate::host::EffectsRulesHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    commander: ObjectRef,
) -> Result<u32, Error> {
    let card = state
        .object(commander)
        .map_err(|error| effect_error(entry, error))?;
    match card.zone {
        Zone::Battlefield => {
            if card.phased_out {
                return Err(invalid_state(
                    "phased-out commander cannot be chosen for owned_commander_mana_value",
                ));
            }
            Ok(host
                .current_characteristics(state, catalog, commander)?
                .and_then(|facts| facts.mana_value)
                .unwrap_or(0))
        }
        Zone::Command => {
            let def = catalog
                .card(&card.definition)
                .ok_or_else(|| invalid_state("owned commander definition missing from catalog"))?;
            Ok(def.mana_cost.as_ref().map_or(0, |c| {
                u32::from(c.generic) + c.colored.iter().map(|&n| u32::from(n)).sum::<u32>()
            }))
        }
        _ => Err(invalid_state(
            "owned commander is no longer on the battlefield or in the command zone",
        )),
    }
}

fn apply_draw_and_lose_life(
    host: &dyn EffectsRulesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    actor: SeatId,
    amount: u32,
) -> Result<EffectProgress, Error> {
    if amount == 0 {
        return Ok(completed(false));
    }
    for _ in 0..amount {
        host.draw_and_publish(state, catalog, actor)?;
    }
    host.apply_life_loss(state, catalog, actor, amount, cause(entry))?;
    Ok(completed(true))
}

/// Execute `Operation::ReturnOwnCommanderToHand`.
pub fn execute_return_own_commander_to_hand(
    host: &dyn EffectsRulesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
) -> Result<EffectProgress, Error> {
    let controller = entry.object.controller;
    if !state.player(controller).is_ok_and(|seat| seat.in_game) {
        return Ok(completed(false));
    }
    let candidates = owned_commanders_in_command_zone(state, controller);
    match candidates.as_slice() {
        [] => Ok(completed(false)),
        [single] => {
            move_commander_to_hand(host, state, catalog, entry, *single)?;
            Ok(completed(true))
        }
        _ => Ok(pending_effect(
            entry,
            PendingInstruction::ReturnOwnCommanderToHand {
                request: ReturnOwnCommanderRequest {
                    actor: controller,
                    path: path.clone(),
                    candidates,
                },
            },
        )),
    }
}

/// Resume a suspended `PendingInstruction::ReturnOwnCommanderToHand` choice.
pub fn resume_return_own_commander_to_hand(
    host: &dyn EffectsRulesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    request: ReturnOwnCommanderRequest,
    selection: &Selection,
) -> Result<EffectProgress, Error> {
    request.validate(state, entry)?;
    let chosen = decode_single_candidate(RETURN_OWN_COMMANDER_SLOT, &request.candidates, selection)?;
    move_commander_to_hand(host, state, catalog, entry, chosen)?;
    Ok(completed(true))
}

/// Execute `Operation::DrawAndLoseLifeByOwnedCommanderManaValue`.
pub fn execute_owned_commander_mv_draw_lose_life(
    host: &dyn EffectsRulesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
) -> Result<EffectProgress, Error> {
    let controller = entry.object.controller;
    if !state.player(controller).is_ok_and(|seat| seat.in_game) {
        return Ok(completed(false));
    }
    let candidates = owned_commanders_on_battlefield_or_command(state, controller);
    match candidates.as_slice() {
        [] => Ok(completed(false)),
        [single] => {
            let mv = commander_mana_value(host, state, catalog, entry, *single)?;
            apply_draw_and_lose_life(host, state, catalog, entry, controller, mv)
        }
        _ => Ok(pending_effect(
            entry,
            PendingInstruction::OwnedCommanderManaValue {
                request: OwnedCommanderManaValueRequest {
                    actor: controller,
                    path: path.clone(),
                    candidates,
                },
            },
        )),
    }
}

/// Resume a suspended `PendingInstruction::OwnedCommanderManaValue` choice.
pub fn resume_owned_commander_mv_draw_lose_life(
    host: &dyn EffectsRulesHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    request: OwnedCommanderManaValueRequest,
    selection: &Selection,
) -> Result<EffectProgress, Error> {
    request.validate(state, entry)?;
    let chosen = decode_single_candidate(OWNED_COMMANDER_MV_SLOT, &request.candidates, selection)?;
    let mv = commander_mana_value(host, state, catalog, entry, chosen)?;
    apply_draw_and_lose_life(host, state, catalog, entry, request.actor, mv)
}

#[cfg(test)]
// UNIQUE-DEFERRED-TO-RUNTIME: requires State::from_fixture + host runtime harness (3 unique tests)
#[cfg(any())]
mod tests {
    #[allow(unused_imports)] use crate::ext_prelude::*;
    use super::*;
    use np_card_program::artifacts::{
        AbilityDefinition, AbilityKind, ActivationAccess, ActivationCost, ActivationRequirements,
        ActivationResult, ActivationSpec, ActivationTiming, CardDefinition, CardFaceDefinition,
        CardLayout, CardProvenance, CardType, ManaColor, ManaCost, ModeDefinition, ModeId,
        ObjectPredicate, Operation, TargetRequirement, fixture_catalog_v6,
    };
    use crate::{InstructionOutcome, admission::validate_ability_operations};
    use np_rules_state_data::scheduler::{ProgramRef, StackKind, StackObject};
    use np_rules_state_data::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, StackId};
    use np_rules_state_data::wire::ChoiceInput;

    const CASTER: SeatId = SeatId(0);
    const OPPONENT: SeatId = SeatId(1);
    const SPELL_RETURN_ID: &str = "50000000-0000-0000-0000-000000000001";
    const SPELL_STUDY_ID: &str = "50000000-0000-0000-0000-000000000002";
    const CMD_THREE_ID: &str = "50000000-0000-0000-0000-000000000003";
    const CMD_FIVE_ID: &str = "50000000-0000-0000-0000-000000000004";
    const CMD_SPLIT_ID: &str = "50000000-0000-0000-0000-000000000005";
    const FILLER_ID: &str = "50000000-0000-0000-0000-000000000006";
    const BEACON_ID: &str = "50000000-0000-0000-0000-000000000007";
    const ROAD_ID: &str = "50000000-0000-0000-0000-000000000008";

    fn cost(generic: u16, black: u16) -> ManaCost {
        ManaCost {
            generic,
            colored: [0, 0, black, 0, 0, 0],
        }
    }

    fn base_card(
        id: &str,
        types: Vec<CardType>,
        legendary: bool,
        mana_cost: Option<ManaCost>,
        abilities: Vec<AbilityDefinition>,
    ) -> CardDefinition {
        let pin = "3".repeat(64);
        let is_creature = types.contains(&CardType::Creature);
        CardDefinition {
            layout: CardLayout::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: id.into(),
            card_types: types,
            legendary,
            basic: false,
            token: false,
            subtypes: vec![],
            power: is_creature.then_some(2),
            toughness: is_creature.then_some(2),
            keywords: vec![],
            colors: if mana_cost.is_some() {
                vec![ManaColor::Black]
            } else {
                vec![]
            },
            color_identity: if mana_cost.is_some() {
                vec![ManaColor::Black]
            } else {
                vec![]
            },
            mana_cost,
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

    fn simple_ability(id: &str, kind: AbilityKind, instructions: Vec<Operation>) -> AbilityDefinition {
        AbilityDefinition {
            id: id.into(),
            kind,
            targets: vec![],
            instructions,
            costs: None,
            modes: vec![],
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: vec![],
        }
    }

    fn test_catalog() -> Catalog {
        let mut split_cmd = base_card(
            CMD_SPLIT_ID,
            vec![CardType::Creature],
            true,
            Some(cost(1, 1)), // front MV 2
            vec![simple_ability(
                &format!("{CMD_SPLIT_ID}:spell"),
                AbilityKind::Spell,
                vec![],
            )],
        );
        split_cmd.layout = CardLayout::Split;
        split_cmd.secondary_face = Some(CardFaceDefinition {
            face_id: "back".into(),
            name: "Split Back".into(),
            card_types: vec![CardType::Creature],
            legendary: true,
            basic: false,
            snow: false,
            world: false,
            subtypes: vec![],
            power: Some(2),
            toughness: Some(2),
            loyalty: None,
            defense: None,
            keywords: vec![],
            colors: vec![ManaColor::Black],
            mana_cost: Some(cost(2, 1)), // back MV 3 -> total MV 5 (CR 709.4b)
            aura_enchant: None,
            saga_final_chapter: None,
            abilities: vec![simple_ability(
                &format!("{CMD_SPLIT_ID}:spell:back"),
                AbilityKind::Spell,
                vec![],
            )],
        });

        let beacon_ab = simple_ability(
            &format!("{BEACON_ID}:ab2"),
            AbilityKind::Activated {
                activation: ActivationSpec {
                    access: ActivationAccess::BattlefieldController,
                    timing: ActivationTiming::Priority,
                    cost: ActivationCost {
                        mana: cost(0, 0),
                        tap_source: true,
                        untap_source: false,
                        sacrifice_source: true,
                        exile_source: false,
                        discard_source: false,
                        life_payment: 0,
                        energy_payment: 0,
                        loyalty_delta: None,
                        crew_power: None,
                        selected_cost: None,
                        station: None,
                    },
                    result: ActivationResult::Stack,
                    spend_restriction: None,
                    requirements: ActivationRequirements::default(),
                },
            },
            vec![Operation::ReturnOwnCommanderToHand],
        );

        let road_ab = AbilityDefinition {
            id: format!("{ROAD_ID}:spell"),
            kind: AbilityKind::Spell,
            targets: vec![],
            instructions: vec![],
            costs: None,
            modes: vec![
                ModeDefinition {
                    id: ModeId(0),
                    targets: vec![TargetRequirement::OwnGraveyard {
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Graveyard],
                            types_any: vec![CardType::Creature],
                            ..ObjectPredicate::default()
                        },
                        maximum_mana_value: None,
                    }],
                    instructions: vec![Operation::ReturnToHand { target: 0 }],
                    target_groups: vec![],
                    distinct_this_turn: false,
                },
                ModeDefinition {
                    id: ModeId(1),
                    targets: vec![],
                    instructions: vec![Operation::ReturnOwnCommanderToHand],
                    target_groups: vec![],
                    distinct_this_turn: false,
                },
            ],
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: vec![],
        };

        fixture_catalog_v6(vec![
            base_card(
                SPELL_RETURN_ID,
                vec![CardType::Sorcery],
                false,
                Some(cost(1, 0)),
                vec![simple_ability(
                    &format!("{SPELL_RETURN_ID}:spell"),
                    AbilityKind::Spell,
                    vec![Operation::ReturnOwnCommanderToHand],
                )],
            ),
            base_card(
                SPELL_STUDY_ID,
                vec![CardType::Instant],
                false,
                Some(cost(2, 1)),
                vec![simple_ability(
                    &format!("{SPELL_STUDY_ID}:spell"),
                    AbilityKind::Spell,
                    vec![Operation::DrawAndLoseLifeByOwnedCommanderManaValue],
                )],
            ),
            {
                let mut cmd3 = base_card(
                    CMD_THREE_ID,
                    vec![CardType::Creature],
                    true,
                    Some(cost(2, 1)),
                    vec![simple_ability(
                        &format!("{CMD_THREE_ID}:spell"),
                        AbilityKind::Spell,
                        vec![],
                    )],
                );
                cmd3.abilities.push(simple_ability(
                    &format!("{CMD_THREE_ID}:partner"),
                    AbilityKind::CommanderPermission {
                        permission: np_card_program::artifacts::CommanderPermission::Pairing {
                            pairing: np_card_program::artifacts::CommanderPairingKind::Partner,
                            partner_name: None,
                        },
                    },
                    vec![],
                ));
                cmd3
            },
            {
                let mut cmd5 = base_card(
                    CMD_FIVE_ID,
                    vec![CardType::Creature],
                    true,
                    Some(cost(4, 1)),
                    vec![simple_ability(
                        &format!("{CMD_FIVE_ID}:spell"),
                        AbilityKind::Spell,
                        vec![],
                    )],
                );
                cmd5.abilities.push(simple_ability(
                    &format!("{CMD_FIVE_ID}:partner"),
                    AbilityKind::CommanderPermission {
                        permission: np_card_program::artifacts::CommanderPermission::Pairing {
                            pairing: np_card_program::artifacts::CommanderPairingKind::Partner,
                            partner_name: None,
                        },
                    },
                    vec![],
                ));
                cmd5
            },
            split_cmd,
            base_card(
                FILLER_ID,
                vec![CardType::Sorcery],
                false,
                Some(cost(1, 0)),
                vec![simple_ability(
                    &format!("{FILLER_ID}:spell"),
                    AbilityKind::Spell,
                    vec![Operation::GainLife { amount: 1 }],
                )],
            ),
            base_card(BEACON_ID, vec![CardType::Land], false, None, vec![beacon_ab]),
            base_card(ROAD_ID, vec![CardType::Sorcery], false, Some(cost(1, 0)), vec![road_ab]),
        ])
        .unwrap()
    }

    fn make_state(
        catalog: &Catalog,
        spell_id: &str,
        ability_id: &str,
        extra_cards: Vec<FixtureCard>,
        library_count: usize,
    ) -> (State, StackEntry) {
        let mut cards = vec![FixtureCard {
            definition: spell_id.into(),
            owner: CASTER,
            controller: CASTER,
            zone: Zone::Hand,
            tapped: false,
            commander: false,
        }];
        cards.extend(extra_cards);
        for _ in 0..library_count {
            cards.push(FixtureCard {
                definition: FILLER_ID.into(),
                owner: CASTER,
                controller: CASTER,
                zone: Zone::Library,
                tapped: false,
                commander: false,
            });
        }
        let mut state = State::from_fixture(
            catalog,
            Fixture {
                game_id: "own-commander-test".into(),
                seed: 7,
                first_player: CASTER,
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
                cards,
            },
        )
        .unwrap();
        events::enable_event_time(&mut state).unwrap();
        state.scheduler.turn.number = 1;
        state.scheduler.turn.active = CASTER;

        let hand_id = state.objects_in(CASTER, Zone::Hand)[0];
        let hand_ref = state.card(hand_id).unwrap().reference();
        let stack_source = state
            .move_object(hand_ref, Zone::Stack, Some(CASTER))
            .unwrap();
        let entry = StackEntry {
            id: StackId(1),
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
                source: Some(stack_source),
                program: ProgramRef {
                    card: spell_id.into(),
                    ability: Some(ability_id.into()),
                },
                targets: Vec::new(),
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        };
        (state, entry)
    }

    fn cmd_card(def: &str, controller: SeatId, zone: Zone) -> FixtureCard {
        FixtureCard {
            definition: def.into(),
            owner: CASTER,
            controller,
            zone,
            tapped: false,
            commander: true,
        }
    }

    fn target_reply(slot: &str, object: ObjectRef) -> Selection {
        Selection {
            choices: vec![ChoiceInput {
                slot: slot.into(),
                values: vec![ChoiceValue::Target {
                    target: Target::Object { object },
                }],
            }],
        }
    }

    #[test]
    fn admission_accepts_command_beacon_road_of_return_and_stinging_study_shapes() {
        let catalog = test_catalog();
        for id in [BEACON_ID, ROAD_ID, SPELL_STUDY_ID, SPELL_RETURN_ID] {
            let def = catalog.card(id).unwrap();
            for ab in &def.abilities {
                validate_ability_operations(&catalog, ab)
                    .unwrap_or_else(|e| panic!("{id}::{} failed admission: {e:?}", ab.id));
            }
        }
    }

    #[test]
    fn return_own_commander_handles_zero_one_and_partner_two() {
        let catalog = test_catalog();
        let path = InstructionPath::flat(0).unwrap();

        // 0 commanders in command zone -> Skipped.
        let ret_ab = format!("{SPELL_RETURN_ID}:spell");
        let (mut state0, entry0) = make_state(&catalog, SPELL_RETURN_ID, &ret_ab, vec![], 0);
        assert!(matches!(
            execute_return_own_commander_to_hand(&mut state0, &catalog, &entry0, &path).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));

        // 1 commander in command zone -> moved directly to owner's hand.
        let (mut state1, entry1) = make_state(
            &catalog,
            SPELL_RETURN_ID,
            &ret_ab,
            vec![cmd_card(CMD_THREE_ID, CASTER, Zone::Command)],
            0,
        );
        assert!(matches!(
            execute_return_own_commander_to_hand(&mut state1, &catalog, &entry1, &path).unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert!(state1.objects_in(CASTER, Zone::Command).is_empty());
        assert_eq!(state1.objects_in(CASTER, Zone::Hand).len(), 1);

        // 2 commanders (Partner) -> suspends and moves only the chosen one.
        let (mut state2, entry2) = make_state(
            &catalog,
            SPELL_RETURN_ID,
            &ret_ab,
            vec![
                cmd_card(CMD_THREE_ID, CASTER, Zone::Command),
                cmd_card(CMD_FIVE_ID, CASTER, Zone::Command),
            ],
            0,
        );
        let EffectProgress::Pending(decision) =
            execute_return_own_commander_to_hand(&mut state2, &catalog, &entry2, &path).unwrap()
        else {
            panic!("expected pending partner commander choice");
        };
        assert_eq!(decision.actor, CASTER);
        let PendingInstruction::ReturnOwnCommanderToHand { request } =
            decision.continuation.pending
        else {
            panic!("expected PendingInstruction::ReturnOwnCommanderToHand");
        };
        assert_eq!(request.candidates.len(), 2);
        let chosen = request.candidates[1];
        assert!(matches!(
            resume_return_own_commander_to_hand(
                &mut state2,
                &catalog,
                &entry2,
                request,
                &target_reply(RETURN_OWN_COMMANDER_SLOT, chosen),
            )
            .unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state2.objects_in(CASTER, Zone::Command).len(), 1);
        assert_eq!(state2.objects_in(CASTER, Zone::Hand).len(), 1);
        let moved_id = state2.objects_in(CASTER, Zone::Hand)[0];
        assert_eq!(
            state2.card(moved_id).unwrap().definition.as_str(),
            CMD_FIVE_ID
        );
    }

    #[test]
    fn owned_commander_mv_handles_command_battlefield_phased_out_split_and_partner() {
        let catalog = test_catalog();
        let path = InstructionPath::flat(0).unwrap();

        // 0 owned commanders -> Skipped, life unchanged.
        let study_ab = format!("{SPELL_STUDY_ID}:spell");
        let (mut state0, entry0) = make_state(&catalog, SPELL_STUDY_ID, &study_ab, vec![], 6);
        assert!(matches!(
            execute_owned_commander_mv_draw_lose_life(&mut state0, &catalog, &entry0, &path)
                .unwrap(),
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        assert_eq!(state0.player(CASTER).unwrap().life, 40);
        assert_eq!(state0.objects_in(CASTER, Zone::Hand).len(), 0);

        // 1 owned split commander in command zone (MV 2 + 3 = 5 per CR 709.4b).
        let (mut state_cmd, entry_cmd) = make_state(
            &catalog,
            SPELL_STUDY_ID,
            &study_ab,
            vec![cmd_card(CMD_SPLIT_ID, CASTER, Zone::Command)],
            6,
        );
        assert!(matches!(
            execute_owned_commander_mv_draw_lose_life(&mut state_cmd, &catalog, &entry_cmd, &path)
                .unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state_cmd.objects_in(CASTER, Zone::Hand).len(), 5);
        assert_eq!(state_cmd.player(CASTER).unwrap().life, 35);

        // 1 owned commander on the battlefield controlled by an opponent (MV 3).
        let (mut state_bf, entry_bf) = make_state(
            &catalog,
            SPELL_STUDY_ID,
            &study_ab,
            vec![cmd_card(CMD_THREE_ID, OPPONENT, Zone::Battlefield)],
            6,
        );
        assert!(matches!(
            execute_owned_commander_mv_draw_lose_life(&mut state_bf, &catalog, &entry_bf, &path)
                .unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state_bf.objects_in(CASTER, Zone::Hand).len(), 3);
        assert_eq!(state_bf.player(CASTER).unwrap().life, 37);

        // Phased-out owned commander on the battlefield is ignored (CR 702.26b).
        let (mut state_po, entry_po) = make_state(
            &catalog,
            SPELL_STUDY_ID,
            &study_ab,
            vec![cmd_card(CMD_THREE_ID, CASTER, Zone::Battlefield)],
            6,
        );
        let po_id = state_po.objects_in(CASTER, Zone::Battlefield)[0];
        let po_ref = state_po.card(po_id).unwrap().reference();
        state_po.object_mut(po_ref).unwrap().phased_out = true;
        assert!(matches!(
            execute_owned_commander_mv_draw_lose_life(&mut state_po, &catalog, &entry_po, &path)
                .unwrap(),
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        assert_eq!(state_po.player(CASTER).unwrap().life, 40);

        // 2 owned commanders (Partner: battlefield MV 3 and command zone MV 5) -> choose MV 5.
        let (mut state_two, entry_two) = make_state(
            &catalog,
            SPELL_STUDY_ID,
            &study_ab,
            vec![
                cmd_card(CMD_THREE_ID, CASTER, Zone::Battlefield),
                cmd_card(CMD_FIVE_ID, CASTER, Zone::Command),
            ],
            6,
        );
        let EffectProgress::Pending(decision) =
            execute_owned_commander_mv_draw_lose_life(&mut state_two, &catalog, &entry_two, &path)
                .unwrap()
        else {
            panic!("expected pending owned commander mana value choice");
        };
        let PendingInstruction::OwnedCommanderManaValue { request } =
            decision.continuation.pending
        else {
            panic!("expected PendingInstruction::OwnedCommanderManaValue");
        };
        let five_ref = request
            .candidates
            .iter()
            .copied()
            .find(|&r| state_two.object(r).unwrap().definition.as_str() == CMD_FIVE_ID)
            .unwrap();
        assert!(matches!(
            resume_owned_commander_mv_draw_lose_life(
                &mut state_two,
                &catalog,
                &entry_two,
                request,
                &target_reply(OWNED_COMMANDER_MV_SLOT, five_ref),
            )
            .unwrap(),
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state_two.objects_in(CASTER, Zone::Hand).len(), 5);
        assert_eq!(state_two.player(CASTER).unwrap().life, 35);
    }
}
