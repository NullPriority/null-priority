//! Principal-scoped reads from the authoritative native match.

pub mod browser;
mod decision;
pub mod events;
mod forms;

use std::{collections::BTreeMap, sync::Arc};

use super::actions::{self, ActionAdvice};
use super::artifacts::continuous::RecipientBinding;
use super::artifacts::object_predicate::ObjectPredicate;
use super::artifacts::{CardId, CardType, Catalog, Keyword, Operation};
use super::combat::{AttackAssignment, BlockAssignment};
use super::layers::{CharacteristicRead, MatchContext, matches};
use super::scheduler::{self, StackKind, TurnState};
use super::state::{AttachmentTarget, Card, GameResult, ObjectRef, SeatId, StackId, State, Zone};
use super::wire::{
    Action, ChoiceValue, Decision, DecisionKind, Error, ErrorCode, OfferId, Target, Viewer,
};

#[derive(Clone, Debug)]
pub struct Observation {
    pub game_id: String,
    pub viewer: Viewer,
    pub revision: u64,
    pub event: u64,
    pub passes: usize,
    pub turn: TurnState,
    pub players: Vec<PlayerView>,
    pub stack: Vec<StackView>,
    pub attacks: Vec<AttackAssignment>,
    pub blocks: Vec<BlockAssignment>,
    pub(crate) combat_damage_step: u8,
    pub(crate) first_strike_step: bool,
    pub result: Option<GameResult>,
    pub decision: Option<Decision>,
    pub(crate) priority_controls: bool,
    pub(crate) manual_active_main: bool,
    pub(crate) decision_owner: Option<SeatId>,
    pub(crate) equivalent_trigger_order: Option<Vec<ChoiceValue>>,
    pub(crate) trigger_order_previews: Vec<(ChoiceValue, ObjectRef)>,
    offer_effects: BTreeMap<OfferId, Arc<[Operation]>>,
    offer_advice: BTreeMap<OfferId, ActionAdvice>,
    equipment_advice: BTreeMap<OfferId, EquipmentAdvice>,
    stack_target_advice: Vec<StackTargetAdvice>,
    conditional_advice: BTreeMap<(OfferId, usize, Target), bool>,
}

#[derive(Clone, Debug)]
pub struct StackTargetAdvice {
    pub controller: SeatId,
    pub target: Target,
    pub operand: usize,
    pub operations: Arc<[Operation]>,
}

#[derive(Clone, Debug)]
pub struct EquipmentAdvice {
    pub attached: Option<ObjectRef>,
    pub power: i32,
    pub toughness: i32,
    pub keywords: Vec<Keyword>,
}

#[derive(Clone, Debug)]
pub struct PlayerView {
    pub seat: SeatId,
    pub label: String,
    pub life: i32,
    pub poison: u32,
    pub energy: u32,
    pub turns_begun: u64,
    pub land_plays_remaining: u32,
    pub eliminated: bool,
    pub mana: [u32; 6],
    pub hand_count: usize,
    pub library_count: usize,
    pub hand: Vec<CardView>,
    pub known_library_top: Vec<CardView>,
    pub battlefield: Vec<CardView>,
    pub graveyard: Vec<CardView>,
    pub exile: Vec<CardView>,
    pub command: Vec<CardView>,
}

#[derive(Clone, Debug)]
pub struct CardView {
    /// Typed address for native policy and authorized choice handling.
    pub reference: ObjectRef,
    /// Scoped view key for applications. Never serialize the typed address to clients.
    pub public_ref: String,
    pub definition: Option<CardId>,
    pub name: Option<String>,
    pub owner: SeatId,
    pub controller: SeatId,
    pub tapped: bool,
    pub face_down: bool,
    pub card_types: Vec<CardType>,
    pub power: Option<i32>,
    pub toughness: Option<i32>,
    pub keywords: Vec<Keyword>,
    pub(crate) attached_to: Option<ObjectRef>,
    pub(crate) counters: BTreeMap<String, u32>,
    pub(crate) marked_damage: u32,
}

#[derive(Clone, Debug)]
pub struct StackView {
    pub id: StackId,
    pub kind: StackKind,
    pub controller: SeatId,
    pub definition: Option<CardId>,
    pub name: Option<String>,
    pub source: Option<ObjectRef>,
    pub targets: Vec<Target>,
}

impl Observation {
    pub fn stack_target_advice(&self) -> &[StackTargetAdvice] {
        &self.stack_target_advice
    }

    pub fn conditional_effect_applies(
        &self,
        offer: OfferId,
        instruction: usize,
        target: Target,
    ) -> Option<bool> {
        self.conditional_advice
            .get(&(offer, instruction, target))
            .copied()
    }

    pub fn equipment_advice(&self, offer: OfferId) -> Option<&EquipmentAdvice> {
        self.equipment_advice.get(&offer)
    }

    pub fn equivalent_trigger_order(&self) -> Option<&[ChoiceValue]> {
        self.equivalent_trigger_order.as_deref()
    }

    pub(crate) fn offer_advice(&self, offer: OfferId) -> Option<&ActionAdvice> {
        self.offer_advice.get(&offer)
    }

    /// Immutable attached effect operands for a visible, currently issued offer.
    pub fn offer_effects(&self, offer: OfferId) -> Option<&[Operation]> {
        self.offer_effects.get(&offer).map(AsRef::as_ref)
    }

    pub fn player(&self, seat: SeatId) -> Option<&PlayerView> {
        self.players.iter().find(|player| player.seat == seat)
    }

    pub fn visible_card(&self, reference: ObjectRef) -> Option<&CardView> {
        self.players.iter().find_map(|player| {
            [
                &player.hand,
                &player.known_library_top,
                &player.battlefield,
                &player.graveyard,
                &player.exile,
                &player.command,
            ]
            .into_iter()
            .flatten()
            .find(|row| row.reference == reference)
        })
    }
}

pub fn observe(
    catalog: &Catalog,
    state: &State,
    viewer: Viewer,
    decision: Option<Decision>,
) -> Result<Observation, Error> {
    #[cfg(feature = "native-profile")]
    let _profile = super::profile::scope("view.observe");
    let viewer_seat = match viewer {
        Viewer::Seat(seat) => {
            let player = state.player(seat).map_err(|_| {
                Error::new(
                    ErrorCode::ForeignPilot,
                    "The observed seat is outside this match",
                )
            })?;
            player.in_game.then_some(seat)
        }
        Viewer::Spectator => None,
    };
    let viewer = viewer_seat.map_or(Viewer::Spectator, Viewer::Seat);
    let characteristics = CharacteristicRead::new(state, catalog);
    let mut players = Vec::new();
    for player in state.players() {
        let seat = player.id;
        let zone = |zone| cards_in(state, seat, zone);
        let authorized = |card: &Card| hidden_visible(state, card, viewer_seat);
        let project = |card| card_view(&characteristics, card, authorized(card));
        let hand = zone(Zone::Hand)
            .filter(|card| authorized(card))
            .map(project);
        let library = state.objects_in(seat, Zone::Library);
        let known_library_top = library
            .iter()
            .rev()
            .map_while(|id| state.card(*id))
            .take_while(|card| authorized(card))
            .map(project);
        let mut exile = zone(Zone::Exile)
            .map(project)
            .collect::<Result<Vec<_>, _>>()?;
        exile.sort_by(|left, right| left.public_ref.cmp(&right.public_ref));
        players.push(PlayerView {
            seat,
            label: player.label.clone(),
            life: player.life,
            poison: player.poison,
            energy: player.energy,
            turns_begun: player.turns_begun,
            land_plays_remaining: player.land_plays_remaining,
            eliminated: !player.in_game,
            mana: player.mana,
            hand_count: state.objects_in(seat, Zone::Hand).len(),
            library_count: library.len(),
            hand: hand.collect::<Result<_, _>>()?,
            known_library_top: known_library_top.collect::<Result<_, _>>()?,
            battlefield: zone(Zone::Battlefield)
                .map(project)
                .collect::<Result<_, _>>()?,
            graveyard: zone(Zone::Graveyard)
                .map(project)
                .collect::<Result<_, _>>()?,
            exile,
            command: zone(Zone::Command).map(project).collect::<Result<_, _>>()?,
        });
    }
    let (combat_damage_step, first_strike_step) = super::combat::public_damage_step(state);
    let mut observation = Observation {
        game_id: state.game_id().into(),
        viewer,
        revision: state.revision(),
        event: super::events::journal(state)
            .last()
            .map_or(0, |event| event.id.0),
        passes: scheduler::priority_pass_count(state),
        turn: scheduler::turn(state).clone(),
        players,
        stack: Vec::new(),
        attacks: state.combat().attacks().collect(),
        blocks: state.combat().blocks().collect(),
        combat_damage_step,
        first_strike_step,
        result: state.result(),
        decision: decision.filter(|decision| Some(decision.actor) == viewer_seat),
        priority_controls: state.config().priority_controls,
        manual_active_main: state.config().priority_controls
            && viewer_seat.is_some_and(|seat| scheduler::manual_active_main(state, seat)),
        decision_owner: scheduler::decision_owner(state),
        equivalent_trigger_order: None,
        trigger_order_previews: Vec::new(),
        offer_effects: BTreeMap::new(),
        offer_advice: BTreeMap::new(),
        equipment_advice: BTreeMap::new(),
        stack_target_advice: Vec::new(),
        conditional_advice: BTreeMap::new(),
    };
    observation.stack = scheduler::stack(state)
        .iter()
        .map(|entry| {
            let object = &entry.object;
            let public_source = object
                .source
                .and_then(|reference| state.object(reference).ok())
                .is_some_and(|card| {
                    hidden_visible(state, card, viewer_seat)
                        || (!card.face_down
                            && matches!(
                                card.zone,
                                Zone::Battlefield
                                    | Zone::Graveyard
                                    | Zone::Exile
                                    | Zone::Command
                                    | Zone::Stack
                            ))
                });
            let definition = public_source
                .then(|| catalog.card(&object.program.card))
                .flatten();
            let title = definition.or_else(|| scheduler::public_stack_card(catalog, state, entry));
            StackView {
                id: entry.id,
                kind: object.kind,
                controller: object.controller,
                definition: definition.map(|definition| definition.id.clone()),
                name: title.map(|definition| definition.name.clone()),
                source: object
                    .source
                    .filter(|source| observation.visible_card(*source).is_some()),
                targets: object
                    .targets
                    .iter()
                    .copied()
                    .filter(|target| match target {
                        Target::Player { seat } => observation.player(*seat).is_some(),
                        Target::Object { object } => observation.visible_card(*object).is_some(),
                        Target::Stack { stack } => scheduler::stack(state)
                            .iter()
                            .any(|entry| entry.id == *stack),
                    })
                    .collect(),
            }
        })
        .collect();
    if let Some(decision) = &observation.decision {
        let mut attached: BTreeMap<&str, Arc<[Operation]>> = BTreeMap::new();
        let mut effects = BTreeMap::new();
        for offer in &decision.offers {
            if let Action::Cast { source, ability } | Action::Activate { source, ability } =
                &offer.action
                && let Some(card) = observation.visible_card(*source)
                && let Some(definition) =
                    card.definition.as_ref().and_then(|card| catalog.card(card))
                && let Some(ability) = definition.abilities.iter().find(|item| item.id == *ability)
            {
                let operations = attached
                    .entry(&ability.id)
                    .or_insert_with(|| Arc::from(ability.instructions.clone()));
                effects.insert(offer.id, Arc::clone(operations));
            }
        }
        observation.offer_effects = effects;
        if decision
            .offers
            .iter()
            .any(|offer| offer.choices.iter().any(|slot| slot.id == "trigger_order"))
        {
            observation.equivalent_trigger_order =
                scheduler::equivalent_trigger_order(catalog, state, decision.actor)?;
            observation.trigger_order_previews =
                scheduler::trigger_order_previews(state, decision.actor);
        }
    }
    Ok(observation)
}

pub(crate) fn populate_policy_advice(
    catalog: &Catalog,
    state: &State,
    observation: &mut Observation,
) -> Result<(), Error> {
    if let Some(decision) = &observation.decision
        && decision.kind == DecisionKind::Priority
    {
        let context = scheduler::priority_context(state, decision.actor);
        for offer in &decision.offers {
            if let Some(advice) =
                actions::offer_advice(state, catalog, decision.actor, context, offer)?
            {
                observation.offer_advice.insert(offer.id, advice);
            }
            if let Action::Activate { source, .. } = &offer.action
                && matches!(
                    observation.offer_effects(offer.id),
                    Some([Operation::AttachSource { .. }])
                )
                && let Some(equipment) =
                    simple_equipment_advice(catalog, state, observation, *source)
            {
                observation.equipment_advice.insert(offer.id, equipment);
            }
        }
    }
    Ok(())
}

pub(crate) fn populate_tactical_advice(
    catalog: &Catalog,
    state: &State,
    observation: &mut Observation,
) -> Result<(), Error> {
    let Some(decision) = observation.decision.as_ref() else {
        return Ok(());
    };
    let actor = decision.actor;
    if observation.viewer != Viewer::Seat(actor) {
        return Ok(());
    }
    if let Some((offer, body)) = scheduler::optional_effect_body(catalog, state, actor)
        && decision.offers.iter().any(|item| {
            item.id == offer && item.choices.iter().any(|slot| slot.id == "optional_effect")
        })
    {
        observation.offer_effects.insert(offer, Arc::from(body));
    }
    let mut stack_targets = Vec::new();
    for entry in scheduler::stack(state)
        .iter()
        .filter(|entry| entry.object.controller != actor)
    {
        let object = &entry.object;
        let Some(definition) = scheduler::public_stack_card(catalog, state, entry) else {
            continue;
        };
        let Some(ability) = object
            .program
            .ability
            .as_ref()
            .and_then(|ability| definition.abilities.iter().find(|item| item.id == *ability))
        else {
            continue;
        };
        let operations: Arc<[Operation]> = Arc::from(ability.instructions.as_slice());
        for (operand, target) in object.targets.iter().copied().enumerate() {
            let visible = match target {
                Target::Player { seat } => observation.player(seat).is_some(),
                Target::Object { object } => observation
                    .visible_card(object)
                    .is_some_and(|card| card.definition.is_some()),
                Target::Stack { stack } => observation.stack.iter().any(|item| item.id == stack),
            };
            if visible {
                stack_targets.push(StackTargetAdvice {
                    controller: object.controller,
                    target,
                    operand,
                    operations: Arc::clone(&operations),
                });
            }
        }
    }
    observation.stack_target_advice = stack_targets;

    let characteristics = CharacteristicRead::new(state, catalog);
    let mut conditions = BTreeMap::new();
    for offer in &decision.offers {
        let (Action::Cast { source, .. } | Action::Activate { source, .. }) = &offer.action else {
            continue;
        };
        let Some(operations) = observation.offer_effects(offer.id) else {
            continue;
        };
        for (instruction, operation) in operations.iter().enumerate() {
            let Operation::ModifyTarget {
                target,
                condition: Some(predicate),
                ..
            } = operation
            else {
                continue;
            };
            let Some(slot) = offer
                .choices
                .iter()
                .find(|slot| actions::target_index(&slot.id) == Some(usize::from(*target)))
            else {
                continue;
            };
            for candidate in &slot.options {
                let ChoiceValue::Target {
                    target: Target::Object { object },
                } = candidate
                else {
                    continue;
                };
                if !observation
                    .visible_card(*object)
                    .is_some_and(|card| card.definition.is_some() && !card.face_down)
                {
                    continue;
                }
                if let Some(facts) = characteristics.current(*object)? {
                    let context = MatchContext {
                        controller: actor,
                        source: Some(*source),
                    };
                    conditions.insert(
                        (offer.id, instruction, Target::Object { object: *object }),
                        matches(&facts, predicate, context),
                    );
                }
            }
        }
    }
    observation.conditional_advice = conditions;
    Ok(())
}

fn simple_equipment_advice(
    catalog: &Catalog,
    state: &State,
    observation: &Observation,
    source: ObjectRef,
) -> Option<EquipmentAdvice> {
    let view = observation.visible_card(source)?;
    let definition = catalog.card(view.definition.as_ref()?)?;
    let mut modifiers = definition.continuous_modifiers();
    let modifier = modifiers.next()?;
    if modifiers.next().is_some() {
        return None;
    }
    // This advisory subset only compares unconditional attached creature bonuses.
    let predicate = ObjectPredicate {
        zones: vec![Zone::Battlefield],
        types_all: vec![CardType::Creature],
        ..ObjectPredicate::default()
    };
    if modifier.recipients != (RecipientBinding::AttachedObject { predicate }) {
        return None;
    }
    let attached = match state.object(source).ok()?.attached_to {
        Some(AttachmentTarget::Object(target)) if observation.visible_card(target).is_some() => {
            Some(target)
        }
        Some(_) => return None,
        None => None,
    };
    Some(EquipmentAdvice {
        attached,
        power: modifier.modifier.power,
        toughness: modifier.modifier.toughness,
        keywords: modifier.modifier.keywords.clone(),
    })
}

fn cards_in(state: &State, seat: SeatId, zone: Zone) -> impl Iterator<Item = &Card> {
    state
        .objects_in(seat, zone)
        .iter()
        .filter_map(move |id| state.card(*id))
}

fn hidden_visible(state: &State, card: &Card, viewer: Option<SeatId>) -> bool {
    if viewer.is_some_and(|seat| card.revealed_to.contains(&seat)) {
        return true;
    }
    // A private reveal never becomes public just because a nonviewer leaves.
    let public = !state.players().is_empty()
        && state
            .players()
            .iter()
            .all(|player| card.revealed_to.contains(&player.id));
    if public {
        return true;
    }
    viewer.is_some_and(|seat| {
        card.known_to.contains(&seat)
            || (!card.face_down && card.zone == Zone::Hand && card.owner == seat)
            || (card.face_down && card.zone == Zone::Battlefield && card.controller == seat)
    })
}

fn card_view(
    characteristics: &CharacteristicRead<'_>,
    card: &Card,
    authorized: bool,
) -> Result<CardView, Error> {
    let visible = authorized
        || !card.face_down
            && matches!(
                card.zone,
                Zone::Battlefield | Zone::Graveyard | Zone::Exile | Zone::Command
            );
    let mut view = CardView {
        reference: card.reference(),
        public_ref: card.public_ref.clone(),
        definition: None,
        name: None,
        owner: card.owner,
        controller: card.controller,
        tapped: card.tapped,
        face_down: card.face_down,
        card_types: Vec::new(),
        power: None,
        toughness: None,
        keywords: Vec::new(),
        attached_to: None,
        counters: if visible || card.zone == Zone::Battlefield {
            card.counters.clone()
        } else {
            BTreeMap::new()
        },
        marked_damage: if visible || card.zone == Zone::Battlefield {
            card.marked_damage
        } else {
            0
        },
    };
    if visible {
        let definition = characteristics
            .catalog()
            .card(&card.definition)
            .ok_or_else(|| {
                Error::new(
                    ErrorCode::InvalidState,
                    "The observed object has no catalog entry",
                )
            })?;
        view.definition = Some(definition.id.clone());
        view.name = Some(definition.name.clone());
        view.card_types = definition.card_types.clone();
        if card.zone == Zone::Battlefield && !card.face_down {
            if let Some(AttachmentTarget::Object(target)) = card.attached_to
                && characteristics
                    .state()
                    .object(target)
                    .is_ok_and(|host| host.zone == Zone::Battlefield && !host.face_down)
            {
                view.attached_to = Some(target);
            }
            if let Some(facts) = characteristics.current(card.reference())? {
                view.card_types = facts.types;
                view.power = facts.power;
                view.toughness = facts.toughness;
                view.keywords = facts.keywords;
            }
        } else if card.zone != Zone::Battlefield {
            view.power = definition.power;
            view.toughness = definition.toughness;
            view.keywords = definition.keywords.clone();
        }
    }
    Ok(view)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::activation::ActivationSpec;
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, CardDefinition, CardProvenance, ManaColor, fixture_catalog,
    };
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

    #[test]
    fn private_library_reveal_stays_private_after_elimination_and_ends_on_shuffle() {
        let id = "60000000-0000-4000-8000-000000000001";
        let catalog = fixture_catalog(vec![CardDefinition {
            id: id.into(),
            name: "Private fixture Mountain".into(),
            card_types: vec![CardType::Land],
            legendary: false,
            basic: true,
            token: false,
            subtypes: vec!["Mountain".into()],
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: vec![ManaColor::Red],
            mana_cost: None,
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{id}:fixture:mana"),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec::from_v1(ManaColor::Red),
                },
                targets: Vec::new(),
                instructions: Vec::new(),
                costs: None,
            }],
            source: CardProvenance {
                oracle_source_hash: "0".repeat(64),
                rulings_source_hash: "0".repeat(64),
                card_program_fingerprint: "0".repeat(64),
                commander_legal: true,
            },
        }])
        .unwrap();
        let owner = SeatId(0);
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "private-reveal-view".into(),
                seed: 13,
                first_player: owner,
                config: GameConfig::default(),
                players: ["A", "B", "C"]
                    .into_iter()
                    .map(|label| FixturePlayer {
                        label: label.into(),
                        life: 40,
                    })
                    .collect(),
                cards: vec![FixtureCard {
                    definition: id.into(),
                    owner,
                    controller: owner,
                    zone: Zone::Library,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .unwrap();
        let reference = state.cards().next().unwrap().reference();
        state
            .object_mut(reference)
            .unwrap()
            .revealed_to
            .extend([owner, SeatId(1)]);
        let library = |state: &State, viewer: Viewer| {
            let scoped = observe(&catalog, state, viewer, None).unwrap();
            if viewer == Viewer::Spectator {
                assert!(
                    !browser::capture(&scoped)
                        .unwrap()
                        .to_string()
                        .contains("Private fixture Mountain")
                );
            }
            scoped.player(owner).unwrap().known_library_top.len()
        };
        assert_eq!(1, library(&state, Viewer::Seat(SeatId(1))));
        assert_eq!(0, library(&state, Viewer::Spectator));
        state.eliminate_many(&[SeatId(2)]).unwrap();
        assert_eq!(1, library(&state, Viewer::Seat(SeatId(1))));
        assert_eq!(0, library(&state, Viewer::Spectator));
        state.shuffle_library(owner).unwrap();
        assert_eq!(0, library(&state, Viewer::Seat(SeatId(1))));
        assert_eq!(0, library(&state, Viewer::Spectator));
    }
}
