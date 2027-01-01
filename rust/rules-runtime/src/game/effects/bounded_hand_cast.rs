//! Resolution-time bounded free cast from hand or command zone (CR 601.2 / CR 608.2g).
//!
//! Resolves `Operation::BoundedHandCast`:
//! - Evaluates the optional mana-value ceiling from:
//!   - `BoundedHandCastLimit::None` (e.g., *Maelstrom Archangel*, *Geode Golem*)
//!   - `BoundedHandCastLimit::Amount(expr)` (e.g., Expertise spells, *Electrodominance*
//!     via `BoundAmountRef::AnnouncedX`, *Gandalf, Party Guest* via `PublicQuery` * 2,
//!     *Buster Sword* / *Glamdring* via `BoundAmountRef::CommittedEventAmount`)
//!   - `BoundedHandCastLimit::SourceCounter { counter }` (e.g., *Lady Octopus, Inspired Inventor*,
//!     with LKI fallback via `events::departure` + `state.object_lki` per CR 113.7a / 608.2h)
//!   - `BoundedHandCastLimit::CommittedCastManaValue` (e.g., *Kellan, the Kid*)
//! - Gathers eligible face-up cards owned by the resolving controller in `Zone::Hand`
//!   (or owned commanders in `Zone::Command` for `ControllerCommandCommander`),
//!   respecting `exclude_land` and `types_any`.
//! - Suspends with `PendingInstruction::BoundedHandCast` offering each eligible card
//!   plus `"decline"`.
//! - On choosing a card, revalidates eligibility and records a turn-scoped
//!   `ResolutionFreeCast` permission via `State::grant_resolution_free_cast`,
//!   which `actions::cast_paths` exposes as `CastMethod::WithoutManaCost`
//!   bypassing ordinary sorcery timing restrictions.
//! - On declining, if `or_put_land_onto_battlefield` is set (e.g., *Kellan, the Kid*)
//!   and the controller has land cards in hand, transitions to `ChooseLand` so they
//!   may put a land card from their hand onto the battlefield.
//! - Cross-owner opponent hand inspection casts (schema_version 4: *Silent-Blade Oni*,
//!   *Mindleech Mass*) remain fail-closed until `state/objects.rs` admits non-exile
//!   cross-owner stack placement authority.

use super::{
    EffectProgress, PendingInstruction, amounts, completed, effect_error, invalid_state,
    pending_effect,
};
use crate::game::artifacts::instruction::{BoundedHandCastLimit, BoundedHandCastOrigin};
use crate::game::artifacts::instruction_path::InstructionPath;
use crate::game::artifacts::{CardDefinition, CardType, Catalog};
use crate::game::events::{self, ZoneProposal};
use crate::game::layers;
use crate::game::scheduler::StackEntry;
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};
use serde::{Deserialize, Serialize};

pub(crate) const BOUNDED_HAND_CAST_SLOT: &str = "bounded_hand_cast";
pub(crate) const BOUNDED_HAND_CAST_OPTION_DECLINE: &str = "decline";

#[derive(Clone, Copy, Debug, Default, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum BoundedHandCastPhase {
    #[default]
    ChooseSpell,
    ChooseLand,
}

/// Serialized continuation state for `PendingInstruction::BoundedHandCast`.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct BoundedHandCastRequest {
    pub(crate) actor: SeatId,
    pub(crate) path: InstructionPath,
    pub(crate) origin: BoundedHandCastOrigin,
    #[serde(default)]
    pub(crate) phase: BoundedHandCastPhase,
    pub(crate) candidates: Vec<ObjectRef>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) mana_value_max: Option<u32>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub(crate) types_any: Vec<CardType>,
    #[serde(default)]
    pub(crate) exclude_land: bool,
    #[serde(default)]
    pub(crate) or_put_land_onto_battlefield: bool,
    pub(crate) issued_turn: u64,
}

impl BoundedHandCastRequest {
    pub(crate) fn actor(&self) -> SeatId {
        self.actor
    }

    pub(crate) fn path(&self) -> &InstructionPath {
        &self.path
    }

    fn expected_zone(&self) -> Zone {
        match self.phase {
            BoundedHandCastPhase::ChooseSpell => match self.origin {
                BoundedHandCastOrigin::ControllerHand => Zone::Hand,
                BoundedHandCastOrigin::ControllerCommandCommander => Zone::Command,
            },
            BoundedHandCastPhase::ChooseLand => Zone::Hand,
        }
    }

    pub(crate) fn choice_slot(&self) -> ChoiceSlot {
        let mut options = Vec::with_capacity(self.candidates.len() + 1);
        for &object in &self.candidates {
            options.push(ChoiceValue::Target {
                target: Target::Object { object },
            });
        }
        options.push(ChoiceValue::Option {
            id: BOUNDED_HAND_CAST_OPTION_DECLINE.into(),
        });
        ChoiceSlot {
            id: BOUNDED_HAND_CAST_SLOT.into(),
            min: 1,
            max: 1,
            options,
        }
    }

    pub(crate) fn validate_authored(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        self.validate(state, entry)?;
        let crate::game::artifacts::Operation::BoundedHandCast {
            origin,
            limit,
            types_any,
            exclude_land,
            or_put_land_onto_battlefield,
        } = super::path::operation_at(catalog, entry, &self.path)?
        else {
            return Err(invalid_state("bounded cast path names another operation"));
        };
        if self.origin != *origin {
            return Err(invalid_state("bounded cast origin changed"));
        }
        let candidates = match self.phase {
            BoundedHandCastPhase::ChooseSpell => {
                let maximum = eval_limit(state, catalog, entry, limit)?;
                if self.mana_value_max != maximum
                    || self.types_any != *types_any
                    || self.exclude_land != *exclude_land
                    || self.or_put_land_onto_battlefield != *or_put_land_onto_battlefield
                {
                    return Err(invalid_state("bounded cast restrictions changed"));
                }
                eligible_spell_candidates(
                    state, catalog, self.actor, *origin, types_any, *exclude_land, maximum,
                )
            }
            BoundedHandCastPhase::ChooseLand => {
                if !*or_put_land_onto_battlefield
                    || self.mana_value_max.is_some()
                    || !self.types_any.is_empty()
                    || self.exclude_land
                    || self.or_put_land_onto_battlefield
                {
                    return Err(invalid_state("invalid bounded cast land followup"));
                }
                hand_land_candidates(state, catalog, self.actor)
            }
        };
        if self.candidates != candidates {
            return Err(invalid_state("bounded cast candidates changed"));
        }
        Ok(())
    }

    pub(crate) fn validate(&self, state: &State, entry: &StackEntry) -> Result<(), Error> {
        if self.actor != entry.object.controller {
            return Err(invalid_state(
                "bounded_hand_cast continuation belongs to a different controller",
            ));
        }
        if self.issued_turn == 0 || state.turn_sequence() != self.issued_turn {
            return Err(invalid_state(
                "bounded_hand_cast continuation escaped its issuing turn",
            ));
        }
        if !state.player(self.actor).is_ok_and(|player| player.in_game) {
            return Err(invalid_state(
                "bounded_hand_cast actor is no longer in the game",
            ));
        }
        if self.candidates.is_empty() {
            return Err(invalid_state(
                "bounded_hand_cast continuation has no eligible candidates",
            ));
        }
        let expected_zone = self.expected_zone();
        for &candidate in &self.candidates {
            let card = state.object(candidate).map_err(|_| {
                invalid_state("bounded_hand_cast candidate is missing from state")
            })?;
            if card.zone != expected_zone || card.owner != self.actor || card.face_down {
                return Err(invalid_state(
                    "bounded_hand_cast candidate is no longer face up in its expected zone",
                ));
            }
            if self.phase == BoundedHandCastPhase::ChooseSpell
                && self.origin == BoundedHandCastOrigin::ControllerCommandCommander
                && card.commander.is_none()
            {
                return Err(invalid_state(
                    "bounded_hand_cast command-zone candidate is no longer a commander",
                ));
            }
        }
        Ok(())
    }
}

/// Printed mana value of a card in hand or command zone (CR 202.3a / CR 709.4b split sum).
pub(crate) fn card_mana_value(card: &CardDefinition) -> u32 {
    layers::printed_mana_value_for_face(card, crate::game::state::FaceState::Front, Zone::Hand)
}

fn source_counter_count(state: &State, entry: &StackEntry, counter: &str) -> u32 {
    let Some(source) = entry.object.source else {
        return 0;
    };
    if let Ok(card) = state.object(source)
        && card.zone == Zone::Battlefield
        && !card.phased_out
    {
        return state.counter_count(source, counter).unwrap_or(0);
    }
    if let Some(counters_before) =
        events::departure(state, source).and_then(|receipt| receipt.counters_before())
    {
        return counters_before.get(counter).copied().unwrap_or(0);
    }
    state
        .object_lki(source)
        .ok()
        .and_then(|lki| lki.counters.get(counter).copied())
        .unwrap_or(0)
}

fn eval_limit(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    limit: &BoundedHandCastLimit,
) -> Result<Option<u32>, Error> {
    match limit {
        BoundedHandCastLimit::None => Ok(None),
        BoundedHandCastLimit::Amount(expr) => {
            Ok(Some(amounts::magnitude(state, catalog, entry, expr)?))
        }
        BoundedHandCastLimit::SourceCounter { counter } => {
            Ok(Some(source_counter_count(state, entry, counter)))
        }
        BoundedHandCastLimit::CommittedCastManaValue => {
            Ok(Some(amounts::committed_cast_mana_value(state, entry)?))
        }
    }
}

fn spell_card_matches(
    card_def: &CardDefinition,
    types_any: &[CardType],
    exclude_land: bool,
    mana_value_max: Option<u32>,
) -> bool {
    if exclude_land && card_def.has_type(CardType::Land) {
        return false;
    }
    if !types_any.is_empty() && !types_any.iter().any(|&ty| card_def.has_type(ty)) {
        return false;
    }
    if let Some(max_mv) = mana_value_max
        && card_mana_value(card_def) > max_mv
    {
        return false;
    }
    true
}

fn card_is_eligible_spell(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    origin: BoundedHandCastOrigin,
    object: ObjectRef,
    types_any: &[CardType],
    exclude_land: bool,
    mana_value_max: Option<u32>,
) -> bool {
    let Ok(card) = state.object(object) else {
        return false;
    };
    let expected_zone = match origin {
        BoundedHandCastOrigin::ControllerHand => Zone::Hand,
        BoundedHandCastOrigin::ControllerCommandCommander => Zone::Command,
    };
    if card.zone != expected_zone || card.owner != actor || card.face_down {
        return false;
    }
    if origin == BoundedHandCastOrigin::ControllerCommandCommander && card.commander.is_none() {
        return false;
    }
    let Some(card_def) = catalog.card(&card.definition) else {
        return false;
    };
    spell_card_matches(card_def, types_any, exclude_land, mana_value_max)
}

fn eligible_spell_candidates(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    origin: BoundedHandCastOrigin,
    types_any: &[CardType],
    exclude_land: bool,
    mana_value_max: Option<u32>,
) -> Vec<ObjectRef> {
    let zone = match origin {
        BoundedHandCastOrigin::ControllerHand => Zone::Hand,
        BoundedHandCastOrigin::ControllerCommandCommander => Zone::Command,
    };
    let mut candidates = Vec::new();
    for &object_id in state.objects_in(actor, zone) {
        let Some(card) = state.card(object_id) else {
            continue;
        };
        let object = card.reference();
        if card_is_eligible_spell(
            state,
            catalog,
            actor,
            origin,
            object,
            types_any,
            exclude_land,
            mana_value_max,
        ) {
            candidates.push(object);
        }
    }
    candidates
}

fn hand_land_candidates(state: &State, catalog: &Catalog, actor: SeatId) -> Vec<ObjectRef> {
    let mut lands = Vec::new();
    for &object_id in state.objects_in(actor, Zone::Hand) {
        let Some(card) = state.card(object_id) else {
            continue;
        };
        if card.owner != actor || card.face_down {
            continue;
        }
        let Some(card_def) = catalog.card(&card.definition) else {
            continue;
        };
        if card_def.has_type(CardType::Land) {
            lands.push(card.reference());
        }
    }
    lands
}

fn decode_choice(candidates: &[ObjectRef], selection: &Selection) -> Result<Option<ObjectRef>, Error> {
    let invalid = |detail: &'static str| Error::new(ErrorCode::InvalidSelection, detail);
    if selection.choices.len() != 1 {
        return Err(invalid(
            "bounded_hand_cast selection must contain exactly one slot",
        ));
    }
    let choice = &selection.choices[0];
    if choice.slot != BOUNDED_HAND_CAST_SLOT || choice.values.len() != 1 {
        return Err(invalid(
            "bounded_hand_cast selection must supply exactly one choice value",
        ));
    }
    match &choice.values[0] {
        ChoiceValue::Option { id } if id == BOUNDED_HAND_CAST_OPTION_DECLINE => Ok(None),
        ChoiceValue::Target {
            target: Target::Object { object },
        } if candidates.contains(object) => Ok(Some(*object)),
        _ => Err(invalid(
            "bounded_hand_cast selection does not match an offered card or decline",
        )),
    }
}

fn offer_land_followup(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    actor: SeatId,
    origin: BoundedHandCastOrigin,
    issued_turn: u64,
    path: &InstructionPath,
) -> EffectProgress {
    let lands = hand_land_candidates(state, catalog, actor);
    if lands.is_empty() {
        return completed(false);
    }
    pending_effect(
        entry,
        PendingInstruction::BoundedHandCast {
            request: BoundedHandCastRequest {
                actor,
                path: path.clone(),
                origin,
                phase: BoundedHandCastPhase::ChooseLand,
                candidates: lands,
                mana_value_max: None,
                types_any: Vec::new(),
                exclude_land: false,
                or_put_land_onto_battlefield: false,
                issued_turn,
            },
        },
    )
}

/// Execute `Operation::BoundedHandCast`.
#[allow(clippy::too_many_arguments)]
pub(crate) fn execute_bounded_hand_cast(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    origin: BoundedHandCastOrigin,
    limit: &BoundedHandCastLimit,
    types_any: &[CardType],
    exclude_land: bool,
    or_put_land_onto_battlefield: bool,
    path: &InstructionPath,
) -> Result<EffectProgress, Error> {
    let actor = entry.object.controller;
    if !state.player(actor).is_ok_and(|player| player.in_game) {
        return Ok(completed(false));
    }
    let issued_turn = state.turn_sequence();
    if issued_turn == 0 {
        return Err(invalid_state(
            "bounded_hand_cast requires an active turn",
        ));
    }
    let mana_value_max = eval_limit(state, catalog, entry, limit)?;
    let candidates = eligible_spell_candidates(
        state,
        catalog,
        actor,
        origin,
        types_any,
        exclude_land,
        mana_value_max,
    );
    if candidates.is_empty() {
        if or_put_land_onto_battlefield {
            return Ok(offer_land_followup(
                state,
                catalog,
                entry,
                actor,
                origin,
                issued_turn,
                path,
            ));
        }
        return Ok(completed(false));
    }
    Ok(pending_effect(
        entry,
        PendingInstruction::BoundedHandCast {
            request: BoundedHandCastRequest {
                actor,
                path: path.clone(),
                origin,
                phase: BoundedHandCastPhase::ChooseSpell,
                candidates,
                mana_value_max,
                types_any: types_any.to_vec(),
                exclude_land,
                or_put_land_onto_battlefield,
                issued_turn,
            },
        },
    ))
}

/// Resume a suspended `PendingInstruction::BoundedHandCast` choice.
pub(crate) fn resume_bounded_hand_cast(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    request: BoundedHandCastRequest,
    selection: &Selection,
) -> Result<EffectProgress, Error> {
    request.validate(state, entry)?;
    let chosen = decode_choice(&request.candidates, selection)?;
    match request.phase {
        BoundedHandCastPhase::ChooseSpell => {
            let Some(object) = chosen else {
                if request.or_put_land_onto_battlefield {
                    return Ok(offer_land_followup(
                        state,
                        catalog,
                        entry,
                        request.actor,
                        request.origin,
                        request.issued_turn,
                        &request.path,
                    ));
                }
                return Ok(completed(false));
            };
            if !card_is_eligible_spell(
                state,
                catalog,
                request.actor,
                request.origin,
                object,
                &request.types_any,
                request.exclude_land,
                request.mana_value_max,
            ) {
                return Ok(completed(false));
            }
            let origin_zone = match request.origin {
                BoundedHandCastOrigin::ControllerHand => Zone::Hand,
                BoundedHandCastOrigin::ControllerCommandCommander => Zone::Command,
            };
            state
                .grant_resolution_free_cast(request.actor, object, origin_zone)
                .map_err(|error| effect_error(entry, error))?;
            Ok(completed(true))
        }
        BoundedHandCastPhase::ChooseLand => {
            let Some(land) = chosen else {
                return Ok(completed(false));
            };
            let card = state
                .object(land)
                .map_err(|error| effect_error(entry, error))?;
            let is_valid_land = card.zone == Zone::Hand
                && card.owner == request.actor
                && !card.face_down
                && catalog
                    .card(&card.definition)
                    .is_some_and(|def| def.has_type(CardType::Land));
            if !is_valid_land {
                return Ok(completed(false));
            }
            let proposal = ZoneProposal::for_object(
                state,
                land,
                Zone::Battlefield,
                Some(request.actor),
            )
            .map_err(|error| effect_error(entry, error))?;
            events::move_zone(state, catalog, proposal)
                .map_err(|error| effect_error(entry, error))?;
            Ok(completed(true))
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::cost::{CostDeclaration, CostSpec, PaidCostReceipt};
    use crate::game::artifacts::quantity::{AmountExpr, BoundAmountRef};
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, ActivationAccess, ActivationCost, ActivationRequirements,
        ActivationResult, ActivationSpec, ActivationTiming, CardLayout, CardProvenance, ManaColor, ManaCost,
        ManaOutput, Operation, fixture_catalog_v6,
    };
    use crate::game::effects::InstructionOutcome;
    use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, StackId};
    use crate::game::wire::ChoiceInput;

    const CASTER: SeatId = SeatId(0);
    const OPPONENT: SeatId = SeatId(1);
    const SOURCE_ID: &str = "50000000-0000-0000-0000-000000000001";
    const INSTANT_MV2_ID: &str = "50000000-0000-0000-0000-000000000002";
    const SORCERY_MV3_ID: &str = "50000000-0000-0000-0000-000000000003";
    const SORCERY_MV4_ID: &str = "50000000-0000-0000-0000-000000000004";
    const CREATURE_MV2_ID: &str = "50000000-0000-0000-0000-000000000005";
    const ARTIFACT_MV2_ID: &str = "50000000-0000-0000-0000-000000000006";
    const COMMANDER_MV6_ID: &str = "50000000-0000-0000-0000-000000000007";
    const LAND_ID: &str = "50000000-0000-0000-0000-000000000008";

    fn mana(generic: u16, red: u16) -> ManaCost {
        ManaCost {
            generic,
            colored: [0, 0, 0, red, 0, 0],
        }
    }

    fn card_def(
        id: &str,
        types: Vec<CardType>,
        mana_cost: Option<ManaCost>,
        costs: Option<CostSpec>,
    ) -> CardDefinition {
        let pin = "3".repeat(64);
        let is_creature = types.contains(&CardType::Creature);
        let is_land = types.contains(&CardType::Land);
        let is_instant_or_sorcery =
            types.contains(&CardType::Instant) || types.contains(&CardType::Sorcery);
        let abilities = if is_land {
            vec![AbilityDefinition {
                id: format!("{id}:mana:0"),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Priority,
                        cost: ActivationCost {
                            mana: ManaCost {
                                generic: 0,
                                colored: [0; 6],
                            },
                            tap_source: true,
                            untap_source: false,
                            sacrifice_source: false,
                            exile_source: false,
                            discard_source: false,
                            life_payment: 0,
                            energy_payment: 0,
                            loyalty_delta: None,
                            crew_power: None,
                            selected_cost: None,
                            station: None,
                        },
                        result: ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1])),
                        spend_restriction: None,
                        requirements: ActivationRequirements::default(),
                    },
                },
                targets: vec![],
                instructions: vec![],
                costs: None,
                modes: vec![],
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: vec![],
            }]
        } else {
            vec![AbilityDefinition {
                id: format!("{id}:spell"),
                kind: AbilityKind::Spell,
                targets: vec![],
                instructions: if is_instant_or_sorcery {
                    vec![Operation::GainLife { amount: 1 }]
                } else {
                    vec![]
                },
                costs,
                modes: vec![],
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: vec![],
            }]
        };
        CardDefinition {
            layout: CardLayout::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: id.into(),
            card_types: types,
            legendary: id == COMMANDER_MV6_ID,
            basic: false,
            token: false,
            subtypes: vec![],
            power: is_creature.then_some(2),
            toughness: is_creature.then_some(2),
            keywords: vec![],
            colors: if is_land {
                vec![]
            } else {
                vec![ManaColor::Red]
            },
            color_identity: if is_land {
                vec![]
            } else {
                vec![ManaColor::Red]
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

    #[test]
    fn resolving_cast_cannot_be_admitted_as_a_turn_long_permission() {
        for origin in [
            BoundedHandCastOrigin::ControllerHand,
            BoundedHandCastOrigin::ControllerCommandCommander,
        ] {
            let operation = Operation::BoundedHandCast {
                origin,
                limit: BoundedHandCastLimit::None,
                types_any: Vec::new(),
                exclude_land: true,
                or_put_land_onto_battlefield: false,
            };
            let error = operation.validate().expect_err("requires a child cast during resolution");
            assert!(error.to_string().contains("resolving child-cast continuation"));
        }
    }

    fn test_catalog() -> Catalog {
        fixture_catalog_v6(vec![
            card_def(
                SOURCE_ID,
                vec![CardType::Sorcery],
                Some(mana(0, 2)),
                Some(CostSpec {
                    x_units: 1,
                    ..CostSpec::default()
                }),
            ),
            card_def(INSTANT_MV2_ID, vec![CardType::Instant], Some(mana(1, 1)), None),
            card_def(SORCERY_MV3_ID, vec![CardType::Sorcery], Some(mana(2, 1)), None),
            card_def(SORCERY_MV4_ID, vec![CardType::Sorcery], Some(mana(3, 1)), None),
            card_def(CREATURE_MV2_ID, vec![CardType::Creature], Some(mana(1, 1)), None),
            card_def(ARTIFACT_MV2_ID, vec![CardType::Artifact], Some(mana(2, 0)), None),
            card_def(COMMANDER_MV6_ID, vec![CardType::Creature], Some(mana(5, 1)), None),
            card_def(LAND_ID, vec![CardType::Land], None, None),
        ])
        .unwrap()
    }

    fn fixture_card(def: &str, owner: SeatId, zone: Zone, commander: bool) -> FixtureCard {
        FixtureCard {
            definition: def.into(),
            owner,
            controller: owner,
            zone,
            tapped: false,
            commander,
        }
    }

    /// Build a state keeping `Zone::Stack` strictly out of `Fixture`:
    /// the resolving source spell starts in `Zone::Hand` and is moved to `Zone::Stack`.
    fn test_state(
        catalog: &Catalog,
        mut cards: Vec<FixtureCard>,
        announced_x: Option<u32>,
    ) -> (State, StackEntry) {
        cards.insert(0, fixture_card(SOURCE_ID, CASTER, Zone::Hand, false));
        let mut state = State::from_fixture(
            catalog,
            Fixture {
                game_id: "bounded-hand-cast-test".into(),
                seed: 19,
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

        let source_hand_id = state.objects_in(CASTER, Zone::Hand)[0];
        let source_hand_ref = state.card(source_hand_id).unwrap().reference();
        let stack_source = state
            .move_object(source_hand_ref, Zone::Stack, Some(CASTER))
            .unwrap();
        let paid_cost = announced_x.map(|x| PaidCostReceipt {
            payer: CASTER,
            announced_source: source_hand_ref,
            ability: format!("{SOURCE_ID}:spell"),
            declaration: CostDeclaration {
                announced_x: Some(x),
                ..CostDeclaration::default()
            },
            mana_spent: [0, 0, 0, 2, 0, x],
            spent_sources: Vec::new(),
            default_destination: None,
            intrinsic_counter_prohibition: false,
            objects: Vec::new(),
            source_damage: None,
            source_payment: None,
            counter: None,
            activation_price: None,
            granted_play: None,
        });
        let entry = StackEntry {
            id: StackId(1),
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
                controller: CASTER,
                kind: StackKind::Spell,
                source: Some(stack_source),
                program: ProgramRef {
                    card: SOURCE_ID.into(),
                    ability: Some(format!("{SOURCE_ID}:spell")),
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

    fn obj_reply(object: ObjectRef) -> Selection {
        Selection {
            choices: vec![ChoiceInput {
                slot: BOUNDED_HAND_CAST_SLOT.into(),
                values: vec![ChoiceValue::Target {
                    target: Target::Object { object },
                }],
            }],
        }
    }

    fn decline_reply() -> Selection {
        Selection {
            choices: vec![ChoiceInput {
                slot: BOUNDED_HAND_CAST_SLOT.into(),
                values: vec![ChoiceValue::Option {
                    id: BOUNDED_HAND_CAST_OPTION_DECLINE.into(),
                }],
            }],
        }
    }

    #[test]
    fn fixed_mv_limit_offers_up_to_n_rejects_over_n_and_grants_free_hand_cast() {
        let catalog = test_catalog();
        let (mut state, entry) = test_state(
            &catalog,
            vec![
                fixture_card(SORCERY_MV3_ID, CASTER, Zone::Hand, false),
                fixture_card(SORCERY_MV4_ID, CASTER, Zone::Hand, false),
                fixture_card(LAND_ID, CASTER, Zone::Hand, false),
            ],
            None,
        );
        let hand_ids = state.objects_in(CASTER, Zone::Hand);
        let mv3 = state.card(hand_ids[0]).unwrap().reference();
        let mv4 = state.card(hand_ids[1]).unwrap().reference();
        let path = InstructionPath::flat(0).unwrap();

        let EffectProgress::Pending(decision) = execute_bounded_hand_cast(
            &mut state,
            &catalog,
            &entry,
            BoundedHandCastOrigin::ControllerHand,
            &BoundedHandCastLimit::Amount(AmountExpr::Fixed(3)),
            &[],
            true,
            false,
            &path,
        )
        .unwrap() else {
            panic!("expected pending bounded_hand_cast choice");
        };
        let PendingInstruction::BoundedHandCast { request } = decision.continuation.pending else {
            panic!("expected PendingInstruction::BoundedHandCast");
        };
        assert_eq!(request.candidates, vec![mv3]);

        // Forged MV > N selection is strictly rejected.
        let err = resume_bounded_hand_cast(
            &mut state,
            &catalog,
            &entry,
            request.clone(),
            &obj_reply(mv4),
        )
        .unwrap_err();
        assert_eq!(err.code, ErrorCode::InvalidSelection);
        assert!(state.resolution_free_cast(CASTER, mv4).is_none());

        // Choosing MV == 3 grants a turn-scoped hand free cast permission.
        let resumed = resume_bounded_hand_cast(
            &mut state,
            &catalog,
            &entry,
            request,
            &obj_reply(mv3),
        )
        .unwrap();
        assert!(matches!(
            resumed,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        let grant = state
            .resolution_free_cast(CASTER, mv3)
            .expect("expected resolution free cast grant");
        assert_eq!(grant.origin, Zone::Hand);
        assert_eq!(grant.actor, CASTER);
    }

    #[test]
    fn decline_path_grants_no_permission() {
        let catalog = test_catalog();
        let (mut state, entry) = test_state(
            &catalog,
            vec![fixture_card(INSTANT_MV2_ID, CASTER, Zone::Hand, false)],
            None,
        );
        let mv2 = state
            .card(state.objects_in(CASTER, Zone::Hand)[0])
            .unwrap()
            .reference();
        let path = InstructionPath::flat(0).unwrap();

        let EffectProgress::Pending(decision) = execute_bounded_hand_cast(
            &mut state,
            &catalog,
            &entry,
            BoundedHandCastOrigin::ControllerHand,
            &BoundedHandCastLimit::Amount(AmountExpr::Fixed(3)),
            &[],
            true,
            false,
            &path,
        )
        .unwrap() else {
            panic!("expected pending choice");
        };
        let PendingInstruction::BoundedHandCast { request } = decision.continuation.pending else {
            panic!("expected PendingInstruction::BoundedHandCast");
        };
        let resumed = resume_bounded_hand_cast(
            &mut state,
            &catalog,
            &entry,
            request,
            &decline_reply(),
        )
        .unwrap();
        assert!(matches!(
            resumed,
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));
        assert!(state.resolution_free_cast(CASTER, mv2).is_none());
    }

    #[test]
    fn instant_or_sorcery_filter_excludes_creatures() {
        let catalog = test_catalog();
        let (mut state, entry) = test_state(
            &catalog,
            vec![
                fixture_card(CREATURE_MV2_ID, CASTER, Zone::Hand, false),
                fixture_card(INSTANT_MV2_ID, CASTER, Zone::Hand, false),
            ],
            None,
        );
        let inst = state
            .card(state.objects_in(CASTER, Zone::Hand)[1])
            .unwrap()
            .reference();
        let path = InstructionPath::flat(0).unwrap();

        let EffectProgress::Pending(decision) = execute_bounded_hand_cast(
            &mut state,
            &catalog,
            &entry,
            BoundedHandCastOrigin::ControllerHand,
            &BoundedHandCastLimit::Amount(AmountExpr::Fixed(4)),
            &[CardType::Instant, CardType::Sorcery],
            true,
            false,
            &path,
        )
        .unwrap() else {
            panic!("expected pending choice");
        };
        let PendingInstruction::BoundedHandCast { request } = decision.continuation.pending else {
            panic!("expected PendingInstruction::BoundedHandCast");
        };
        assert_eq!(request.candidates, vec![inst]);
    }

    #[test]
    fn announced_x_limit_tracks_declared_x_and_rejects_higher_mv() {
        let catalog = test_catalog();
        let (mut state, entry) = test_state(
            &catalog,
            vec![
                fixture_card(INSTANT_MV2_ID, CASTER, Zone::Hand, false),
                fixture_card(SORCERY_MV3_ID, CASTER, Zone::Hand, false),
            ],
            Some(2),
        );
        let hand_ids = state.objects_in(CASTER, Zone::Hand);
        let mv2 = state.card(hand_ids[0]).unwrap().reference();
        let path = InstructionPath::flat(0).unwrap();

        let EffectProgress::Pending(decision) = execute_bounded_hand_cast(
            &mut state,
            &catalog,
            &entry,
            BoundedHandCastOrigin::ControllerHand,
            &BoundedHandCastLimit::Amount(AmountExpr::Captured(BoundAmountRef::AnnouncedX)),
            &[],
            true,
            false,
            &path,
        )
        .unwrap() else {
            panic!("expected pending choice");
        };
        let PendingInstruction::BoundedHandCast { request } = decision.continuation.pending else {
            panic!("expected PendingInstruction::BoundedHandCast");
        };
        assert_eq!(request.candidates, vec![mv2]);
        assert_eq!(request.mana_value_max, Some(2));
    }

    #[test]
    fn command_zone_commander_offers_only_owned_commander() {
        let catalog = test_catalog();
        let (mut state, entry) = test_state(
            &catalog,
            vec![
                fixture_card(COMMANDER_MV6_ID, CASTER, Zone::Command, true),
                fixture_card(INSTANT_MV2_ID, CASTER, Zone::Hand, false),
                fixture_card(COMMANDER_MV6_ID, OPPONENT, Zone::Command, true),
            ],
            None,
        );
        let cmdr = state
            .card(state.objects_in(CASTER, Zone::Command)[0])
            .unwrap()
            .reference();
        let path = InstructionPath::flat(0).unwrap();

        let EffectProgress::Pending(decision) = execute_bounded_hand_cast(
            &mut state,
            &catalog,
            &entry,
            BoundedHandCastOrigin::ControllerCommandCommander,
            &BoundedHandCastLimit::None,
            &[],
            true,
            false,
            &path,
        )
        .unwrap() else {
            panic!("expected pending choice");
        };
        let PendingInstruction::BoundedHandCast { request } = decision.continuation.pending else {
            panic!("expected PendingInstruction::BoundedHandCast");
        };
        assert_eq!(request.candidates, vec![cmdr]);
        resume_bounded_hand_cast(&mut state, &catalog, &entry, request, &obj_reply(cmdr)).unwrap();
        let grant = state
            .resolution_free_cast(CASTER, cmdr)
            .expect("expected commander resolution free cast grant");
        assert_eq!(grant.origin, Zone::Command);
    }

    #[test]
    fn source_counter_limit_and_land_followup_work() {
        let catalog = test_catalog();
        let (mut state, mut entry) = test_state(
            &catalog,
            vec![
                fixture_card(ARTIFACT_MV2_ID, CASTER, Zone::Hand, false),
                fixture_card(INSTANT_MV2_ID, CASTER, Zone::Hand, false),
                fixture_card(LAND_ID, CASTER, Zone::Hand, false),
            ],
            None,
        );
        let bf_src = state
            .insert_card(
                fixture_card(CREATURE_MV2_ID, CASTER, Zone::Battlefield, false),
                crate::game::state::ObjectKind::Card,
            )
            .unwrap();
        state
            .object_mut(bf_src)
            .unwrap()
            .counters
            .insert("ingenuity".into(), 1);
        entry.object.kind = StackKind::ActivatedAbility;
        entry.object.source = Some(bf_src);
        let hand_ids = state.objects_in(CASTER, Zone::Hand);
        let art = state.card(hand_ids[0]).unwrap().reference();
        let land = state.card(hand_ids[2]).unwrap().reference();
        let path = InstructionPath::flat(0).unwrap();

        // With 1 ingenuity counter, MV 2 artifact is not eligible.
        let none_ready = execute_bounded_hand_cast(
            &mut state,
            &catalog,
            &entry,
            BoundedHandCastOrigin::ControllerHand,
            &BoundedHandCastLimit::SourceCounter {
                counter: "ingenuity".into(),
            },
            &[CardType::Artifact],
            true,
            false,
            &path,
        )
        .unwrap();
        assert!(matches!(
            none_ready,
            EffectProgress::Complete(InstructionOutcome::Skipped)
        ));

        // With 2 ingenuity counters, MV 2 artifact is offered; declining with land followup offers land.
        state
            .object_mut(bf_src)
            .unwrap()
            .counters
            .insert("ingenuity".into(), 2);
        let EffectProgress::Pending(decision) = execute_bounded_hand_cast(
            &mut state,
            &catalog,
            &entry,
            BoundedHandCastOrigin::ControllerHand,
            &BoundedHandCastLimit::SourceCounter {
                counter: "ingenuity".into(),
            },
            &[CardType::Artifact],
            true,
            true,
            &path,
        )
        .unwrap() else {
            panic!("expected pending spell choice");
        };
        let PendingInstruction::BoundedHandCast { request } = decision.continuation.pending else {
            panic!("expected PendingInstruction::BoundedHandCast");
        };
        assert_eq!(request.candidates, vec![art]);

        let EffectProgress::Pending(land_dec) = resume_bounded_hand_cast(
            &mut state,
            &catalog,
            &entry,
            request,
            &decline_reply(),
        )
        .unwrap() else {
            panic!("expected pending land choice after declining spell");
        };
        let PendingInstruction::BoundedHandCast { request: land_req } =
            land_dec.continuation.pending
        else {
            panic!("expected ChooseLand pending instruction");
        };
        assert_eq!(land_req.phase, BoundedHandCastPhase::ChooseLand);
        assert_eq!(land_req.candidates, vec![land]);
        let done = resume_bounded_hand_cast(
            &mut state,
            &catalog,
            &entry,
            land_req,
            &obj_reply(land),
        )
        .unwrap();
        assert!(matches!(
            done,
            EffectProgress::Complete(InstructionOutcome::Applied)
        ));
        assert_eq!(state.card(land.id).unwrap().zone, Zone::Battlefield);
    }
}
