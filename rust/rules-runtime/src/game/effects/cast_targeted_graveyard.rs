//! Targeted and resolution-chosen graveyard spell casting (CR 608.2g / CR 614.1a).
//!
//! Resolves `Operation::CastTargetedGraveyardSpell`:
//! - Revalidates targeted graveyard cards (CR 608.2b) against owner relation,
//!   card types, optional subtype, and optional mana-value ceiling, OR gathers
//!   eligible face-up graveyard cards for untargeted resolution choices
//!   (e.g., Sword of Once and Future after `surveil 2`).
//! - For `GraveyardSpellPayment::FirstSpellThisTurnPaid` (Conduit of Worlds),
//!   verifies via `events::journal` that the controller has not cast a spell
//!   this turn before offering the optional cast.
//! - Suspends with `PendingInstruction::CastTargetedGraveyard` so the controller
//!   may accept or decline ("you may cast/play...").
//! - On accept, records a turn-scoped `ResolutionGraveyardCast` permission via
//!   `State::grant_resolution_graveyard_cast` capturing:
//!   - `without_mana_cost` (free cast vs paid cast)
//!   - `any_mana_type` (Quistis Trepe: mana of any type may be spent)
//!   - `exile_on_stack_departure` (optional exile-instead-of-graveyard replacement;
//!     for `NonpermanentSpellToGraveyard`, only instant/sorcery spells are marked)
//!   - `lock_further_spells_this_turn` (Conduit of Worlds: locks additional casts
//!     only when the spell is actually cast and the grant is consumed)
//!   - `allow_land_play` (Horde of Notions: allows playing an Elemental land)
//! - On decline, grants nothing and engages no restriction.

use super::{
    EffectProgress, PendingInstruction, completed, effect_error, invalid_state, pending_effect,
};
use crate::game::artifacts::instruction::{
    GraveyardSpellExile, GraveyardSpellOwner, GraveyardSpellPayment, GraveyardSpellSource,
};
use crate::game::artifacts::instruction_path::InstructionPath;
use crate::game::artifacts::{CardDefinition, CardLayout, CardType, Catalog};
use crate::game::events::{self, EventKind};
use crate::game::layers;
use crate::game::scheduler::{self, SchedulerEvent, StackEntry};
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};
use serde::{Deserialize, Serialize};

pub(crate) const GRAVEYARD_CAST_SLOT: &str = "cast_targeted_graveyard";
pub(crate) const GRAVEYARD_CAST_OPTION_CAST: &str = "cast";
pub(crate) const GRAVEYARD_CAST_OPTION_DECLINE: &str = "decline";

/// Serialized continuation state for `PendingInstruction::CastTargetedGraveyard`.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct CastTargetedGraveyardRequest {
    pub(crate) actor: SeatId,
    pub(crate) path: InstructionPath,
    /// Single targeted card (`Some`) or untargeted candidate roster (`None`).
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) target: Option<ObjectRef>,
    /// Offered face-up graveyard candidates when `target` is `None`.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub(crate) candidates: Vec<ObjectRef>,
    pub(crate) owner: GraveyardSpellOwner,
    pub(crate) payment: GraveyardSpellPayment,
    pub(crate) exile_on_graveyard: GraveyardSpellExile,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) mana_value_max: Option<u32>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub(crate) types_any: Vec<CardType>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(crate) subtype: Option<String>,
    #[serde(default)]
    pub(crate) allow_land_play: bool,
    pub(crate) issued_turn: u64,
}

impl CastTargetedGraveyardRequest {
    pub(crate) fn actor(&self) -> SeatId {
        self.actor
    }

    pub(crate) fn path(&self) -> &InstructionPath {
        &self.path
    }

    pub(crate) fn choice_slot(&self) -> ChoiceSlot {
        if self.target.is_some() {
            ChoiceSlot {
                id: GRAVEYARD_CAST_SLOT.into(),
                min: 1,
                max: 1,
                options: vec![
                    ChoiceValue::Option {
                        id: GRAVEYARD_CAST_OPTION_CAST.into(),
                    },
                    ChoiceValue::Option {
                        id: GRAVEYARD_CAST_OPTION_DECLINE.into(),
                    },
                ],
            }
        } else {
            let mut options = Vec::with_capacity(self.candidates.len() + 1);
            for &object in &self.candidates {
                options.push(ChoiceValue::Target {
                    target: Target::Object { object },
                });
            }
            options.push(ChoiceValue::Option {
                id: GRAVEYARD_CAST_OPTION_DECLINE.into(),
            });
            ChoiceSlot {
                id: GRAVEYARD_CAST_SLOT.into(),
                min: 1,
                max: 1,
                options,
            }
        }
    }

    pub(crate) fn validate(&self, state: &State, entry: &StackEntry) -> Result<(), Error> {
        if self.actor != entry.object.controller {
            return Err(invalid_state(
                "cast_targeted_graveyard continuation belongs to a different controller",
            ));
        }
        if self.issued_turn == 0 || state.turn_sequence() != self.issued_turn {
            return Err(invalid_state(
                "cast_targeted_graveyard continuation escaped its issuing turn",
            ));
        }
        if !state.player(self.actor).is_ok_and(|player| player.in_game) {
            return Err(invalid_state(
                "cast_targeted_graveyard actor is no longer in the game",
            ));
        }
        match self.target {
            Some(target) => {
                if !self.candidates.is_empty() {
                    return Err(invalid_state(
                        "targeted graveyard cast cannot also carry an untargeted roster",
                    ));
                }
                let card = state.object(target).map_err(|_| {
                    invalid_state("targeted graveyard cast object is missing from state")
                })?;
                if card.zone != Zone::Graveyard || card.face_down {
                    return Err(invalid_state(
                        "targeted graveyard cast object is no longer face up in a graveyard",
                    ));
                }
            }
            None => {
                if self.candidates.is_empty() {
                    return Err(invalid_state(
                        "untargeted graveyard cast continuation has no eligible candidates",
                    ));
                }
                for &candidate in &self.candidates {
                    let card = state.object(candidate).map_err(|_| {
                        invalid_state("graveyard cast candidate is missing from state")
                    })?;
                    if card.zone != Zone::Graveyard || card.face_down {
                        return Err(invalid_state(
                            "graveyard cast candidate is no longer face up in a graveyard",
                        ));
                    }
                }
            }
        }
        Ok(())
    }
}

/// True if `actor` has already cast at least one spell during the current turn,
/// matching `actions::cast_paths`'s `EventKind::SpellCast` journal scan.
pub(crate) fn has_cast_spell_this_turn(state: &State, actor: SeatId) -> bool {
    events::journal(state)
        .iter()
        .rev()
        .take_while(|event| {
            !matches!(
                event.kind,
                EventKind::Scheduler(SchedulerEvent::TurnBegan { .. })
            )
        })
        .any(|event| matches!(event.kind, EventKind::SpellCast { seat, .. } if seat == actor))
}

/// Printed mana value of a graveyard card (CR 202.3a / CR 709.4b split sum).
pub(crate) fn graveyard_card_mana_value(card: &CardDefinition) -> u32 {
    let front = layers::printed_mana_value(card);
    if card.layout == CardLayout::Split {
        let back = card
            .secondary_face
            .as_ref()
            .and_then(|face| face.mana_cost)
            .map_or(0, |cost| {
                u32::from(cost.generic) + cost.colored.into_iter().map(u32::from).sum::<u32>()
            });
        front.saturating_add(back)
    } else {
        front
    }
}

fn owner_matches(owner: GraveyardSpellOwner, actor: SeatId, card_owner: SeatId) -> bool {
    match owner {
        GraveyardSpellOwner::You => card_owner == actor,
        GraveyardSpellOwner::Opponent => card_owner != actor,
        GraveyardSpellOwner::Any => true,
    }
}

fn card_matches_filter(
    card_def: &CardDefinition,
    types_any: &[CardType],
    subtype: Option<&str>,
    mana_value_max: Option<u32>,
    allow_land_play: bool,
) -> bool {
    if !allow_land_play && card_def.has_type(CardType::Land) && card_def.card_types.len() == 1 {
        return false;
    }
    if !types_any.is_empty() && !types_any.iter().any(|&ty| card_def.has_type(ty)) {
        return false;
    }
    if let Some(required_subtype) = subtype {
        let matched = card_def
            .subtypes
            .iter()
            .any(|sub| sub.eq_ignore_ascii_case(required_subtype));
        if !matched {
            return false;
        }
    }
    if let Some(max_mv) = mana_value_max
        && graveyard_card_mana_value(card_def) > max_mv
    {
        return false;
    }
    true
}

fn card_is_eligible(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    object: ObjectRef,
    owner: GraveyardSpellOwner,
    types_any: &[CardType],
    subtype: Option<&str>,
    mana_value_max: Option<u32>,
    allow_land_play: bool,
) -> bool {
    let Ok(card) = state.object(object) else {
        return false;
    };
    if card.zone != Zone::Graveyard || card.face_down {
        return false;
    }
    if !owner_matches(owner, actor, card.owner) {
        return false;
    }
    let Some(card_def) = catalog.card(&card.definition) else {
        return false;
    };
    card_matches_filter(card_def, types_any, subtype, mana_value_max, allow_land_play)
}

fn should_exile_on_stack_departure(
    policy: GraveyardSpellExile,
    card_def: &CardDefinition,
) -> bool {
    match policy {
        GraveyardSpellExile::None => false,
        GraveyardSpellExile::SpellToGraveyard => true,
        GraveyardSpellExile::NonpermanentSpellToGraveyard => {
            card_def.has_type(CardType::Instant) || card_def.has_type(CardType::Sorcery)
        }
    }
}

/// Collect eligible face-up graveyard candidates matching `owner` and filters.
fn eligible_graveyard_candidates(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    owner: GraveyardSpellOwner,
    types_any: &[CardType],
    subtype: Option<&str>,
    mana_value_max: Option<u32>,
    allow_land_play: bool,
) -> Vec<ObjectRef> {
    let mut candidates = Vec::new();
    for player in state.players() {
        if !owner_matches(owner, actor, player.id) {
            continue;
        }
        for &object_id in state.objects_in(player.id, Zone::Graveyard) {
            let Some(card) = state.card(object_id) else {
                continue;
            };
            let object = card.reference();
            if card_is_eligible(
                state,
                catalog,
                actor,
                object,
                owner,
                types_any,
                subtype,
                mana_value_max,
                allow_land_play,
            ) {
                candidates.push(object);
            }
        }
    }
    candidates
}

/// Execute `Operation::CastTargetedGraveyardSpell`.
#[allow(clippy::too_many_arguments)]
pub(crate) fn execute_cast_targeted_graveyard(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    source: &GraveyardSpellSource,
    owner: GraveyardSpellOwner,
    payment: GraveyardSpellPayment,
    exile_on_graveyard: GraveyardSpellExile,
    mana_value_max: Option<u32>,
    types_any: &[CardType],
    subtype: Option<&str>,
    allow_land_play: bool,
    path: &InstructionPath,
) -> Result<EffectProgress, Error> {
    let actor = entry.object.controller;
    if !state.player(actor).is_ok_and(|player| player.in_game) {
        return Ok(completed(false));
    }
    if payment == GraveyardSpellPayment::FirstSpellThisTurnPaid
        && (has_cast_spell_this_turn(state, actor) || state.has_spell_cast_lock_this_turn(actor))
    {
        return Ok(completed(false));
    }
    let issued_turn = state.turn_sequence();
    if issued_turn == 0 {
        return Err(invalid_state(
            "cast_targeted_graveyard requires an active turn",
        ));
    }

    match source {
        GraveyardSpellSource::Target { slot } => {
            let Some(Target::Object { object }) = entry.object.targets.get(usize::from(*slot))
            else {
                return Ok(completed(false));
            };
            if !card_is_eligible(
                state,
                catalog,
                actor,
                *object,
                owner,
                types_any,
                subtype,
                mana_value_max,
                allow_land_play,
            ) {
                return Ok(completed(false));
            }
            Ok(pending_effect(
                entry,
                PendingInstruction::CastTargetedGraveyard {
                    request: CastTargetedGraveyardRequest {
                        actor,
                        path: path.clone(),
                        target: Some(*object),
                        candidates: Vec::new(),
                        owner,
                        payment,
                        exile_on_graveyard,
                        mana_value_max,
                        types_any: types_any.to_vec(),
                        subtype: subtype.map(str::to_string),
                        allow_land_play,
                        issued_turn,
                    },
                },
            ))
        }
        GraveyardSpellSource::ChooseFromGraveyard {
            types_any: choose_types,
            mana_value_max: choose_mv_max,
        } => {
            let effective_types = if choose_types.is_empty() {
                types_any
            } else {
                choose_types.as_slice()
            };
            let effective_mv_max = choose_mv_max.or(mana_value_max);
            let candidates = eligible_graveyard_candidates(
                state,
                catalog,
                actor,
                owner,
                effective_types,
                subtype,
                effective_mv_max,
                allow_land_play,
            );
            if candidates.is_empty() {
                return Ok(completed(false));
            }
            Ok(pending_effect(
                entry,
                PendingInstruction::CastTargetedGraveyard {
                    request: CastTargetedGraveyardRequest {
                        actor,
                        path: path.clone(),
                        target: None,
                        candidates,
                        owner,
                        payment,
                        exile_on_graveyard,
                        mana_value_max: effective_mv_max,
                        types_any: effective_types.to_vec(),
                        subtype: subtype.map(str::to_string),
                        allow_land_play,
                        issued_turn,
                    },
                },
            ))
        }
    }
}

fn decode_untargeted_choice(
    candidates: &[ObjectRef],
    selection: &Selection,
) -> Result<Option<ObjectRef>, Error> {
    let invalid = |detail: &'static str| Error::new(ErrorCode::InvalidSelection, detail);
    if selection.choices.len() != 1 {
        return Err(invalid(
            "graveyard cast selection must contain exactly one slot",
        ));
    }
    let choice = &selection.choices[0];
    if choice.slot != GRAVEYARD_CAST_SLOT || choice.values.len() != 1 {
        return Err(invalid(
            "graveyard cast selection must supply exactly one choice value",
        ));
    }
    match &choice.values[0] {
        ChoiceValue::Option { id } if id == GRAVEYARD_CAST_OPTION_DECLINE => Ok(None),
        ChoiceValue::Target {
            target: Target::Object { object },
        } if candidates.contains(object) => Ok(Some(*object)),
        _ => Err(invalid(
            "graveyard cast selection does not match an offered card or decline",
        )),
    }
}

/// Resume a suspended `PendingInstruction::CastTargetedGraveyard` choice.
pub(crate) fn resume_cast_targeted_graveyard(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    request: CastTargetedGraveyardRequest,
    selection: &Selection,
) -> Result<EffectProgress, Error> {
    request.validate(state, entry)?;
    let chosen = match request.target {
        Some(target) => {
            let cast_it = scheduler::replies::decode_binary_choice(
                selection,
                GRAVEYARD_CAST_SLOT,
                GRAVEYARD_CAST_OPTION_CAST,
                GRAVEYARD_CAST_OPTION_DECLINE,
            )?;
            cast_it.then_some(target)
        }
        None => decode_untargeted_choice(&request.candidates, selection)?,
    };
    let Some(object) = chosen else {
        return Ok(completed(false));
    };
    if request.payment == GraveyardSpellPayment::FirstSpellThisTurnPaid
        && (has_cast_spell_this_turn(state, request.actor)
            || state.has_spell_cast_lock_this_turn(request.actor))
    {
        return Ok(completed(false));
    }
    if !card_is_eligible(
        state,
        catalog,
        request.actor,
        object,
        request.owner,
        &request.types_any,
        request.subtype.as_deref(),
        request.mana_value_max,
        request.allow_land_play,
    ) {
        return Ok(completed(false));
    }
    let card_def = state
        .object(object)
        .ok()
        .and_then(|card| catalog.card(&card.definition))
        .ok_or_else(|| invalid_state("graveyard cast card definition missing from catalog"))?;
    let exile_on_stack_departure =
        should_exile_on_stack_departure(request.exile_on_graveyard, card_def);
    let without_mana_cost = request.payment == GraveyardSpellPayment::WithoutManaCost;
    let any_mana_type = request.payment == GraveyardSpellPayment::PaidAnyManaType;
    let lock_further_spells_this_turn =
        request.payment == GraveyardSpellPayment::FirstSpellThisTurnPaid;
    state
        .grant_resolution_graveyard_cast(
            request.actor,
            object,
            without_mana_cost,
            any_mana_type,
            exile_on_stack_departure,
            lock_further_spells_this_turn,
            request.allow_land_play,
            false,
        )
        .map_err(|error| effect_error(entry, error))?;
    Ok(completed(true))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, CardProvenance, ManaColor, ManaCost, Operation,
        fixture_catalog_v6,
    };
    use crate::game::effects::InstructionOutcome;
    use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, StackId};
    use crate::game::wire::ChoiceInput;

    const CASTER: SeatId = SeatId(0);
    const OPPONENT: SeatId = SeatId(1);
    const SOURCE_ID: &str = "40000000-0000-0000-0000-000000000001";
    const INSTANT_MV2_ID: &str = "40000000-0000-0000-0000-000000000002";
    const SORCERY_MV4_ID: &str = "40000000-0000-0000-0000-000000000003";
    const ARTIFACT_MV3_ID: &str = "40000000-0000-0000-0000-000000000004";
    const ELEMENTAL_ID: &str = "40000000-0000-0000-0000-000000000005";
    const NON_ELEMENTAL_ID: &str = "40000000-0000-0000-0000-000000000006";

    fn mana(generic: u16, red: u16) -> ManaCost {
        ManaCost {
            generic,
            colored: [0, 0, 0, red, 0, 0],
        }
    }

    fn card_def(
        id: &str,
        types: Vec<CardType>,
        subtypes: Vec<&str>,
        mana_cost: Option<ManaCost>,
    ) -> CardDefinition {
        let pin = "2".repeat(64);
        let is_creature = types.contains(&CardType::Creature);
        let is_instant_or_sorcery =
            types.contains(&CardType::Instant) || types.contains(&CardType::Sorcery);
        CardDefinition {
            layout: CardLayout::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: id.into(),
            card_types: types,
            legendary: false,
            basic: false,
            token: false,
            subtypes: subtypes.into_iter().map(str::to_string).collect(),
            power: is_creature.then_some(2),
            toughness: is_creature.then_some(2),
            keywords: vec![],
            colors: vec![ManaColor::Red],
            color_identity: vec![ManaColor::Red],
            mana_cost,
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{id}:spell"),
                kind: AbilityKind::Spell,
                targets: vec![],
                instructions: if is_instant_or_sorcery {
                    vec![Operation::GainLife { amount: 1 }]
                } else {
                    vec![]
                },
                costs: None,
                modes: vec![],
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: vec![],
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

    fn test_catalog() -> Catalog {
        fixture_catalog_v6(vec![
            card_def(SOURCE_ID, vec![CardType::Creature], vec![], Some(mana(3, 1))),
            card_def(INSTANT_MV2_ID, vec![CardType::Instant], vec![], Some(mana(1, 1))),
            card_def(SORCERY_MV4_ID, vec![CardType::Sorcery], vec![], Some(mana(3, 1))),
            card_def(ARTIFACT_MV3_ID, vec![CardType::Artifact], vec![], Some(mana(3, 0))),
            card_def(
                ELEMENTAL_ID,
                vec![CardType::Creature],
                vec!["elemental"],
                Some(mana(2, 1)),
            ),
            card_def(
                NON_ELEMENTAL_ID,
                vec![CardType::Creature],
                vec!["goblin"],
                Some(mana(1, 1)),
            ),
        ])
        .unwrap()
    }

    fn gy_card(def: &str, owner: SeatId) -> FixtureCard {
        FixtureCard {
            definition: def.into(),
            owner,
            controller: owner,
            zone: Zone::Graveyard,
            tapped: false,
            commander: false,
        }
    }

    fn test_state(catalog: &Catalog, cards: Vec<FixtureCard>, targets: Vec<Target>) -> (State, StackEntry) {
        let mut state = State::from_fixture(
            catalog,
            Fixture {
                game_id: "cast-targeted-gy-test".into(),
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
                kind: StackKind::TriggeredAbility,
                source: None,
                program: ProgramRef {
                    card: SOURCE_ID.into(),
                    ability: Some(format!("{SOURCE_ID}:spell")),
                },
                targets,
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        };
        (state, entry)
    }

    fn opt_reply(id: &str) -> Selection {
        Selection {
            choices: vec![ChoiceInput {
                slot: GRAVEYARD_CAST_SLOT.into(),
                values: vec![ChoiceValue::Option { id: id.into() }],
            }],
        }
    }

    fn obj_reply(object: ObjectRef) -> Selection {
        Selection {
            choices: vec![ChoiceInput {
                slot: GRAVEYARD_CAST_SLOT.into(),
                values: vec![ChoiceValue::Target {
                    target: Target::Object { object },
                }],
            }],
        }
    }

    #[test]
    fn impulsivity_grants_free_opponent_graveyard_cast_with_exile_replacement() {
        let catalog = test_catalog();
        let (mut state, mut entry) = test_state(
            &catalog,
            vec![gy_card(INSTANT_MV2_ID, OPPONENT)],
            vec![],
        );
        let gy_obj = state.card(state.objects_in(OPPONENT, Zone::Graveyard)[0]).unwrap().reference();
        entry.object.targets = vec![Target::Object { object: gy_obj }];
        let path = InstructionPath::flat(0).unwrap();

        let EffectProgress::Pending(decision) = execute_cast_targeted_graveyard(
            &mut state,
            &catalog,
            &entry,
            &GraveyardSpellSource::Target { slot: 0 },
            GraveyardSpellOwner::Any,
            GraveyardSpellPayment::WithoutManaCost,
            GraveyardSpellExile::SpellToGraveyard,
            None,
            &[CardType::Instant, CardType::Sorcery],
            None,
            false,
            &path,
        )
        .unwrap() else {
            panic!("expected pending choice for Impulsivity");
        };
        let PendingInstruction::CastTargetedGraveyard { request } = decision.continuation.pending
        else {
            panic!("expected PendingInstruction::CastTargetedGraveyard");
        };
        let resumed = resume_cast_targeted_graveyard(
            &mut state,
            &catalog,
            &entry,
            request,
            &opt_reply(GRAVEYARD_CAST_OPTION_CAST),
        )
        .unwrap();
        assert!(matches!(resumed, EffectProgress::Complete(InstructionOutcome::Applied)));

        let grant = state
            .resolution_graveyard_cast(CASTER, gy_obj)
            .expect("expected resolution graveyard cast grant");
        assert!(grant.without_mana_cost);
        assert!(!grant.any_mana_type);
        assert!(grant.exile_on_stack_departure);
        assert!(!grant.lock_further_spells_this_turn);
    }

    #[test]
    fn memory_plunder_rejects_own_graveyard_and_grants_without_exile() {
        let catalog = test_catalog();
        let (mut state, mut entry) = test_state(
            &catalog,
            vec![gy_card(INSTANT_MV2_ID, CASTER), gy_card(SORCERY_MV4_ID, OPPONENT)],
            vec![],
        );
        let own_obj = state.card(state.objects_in(CASTER, Zone::Graveyard)[0]).unwrap().reference();
        let opp_obj = state.card(state.objects_in(OPPONENT, Zone::Graveyard)[0]).unwrap().reference();
        let path = InstructionPath::flat(0).unwrap();

        entry.object.targets = vec![Target::Object { object: own_obj }];
        let rejected = execute_cast_targeted_graveyard(
            &mut state,
            &catalog,
            &entry,
            &GraveyardSpellSource::Target { slot: 0 },
            GraveyardSpellOwner::Opponent,
            GraveyardSpellPayment::WithoutManaCost,
            GraveyardSpellExile::None,
            None,
            &[CardType::Instant, CardType::Sorcery],
            None,
            false,
            &path,
        )
        .unwrap();
        assert!(matches!(rejected, EffectProgress::Complete(InstructionOutcome::Skipped)));

        entry.object.targets = vec![Target::Object { object: opp_obj }];
        let EffectProgress::Pending(decision) = execute_cast_targeted_graveyard(
            &mut state,
            &catalog,
            &entry,
            &GraveyardSpellSource::Target { slot: 0 },
            GraveyardSpellOwner::Opponent,
            GraveyardSpellPayment::WithoutManaCost,
            GraveyardSpellExile::None,
            None,
            &[CardType::Instant, CardType::Sorcery],
            None,
            false,
            &path,
        )
        .unwrap() else {
            panic!("expected pending choice for Memory Plunder");
        };
        let PendingInstruction::CastTargetedGraveyard { request } = decision.continuation.pending
        else {
            panic!("expected CastTargetedGraveyard");
        };
        resume_cast_targeted_graveyard(
            &mut state,
            &catalog,
            &entry,
            request,
            &opt_reply(GRAVEYARD_CAST_OPTION_CAST),
        )
        .unwrap();
        let grant = state.resolution_graveyard_cast(CASTER, opp_obj).unwrap();
        assert!(grant.without_mana_cost);
        assert!(!grant.exile_on_stack_departure);
    }

    #[test]
    fn scholar_exiles_nonpermanent_only_and_not_artifact() {
        let catalog = test_catalog();
        let (mut state, mut entry) = test_state(
            &catalog,
            vec![gy_card(ARTIFACT_MV3_ID, CASTER), gy_card(INSTANT_MV2_ID, CASTER)],
            vec![],
        );
        let gy = state.objects_in(CASTER, Zone::Graveyard);
        let art_obj = state.card(gy[0]).unwrap().reference();
        let inst_obj = state.card(gy[1]).unwrap().reference();
        let path = InstructionPath::flat(0).unwrap();

        for (obj, expect_exile) in [(art_obj, false), (inst_obj, true)] {
            entry.object.targets = vec![Target::Object { object: obj }];
            let EffectProgress::Pending(decision) = execute_cast_targeted_graveyard(
                &mut state,
                &catalog,
                &entry,
                &GraveyardSpellSource::Target { slot: 0 },
                GraveyardSpellOwner::You,
                GraveyardSpellPayment::WithoutManaCost,
                GraveyardSpellExile::NonpermanentSpellToGraveyard,
                None,
                &[CardType::Artifact, CardType::Instant, CardType::Sorcery],
                None,
                false,
                &path,
            )
            .unwrap() else {
                panic!("expected pending choice for Scholar");
            };
            let PendingInstruction::CastTargetedGraveyard { request } = decision.continuation.pending
            else {
                panic!("expected CastTargetedGraveyard");
            };
            resume_cast_targeted_graveyard(
                &mut state,
                &catalog,
                &entry,
                request,
                &opt_reply(GRAVEYARD_CAST_OPTION_CAST),
            )
            .unwrap();
            let grant = state.resolution_graveyard_cast(CASTER, obj).unwrap();
            assert_eq!(grant.exile_on_stack_departure, expect_exile);
        }
    }

    #[test]
    fn sword_untargeted_filters_mv_and_supports_decline() {
        let catalog = test_catalog();
        let (mut state, entry) = test_state(
            &catalog,
            vec![gy_card(INSTANT_MV2_ID, CASTER), gy_card(SORCERY_MV4_ID, CASTER)],
            vec![],
        );
        let gy = state.objects_in(CASTER, Zone::Graveyard);
        let mv2_obj = state.card(gy[0]).unwrap().reference();
        let path = InstructionPath::flat(0).unwrap();

        let EffectProgress::Pending(decision) = execute_cast_targeted_graveyard(
            &mut state,
            &catalog,
            &entry,
            &GraveyardSpellSource::ChooseFromGraveyard {
                types_any: vec![CardType::Instant, CardType::Sorcery],
                mana_value_max: Some(2),
            },
            GraveyardSpellOwner::You,
            GraveyardSpellPayment::WithoutManaCost,
            GraveyardSpellExile::SpellToGraveyard,
            Some(2),
            &[CardType::Instant, CardType::Sorcery],
            None,
            false,
            &path,
        )
        .unwrap() else {
            panic!("expected pending untargeted choice for Sword of Once and Future");
        };
        let PendingInstruction::CastTargetedGraveyard { request } = decision.continuation.pending
        else {
            panic!("expected CastTargetedGraveyard");
        };
        assert_eq!(request.candidates, vec![mv2_obj]);
        resume_cast_targeted_graveyard(&mut state, &catalog, &entry, request.clone(), &obj_reply(mv2_obj)).unwrap();
        let grant = state.resolution_graveyard_cast(CASTER, mv2_obj).unwrap();
        assert!(grant.exile_on_stack_departure);
        assert!(grant.without_mana_cost);
    }

    #[test]
    fn quistis_grants_paid_any_mana_type_and_conduit_locks_on_consume() {
        let catalog = test_catalog();
        let (mut state, mut entry) = test_state(
            &catalog,
            vec![gy_card(INSTANT_MV2_ID, OPPONENT), gy_card(ARTIFACT_MV3_ID, CASTER)],
            vec![],
        );
        let opp_inst = state.card(state.objects_in(OPPONENT, Zone::Graveyard)[0]).unwrap().reference();
        let own_art = state.card(state.objects_in(CASTER, Zone::Graveyard)[0]).unwrap().reference();
        let path = InstructionPath::flat(0).unwrap();

        // Quistis Trepe: paid, any mana type, exile on stack departure.
        entry.object.targets = vec![Target::Object { object: opp_inst }];
        let EffectProgress::Pending(q_dec) = execute_cast_targeted_graveyard(
            &mut state,
            &catalog,
            &entry,
            &GraveyardSpellSource::Target { slot: 0 },
            GraveyardSpellOwner::Any,
            GraveyardSpellPayment::PaidAnyManaType,
            GraveyardSpellExile::SpellToGraveyard,
            None,
            &[CardType::Instant, CardType::Sorcery],
            None,
            false,
            &path,
        )
        .unwrap() else {
            panic!("expected Quistis pending");
        };
        let PendingInstruction::CastTargetedGraveyard { request: q_req } = q_dec.continuation.pending
        else {
            panic!("expected CastTargetedGraveyard");
        };
        resume_cast_targeted_graveyard(
            &mut state,
            &catalog,
            &entry,
            q_req,
            &opt_reply(GRAVEYARD_CAST_OPTION_CAST),
        )
        .unwrap();
        let q_grant = state.resolution_graveyard_cast(CASTER, opp_inst).unwrap();
        assert!(!q_grant.without_mana_cost);
        assert!(q_grant.any_mana_type);
        assert!(q_grant.exile_on_stack_departure);

        // Conduit of Worlds: paid, locks additional spells when consumed (not on decline).
        entry.object.targets = vec![Target::Object { object: own_art }];
        let EffectProgress::Pending(c_dec) = execute_cast_targeted_graveyard(
            &mut state,
            &catalog,
            &entry,
            &GraveyardSpellSource::Target { slot: 0 },
            GraveyardSpellOwner::You,
            GraveyardSpellPayment::FirstSpellThisTurnPaid,
            GraveyardSpellExile::None,
            None,
            &[CardType::Artifact],
            None,
            false,
            &path,
        )
        .unwrap() else {
            panic!("expected Conduit pending");
        };
        let PendingInstruction::CastTargetedGraveyard { request: c_req } = c_dec.continuation.pending
        else {
            panic!("expected CastTargetedGraveyard");
        };
        resume_cast_targeted_graveyard(
            &mut state,
            &catalog,
            &entry,
            c_req,
            &opt_reply(GRAVEYARD_CAST_OPTION_CAST),
        )
        .unwrap();
        assert!(!state.has_spell_cast_lock_this_turn(CASTER));
        let consumed = state
            .consume_resolution_graveyard_cast(CASTER, own_art, own_art.id)
            .expect("expected grant consumption");
        assert!(consumed.lock_further_spells_this_turn);
        assert!(state.has_spell_cast_lock_this_turn(CASTER));
    }

    #[test]
    fn horde_of_notions_filters_elemental_subtype() {
        let catalog = test_catalog();
        let (mut state, mut entry) = test_state(
            &catalog,
            vec![gy_card(ELEMENTAL_ID, CASTER), gy_card(NON_ELEMENTAL_ID, CASTER)],
            vec![],
        );
        let gy = state.objects_in(CASTER, Zone::Graveyard);
        let elem = state.card(gy[0]).unwrap().reference();
        let goblin = state.card(gy[1]).unwrap().reference();
        let path = InstructionPath::flat(0).unwrap();

        entry.object.targets = vec![Target::Object { object: goblin }];
        let rejected = execute_cast_targeted_graveyard(
            &mut state,
            &catalog,
            &entry,
            &GraveyardSpellSource::Target { slot: 0 },
            GraveyardSpellOwner::You,
            GraveyardSpellPayment::WithoutManaCost,
            GraveyardSpellExile::None,
            None,
            &[],
            Some("elemental"),
            true,
            &path,
        )
        .unwrap();
        assert!(matches!(rejected, EffectProgress::Complete(InstructionOutcome::Skipped)));

        entry.object.targets = vec![Target::Object { object: elem }];
        let pending = execute_cast_targeted_graveyard(
            &mut state,
            &catalog,
            &entry,
            &GraveyardSpellSource::Target { slot: 0 },
            GraveyardSpellOwner::You,
            GraveyardSpellPayment::WithoutManaCost,
            GraveyardSpellExile::None,
            None,
            &[],
            Some("elemental"),
            true,
            &path,
        )
        .unwrap();
        assert!(matches!(pending, EffectProgress::Pending(_)));
    }
}
