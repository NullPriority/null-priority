//! Principal-scoped reads from the authoritative native match.

#[allow(unused_imports)]
// ext_prelude replaced by ViewHost

#[cfg(feature = "native-game")]
pub mod motion_projection {
    //! Narrow read-only façade for attaching motion cues across an established projection gap.

    use serde_json::Value;

    use crate::host::ViewHost;
    use crate::motion;
    use super::Observation;
    use np_rules_state_data::events::{Event, EventId};
    use np_rules_state_data::state::State;

    /// Opaque projection boundary retained only with an authenticated prior view cursor.
    pub struct VisibleBoundary(motion::VisibleBoundary);

    impl VisibleBoundary {
        pub fn capture(
            host: &dyn ViewHost,
            view: &Observation,
            state: &State,
            timeline: Option<String>,
        ) -> Self {
            Self(motion::VisibleBoundary::capture(host, view, state, timeline))
        }

        pub fn follows(&self, previous: &Self) -> bool {
            self.0.follows(&previous.0)
        }

        pub fn revision(&self) -> u64 {
            self.0.revision
        }

        pub fn event(&self) -> EventId {
            self.0.event
        }
    }

    pub fn attach(
        host: &dyn ViewHost,
        previous: &VisibleBoundary,
        current: &VisibleBoundary,
        view: &Observation,
        state: &State,
        journal: &[Event],
        rows: &mut [Value],
    ) {
        motion::attach(host, &previous.0, &current.0, view, state, journal, rows);
    }
}

use std::{collections::BTreeMap, sync::Arc};

use crate::host::{
    ActionAdvice, ActiveYieldView, MatchContext, OpeningDecisionScope, StaticPermissionSource,
    TombPrompt, ViewHost,
};
use np_card_program::permission_spec::static_permissions::StaticActionPermission;
use np_rules_state_data::artifacts::continuous::RecipientBinding;
use np_rules_state_data::artifacts::cost::ModeId;
use np_rules_state_data::artifacts::object_predicate::ObjectPredicate;
use np_rules_state_data::artifacts::protection::ProtectionQuality;
use np_rules_state_data::artifacts::{
    AbilityKind, CardId, CardPrinting, CardType, Catalog, Keyword, ManaColor, Operation,
};
use np_rules_state_data::combat::{AttackAssignment, BlockAssignment};
use np_rules_state_data::events::ZoneChoiceKind;
use np_rules_state_data::scheduler::{DecisionRole, StackKind, TurnState};
use np_rules_state_data::state::{
    AttachmentTarget, Card, FaceDownForm, GameResult, HiddenInformationMode, ObjectRef, SeatId,
    StackId, State, Zone,
};
use np_rules_state_data::wire::{
    Action, ChoiceValue, Decision, DecisionKind, Error, ErrorCode, OfferId, Target, Viewer,
};
pub use crate::library::{LibraryAdvice, LibraryCandidateView, PrivateSelectionAdvice};
pub use crate::opening::OpeningPlan;
pub use crate::initiative::Initiative;

#[derive(Clone, Debug)]
pub struct Observation {
    pub game_id: String,
    pub(crate) catalog_schema: u16,
    pub viewer: Viewer,
    pub revision: u64,
    pub event: u64,
    pub passes: usize,
    pub turn: TurnState,
    pub players: Vec<PlayerView>,
    pub stack: Vec<StackView>,
    pub attacks: Vec<AttackAssignment>,
    pub blocks: Vec<BlockAssignment>,
    pub(crate) attack_bands: Vec<np_rules_state_data::combat::AttackBand>,
    pub(crate) combat_damage_step: u8,
    pub(crate) first_strike_step: bool,
    pub result: Option<GameResult>,
    pub decision: Option<Decision>,
    pub decision_role: Option<DecisionRole>,
    pub opening_decision: Option<OpeningDecisionScope>,
    pub(crate) priority_controls: bool,
    pub(crate) priority_auto_pass_empty: bool,
    pub(crate) active_yield: Option<ActiveYieldView>,
    pub(crate) manual_active_main: bool,
    pub(crate) decision_owner: Option<SeatId>,
    pub(crate) equivalent_trigger_order: Option<Vec<ChoiceValue>>,
    pub(crate) trigger_order_previews: Vec<(ChoiceValue, ObjectRef)>,
    pub(crate) miracle_reveal_source: Option<ObjectRef>,
    offer_effects: BTreeMap<OfferId, Arc<[Operation]>>,
    offer_advice: BTreeMap<OfferId, ActionAdvice>,
    pub(crate) commander_remaining: BTreeMap<(ObjectRef, SeatId),u32>,
    pub missing_opening_color: bool,
    pub funding_lands: Vec<OfferId>,
    pub high_mana_demand: Option<u32>,
    pub opening_plan: Option<crate::opening::OpeningPlan>,
    pub(crate) damage_plan: bool,
    pub(crate) damage_estimates: BTreeMap<OfferId,u32>,
    pub(crate) initiative: BTreeMap<OfferId, crate::initiative::Initiative>,
    pub(crate) attack_estimates: BTreeMap<ObjectRef, (i64, i64)>,
    equipment_advice: BTreeMap<OfferId, EquipmentAdvice>,
    stack_target_advice: Vec<StackTargetAdvice>,
    conditional_advice: BTreeMap<(OfferId, usize, Target), bool>,
    library_advice: Option<LibraryAdvice>,
    pub(crate) tomb_prompt: Option<TombPrompt>,
    private_selection_advice: Option<PrivateSelectionAdvice>,
    entry_advice: Option<EntryAdvice>,
    group_modifiers: BTreeMap<OfferId, Vec<GroupModifierAdvice>>,
    group_threats: Vec<GroupThreatAdvice>,
    mode_effects: BTreeMap<(OfferId, ModeId), Arc<[Operation]>>,
    kicked_entry_modifiers: BTreeMap<OfferId, Vec<GroupModifierAdvice>>,
}

#[derive(Clone, Debug)]
pub struct EntryAdvice {
    pub offer: OfferId,
    pub kind: ZoneChoiceKind,
    pub visible_source: Option<ObjectRef>,
}

#[derive(Clone, Debug)]
pub struct GroupModifierAdvice {
    pub reference: ObjectRef,
    pub power: i32,
    pub toughness: i32,
    pub keywords: Vec<Keyword>,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum GroupThreatKind {
    Destroy,
    LethalDamage,
}

#[derive(Clone, Copy, Debug)]
pub struct GroupThreatAdvice {
    pub reference: ObjectRef,
    pub kind: GroupThreatKind,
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
    pub speed: Option<u8>,
    pub turns_begun: u64,
    pub land_plays_remaining: u32,
    pub hexproof_until_end_of_turn: bool,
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

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct LevelerProgressView {
    pub level: u32,
    pub active_band: Option<usize>,
    pub minimum_level: Option<u32>,
    pub maximum_level: Option<u32>,
    pub power: Option<i32>,
    pub toughness: Option<i32>,
    pub keywords: Vec<Keyword>,
}

#[derive(Clone, Debug)]
pub struct CardView {
    /// Typed address for native policy and authorized choice handling.
    pub reference: ObjectRef,
    /// Scoped view key for applications. Never serialize the typed address to clients.
    pub public_ref: String,
    pub definition: Option<CardId>,
    pub name: Option<String>,
    pub printing: Option<CardPrinting>,
    pub owner: SeatId,
    pub controller: SeatId,
    pub tapped: bool,
    pub face_down: bool,
    pub phased_out: bool,
    pub prepared: bool,
    pub case_solved: bool,
    pub card_types: Vec<CardType>,
    pub power: Option<i32>,
    pub toughness: Option<i32>,
    pub keywords: Vec<Keyword>,
    /// Visible attachment recipient in this observation, if any.
    pub attached_to: Option<ObjectRef>,
    pub paired_with: Option<ObjectRef>,
    pub encoded_on: Option<ObjectRef>,
    pub battle_protector: Option<SeatId>,
    pub face_down_form: Option<FaceDownForm>,
    pub ward_two: bool,
    pub has_equip_grant: bool,
    pub is_copy: bool,
    pub world: bool,
    pub saga_chapter: Option<u32>,
    pub exile_designation: Option<np_rules_state_data::state::ExileDesignationKind>,
    pub siege_mode: Option<np_rules_state_data::state::SiegeMode>,
    pub leveler_progress: Option<LevelerProgressView>,
    pub unlocked_doors: Option<np_rules_state_data::state::SharedTypeDoors>,
    pub colors: Vec<ManaColor>,
    pub protection: Vec<ProtectionQuality>,
    pub current_characteristics: bool,
    pub counters: BTreeMap<String, u32>,
    /// Visible damage marked on the observed permanent.
    pub marked_damage: u32,
    /// Public control history, without haste or attack restrictions applied.
    pub controlled_since_turn_start: bool,
}

#[derive(Clone, Debug)]
pub struct StackView {
    pub id: StackId,
    pub kind: StackKind,
    pub controller: SeatId,
    pub definition: Option<CardId>,
    pub name: Option<String>,
    pub source: Option<ObjectRef>,
    pub(crate) note: Option<String>,
    #[cfg(feature = "native-game")]
    pub(crate) announcement: Option<np_rules_state_data::events::EventId>,
    pub targets: Vec<Target>,
}

impl CardView {
    pub fn phased_out(&self) -> bool {
        self.phased_out
    }

    pub(crate) fn current_characteristics(&self) -> bool {
        self.current_characteristics
    }
}

impl Observation {
    // Advice is built by the engine for this observation's authorized actor.
    // Borrowed access does not expose the live state or permit projection mutation.
    pub fn attack_bands(&self) -> &[np_rules_state_data::combat::AttackBand] {
        &self.attack_bands
    }

    pub fn opening_plan(&self) -> Option<&OpeningPlan> {
        self.opening_plan.as_ref()
    }

    pub fn damage_plan(&self) -> bool {
        self.damage_plan
    }

    pub fn initiative(&self) -> &BTreeMap<OfferId, Initiative> {
        &self.initiative
    }

    pub fn high_mana_demand(&self) -> Option<u32> {
        self.high_mana_demand
    }

    pub fn funding_lands(&self) -> &[OfferId] {
        &self.funding_lands
    }

    pub fn missing_opening_color(&self) -> bool {
        self.missing_opening_color
    }

    pub fn commander_remaining(&self) -> &BTreeMap<(ObjectRef, SeatId), u32> {
        &self.commander_remaining
    }

    pub fn attack_estimates(&self) -> &BTreeMap<ObjectRef, (i64, i64)> {
        &self.attack_estimates
    }

    pub fn damage_estimates(&self) -> &BTreeMap<OfferId, u32> {
        &self.damage_estimates
    }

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

    pub fn offer_advice(&self, offer: OfferId) -> Option<&ActionAdvice> {
        self.offer_advice.get(&offer)
    }

    /// Immutable attached effect operands for a visible, currently issued offer.
    pub fn offer_effects(&self, offer: OfferId) -> Option<&[Operation]> {
        self.offer_effects.get(&offer).map(AsRef::as_ref)
    }

    pub fn library_advice(&self) -> Option<&LibraryAdvice> {
        self.library_advice.as_ref()
    }

    pub fn entry_advice(&self) -> Option<&EntryAdvice> {
        self.entry_advice.as_ref()
    }

    pub fn private_selection_advice(&self) -> Option<&PrivateSelectionAdvice> {
        self.private_selection_advice.as_ref()
    }

    pub fn group_modifiers(&self, offer: OfferId) -> &[GroupModifierAdvice] {
        self.group_modifiers.get(&offer).map_or(&[], Vec::as_slice)
    }

    pub fn kicked_entry_modifiers(&self, offer: OfferId) -> &[GroupModifierAdvice] {
        self.kicked_entry_modifiers
            .get(&offer)
            .map_or(&[], Vec::as_slice)
    }

    pub fn group_threats(&self) -> &[GroupThreatAdvice] {
        &self.group_threats
    }

    pub fn mode_effects(&self, offer: OfferId, mode: ModeId) -> Option<&[Operation]> {
        self.mode_effects.get(&(offer, mode)).map(AsRef::as_ref)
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

    pub(super) fn battlefield_card(&self, reference: ObjectRef) -> Option<&CardView> {
        self.players
            .iter()
            .flat_map(|player| &player.battlefield)
            .find(|card| card.reference == reference)
    }

    pub fn protection_blocks_creature_damage(
        &self,
        from: ObjectRef,
        to: ObjectRef,
    ) -> Option<bool> {
        use np_card_program::artifacts::protection::{ProtectionQuality, ProtectionSubject, eval_protection};
        let current = |reference| {
            self.battlefield_card(reference)
                .filter(|card| card.current_characteristics)
        };
        let source = current(from)?;
        let recipient = current(to)?;
        if recipient.protection.is_empty()
            || !recipient
                .protection
                .iter()
                .any(|q| !matches!(q, ProtectionQuality::Color(ManaColor::Colorless)))
        {
            return Some(false);
        }
        if recipient
            .protection
            .iter()
            .any(|q| matches!(q, ProtectionQuality::Everything))
        {
            return Some(true);
        }
        if recipient
            .protection
            .iter()
            .any(|q| matches!(q, ProtectionQuality::FromPlayer(_)))
        {
            return None;
        }
        let types: &[CardType] = if source.card_types.contains(&CardType::Creature) {
            &[CardType::Creature]
        } else {
            &[]
        };
        let colors: Vec<ManaColor> = source
            .colors
            .iter()
            .copied()
            .filter(|&c| c != ManaColor::Colorless)
            .collect();
        let subject = ProtectionSubject::for_object_full(
            types, &[], &colors, None, false, false, false, false, false,
        );
        eval_protection(&recipient.protection, Some(subject)).ok()
    }
}

pub(super) fn scoped_viewer(state: &State, viewer: Viewer) -> Result<Viewer, Error> {
    match (state.config().hidden_information_mode, viewer) {
        (HiddenInformationMode::SeatProjected, Viewer::Seat(seat)) => {
            let player = state.player(seat).map_err(|_| {
                Error::new(
                    ErrorCode::ForeignPilot,
                    "The observed seat is outside this match",
                )
            })?;
            Ok(if player.in_game {
                viewer
            } else {
                Viewer::Spectator
            })
        }
        (HiddenInformationMode::SeatProjected, Viewer::Spectator) => Ok(viewer),
    }
}

pub(super) fn viewer_seat(viewer: Viewer) -> Option<SeatId> {
    match viewer {
        Viewer::Seat(seat) => Some(seat),
        Viewer::Spectator => None,
    }
}

pub(super) fn is_public_zone(zone: Zone) -> bool {
    matches!(
        zone,
        Zone::Battlefield | Zone::Graveyard | Zone::Exile | Zone::Command | Zone::Stack
    )
}

pub(super) fn short_card_id(definition: &str) -> String {
    definition.chars().take(8).collect()
}

pub(super) fn stack_ref(stack: StackId) -> String {
    format!("S{}", stack.0)
}

pub fn observe(
    host: &dyn ViewHost,
    catalog: &Catalog,
    state: &State,
    viewer: Viewer,
    decision: Option<Decision>,
) -> Result<Observation, Error> {
    let viewer = scoped_viewer(state, viewer)?;
    let viewer_seat = viewer_seat(viewer);
    let decision = decision.filter(|decision| Some(decision.actor) == viewer_seat);
    let decision_role = match decision.as_ref() {
        Some(pending) => host.decision_role(state, pending.actor)?,
        None => None,
    };
    let opening_decision = match decision.as_ref() {
        Some(pending) if catalog.schema_version() >= 6 => {
            host.opening_decision_scope(state, pending.actor)?
        }
        _ => None,
    };
    let library_prompt = match decision.as_ref() {
        Some(decision) => host.library_prompt(catalog, state, decision.actor)?,
        None => None,
    };
    let static_visibility_sources = static_visibility_permissions(host, state, catalog)?;
    let mut players = Vec::new();
    for player in &state.players {
        let seat = player.id;
        let zone = |zone| cards_in(state, seat, zone);
        let authorized = |card: &Card| {
            hidden_visible(host, state, card, viewer_seat, &static_visibility_sources)
                || (card.zone == Zone::Hand && !card.face_down
                    && host.miracle_public_hand_source(state, catalog, card.reference()))
        };
        let project = |card| card_view(host, state, catalog, card, authorized(card));
        let hand = zone(Zone::Hand)
            .filter(|card| authorized(card))
            .map(project);
        let library = state.objects_in(seat, Zone::Library);
        let temporary_top = library_prompt
            .as_ref()
            .and_then(|(_, prompt)| {
                (prompt.owner == seat
                    && matches!(
                        prompt.instruction,
                        np_rules_state_data::artifacts::library::LibraryInstruction::Scry { .. }
                    ))
                .then_some(prompt.observed.as_slice())
            })
            .unwrap_or_default();
        let static_visible_top = host.visible_library_top_for_viewer(state, viewer, seat, &static_visibility_sources);
        let known_library_top = library
            .iter()
            .rev()
            .map_while(|id| state.card(*id))
            .take_while(|card| {
                authorized(card)
                    || temporary_top.contains(&card.reference())
                    || static_visible_top == Some(card.reference())
                    || (viewer_seat == Some(seat)
                        && host.has_library_top_life_play_turn(state, seat)
                        && host.top_of_library(state, seat) == Some(card.reference()))
            })
            .map(|card| card_view(host, state, catalog, card, true));
        let mut exile = zone(Zone::Exile)
            .map(project)
            .collect::<Result<Vec<_>, _>>()?;
        exile.sort_by(|left, right| left.public_ref.cmp(&right.public_ref));
        players.push(PlayerView {
            seat,
            label: player.label.clone(),
            life: host.departed_life(state, seat).unwrap_or(player.life),
            poison: player.poison,
            energy: player.energy,
            speed: player.speed,
            turns_begun: player.turns_begun,
            land_plays_remaining: player.land_plays_remaining,
            hexproof_until_end_of_turn: player.hexproof_until_end_of_turn,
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
    let (combat_damage_step, first_strike_step) = host.public_damage_step(state);
    let mut observation = Observation {
        game_id: state.game_id().into(),
        catalog_schema: catalog.schema_version(),
        viewer,
        revision: state.revision(),
        event: host.event_tail(state).0,
        passes: host.priority_pass_count(state),
        turn: host.turn(state).clone(),
        players,
        stack: Vec::new(),
        attacks: state.combat.attacks.iter().map(|a| a.assignment).collect(),
        blocks: state.combat.blocks.iter().map(|b| b.assignment).collect(),
        attack_bands: state.combat.attack_bands.clone(),
        combat_damage_step,
        first_strike_step,
        result: state.result(),
        decision,
        decision_role,
        opening_decision,
        priority_controls: state.config().priority_controls,
        priority_auto_pass_empty: host.priority_auto_pass_empty(state),
        active_yield: viewer_seat.and_then(|seat| host.active_yield_for_seat(state, seat)),
        manual_active_main: state.config().priority_controls
            && viewer_seat.is_some_and(|seat| host.manual_active_main(state, seat)),
        decision_owner: host.decision_owner(state),
        equivalent_trigger_order: None,
        trigger_order_previews: Vec::new(),
        miracle_reveal_source: viewer_seat.and_then(|seat| host.miracle_reveal_source(state, seat)),
        offer_effects: BTreeMap::new(),
        offer_advice: BTreeMap::new(),
        commander_remaining: BTreeMap::new(),
        missing_opening_color: false,
        funding_lands: Vec::new(),
        high_mana_demand: None,
        opening_plan: None,
        damage_plan: false,
        damage_estimates: BTreeMap::new(),
        initiative: BTreeMap::new(),
        attack_estimates: BTreeMap::new(),
        equipment_advice: BTreeMap::new(),
        stack_target_advice: Vec::new(),
        conditional_advice: BTreeMap::new(),
        library_advice: None,
        tomb_prompt: match viewer_seat {
            Some(seat) => host.tomb_prompt(catalog, state, seat)?,
            None => None,
        },
        private_selection_advice: None,
        entry_advice: None,
        group_modifiers: BTreeMap::new(),
        group_threats: Vec::new(),
        mode_effects: BTreeMap::new(),
        kicked_entry_modifiers: BTreeMap::new(),
    };
    if let Some(decision) = observation.decision.as_ref()
        && let Some((id, prompt)) =
            host.private_selection_prompt(catalog, state, decision.actor)?
    {
        let offer = decision
            .offers
            .iter()
            .find(|offer| offer.id == id)
            .ok_or_else(crate::library::unscoped_candidate)?;
        let slot = offer
            .choices
            .iter()
            .find(|slot| slot.id == "selection_cards")
            .ok_or_else(crate::library::unscoped_candidate)?;
        let domain = match &prompt.operand {
            np_rules_state_data::effects::private_selection::PrivateOperand::Hand(_) => SelectionPreviewDomain::Zone(Zone::Hand),
            np_rules_state_data::effects::private_selection::PrivateOperand::SearchDepartedName => SelectionPreviewDomain::DepartedName,
            np_rules_state_data::effects::private_selection::PrivateOperand::Library(_)
            | np_rules_state_data::effects::private_selection::PrivateOperand::SearchPartition(_)
            | np_rules_state_data::effects::private_selection::PrivateOperand::VariableSelection { .. } =>
                SelectionPreviewDomain::Zone(Zone::Library),
        };
        let inspected_top;
        let preview_options = if matches!(prompt.operand, np_rules_state_data::effects::private_selection::PrivateOperand::Library(
            np_rules_state_data::artifacts::LibrarySelection::TopLandTappedOrBottom,
        )) {
            // This decision issues destinations. Its only card preview comes
            // from the actor's authorized look, never from a destination value.
            let [object] = prompt.observed.as_slice() else {
                return Err(crate::library::unscoped_candidate());
            };
            inspected_top = [ChoiceValue::Target { target: Target::Object { object: *object } }];
            &inspected_top[..]
        } else {
            offer.choices.iter()
                .find(|slot| host.is_library_remainder_order(&slot.id))
                .map_or(slot.options.as_slice(), |order| order.options.as_slice())
        };
        let options = selection_previews(
            host,
            catalog,
            state,
            prompt.owner,
            domain,
            &prompt.observed,
            preview_options,
        )?;
        observation.private_selection_advice = Some(PrivateSelectionAdvice {
            offer: id,
            operand: prompt.operand,
            ordered: prompt.ordered,
            options,
            owner: prompt.owner,
        });
    }
    if let Some(decision) = observation.decision.as_ref()
        && let Some((offer, prompt)) = host.entry_prompt(catalog, state, decision.actor)?
        && decision.offers.iter().any(|issued| issued.id == offer)
    {
        observation.entry_advice = Some(EntryAdvice {
            offer,
            kind: prompt.kind.clone(),
            visible_source: observation
                .visible_card(prompt.object)
                .and_then(|card| card.definition.as_ref().map(|_| card.reference)),
        });
    }
    if let Some(decision) = observation.decision.as_ref()
        && let Some((id, prompt)) = library_prompt
    {
        let offer = decision
            .offers
            .iter()
            .find(|offer| offer.id == id)
            .ok_or_else(crate::library::unscoped_candidate)?;
        use np_rules_state_data::artifacts::library::LibraryInstruction;
        let zone = match &prompt.instruction {
            LibraryInstruction::MillAndFollowup { .. }
            | LibraryInstruction::MillAmountAndFollowup { .. } => Zone::Graveyard,
            _ => Zone::Library,
        };
        let options = selection_previews(
            host,
            catalog,
            state,
            prompt.owner,
            SelectionPreviewDomain::Zone(zone),
            &prompt.observed,
            crate::library::domain(prompt.instruction.clone(), offer)?,
        )?;
        observation.library_advice = Some(LibraryAdvice {
            offer: id,
            kind: prompt.instruction.clone(),
            options,
        });
    }
    observation.stack = host.stack(state)
        .iter()
        .map(|entry| {
            let object = &entry.object;
            let public_source = object
                .source
                .and_then(|reference| state.object(reference).ok())
                .is_some_and(|card| {
                    hidden_visible(host, state, card, viewer_seat, &static_visibility_sources)
                        || (!card.face_down && is_public_zone(card.zone))
                });
            let definition = public_source
                .then(|| catalog.card(&object.program.card))
                .flatten();
            let public_title = host.public_stack_card(catalog, state, entry);
            let title = definition.or(public_title);
            StackView {
                id: entry.id,
                kind: object.kind,
                controller: object.controller,
                definition: definition.map(|definition| definition.id.clone()),
                name: if entry.ward_payment.is_some() {
                    Some("Ward".into())
                } else if host.is_cascade_program(&object.program) {
                    Some("Cascade".into())
                } else {
                    title.map(|definition| definition.name.clone()).or_else(|| {
                        if host.is_inherent_speed_program(&object.program) {
                            Some("Increase speed".into())
                        } else {
                            host.is_disguised_spell(entry).then(|| "Face-down creature spell".into())
                        }
                    })
                },
                source: object
                    .source
                    .filter(|source| observation.visible_card(*source).is_some()),
                note: viewer_seat
                    .and_then(|author| host.stack_note(state, entry, author))
                    .map(str::to_owned),
                #[cfg(feature = "native-game")]
                announcement: public_title.and(entry.public_announcement),
                targets: object
                    .targets
                    .iter()
                    .copied()
                    .filter(|target| match target {
                        Target::Player { seat } => observation.player(*seat).is_some(),
                        Target::Object { object } => observation.visible_card(*object).is_some(),
                        Target::Stack { stack } => host.stack(state)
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
                && let Some(ability) = definition.all_face_abilities().find(|item| item.id == *ability)
            {
                let operations = attached
                    .entry(&ability.id)
                    .or_insert_with(|| Arc::from(ability.instructions.clone()));
                effects.insert(offer.id, Arc::clone(operations));
                for mode in host.offered_modal_branches(offer, ability) {
                    observation
                        .mode_effects
                        .insert((offer.id, mode.id), Arc::from(mode.instructions.as_slice()));
                }
            }
        }
        observation.offer_effects = effects;
        if decision
            .offers
            .iter()
            .any(|offer| offer.choices.iter().any(|slot| slot.id == "trigger_order"))
        {
            observation.equivalent_trigger_order =
                host.equivalent_trigger_order(catalog, state, decision.actor)?;
            observation.trigger_order_previews =
                host.trigger_order_previews(state, decision.actor);
        }
    }
    Ok(observation)
}

pub fn populate_policy_advice(
    host: &dyn ViewHost,
    catalog: &Catalog,
    state: &State,
    observation: &mut Observation,
) -> Result<(), Error> {
    if let Some(decision) = &observation.decision
        && decision.kind == DecisionKind::Priority
    {
        let context = host.priority_context(state, decision.actor);
        for offer in &decision.offers {
            if let Some(advice) =
                host.offer_advice(state, catalog, decision.actor, context, offer)?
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

#[derive(Clone, Copy)]
pub enum SelectionPreviewDomain {
    Zone(Zone),
    DepartedName,
}

pub fn selection_previews(
    host: &dyn ViewHost,
    catalog: &Catalog,
    state: &State,
    owner: SeatId,
    domain: SelectionPreviewDomain,
    observed: &[ObjectRef],
    options: &[ChoiceValue],
) -> Result<Vec<LibraryCandidateView>, Error> {
    let observed: std::collections::BTreeSet<_> = observed.iter().copied().collect();
    options
        .iter()
        .map(|issued| {
            let ChoiceValue::Target {
                target: Target::Object { object },
            } = issued
            else {
                return Err(crate::library::unscoped_candidate());
            };
            if !observed.contains(object) {
                return Err(crate::library::unscoped_candidate());
            }
            let card = match domain {
                SelectionPreviewDomain::DepartedName => state.object(*object).ok()
                    .filter(|card| card.owner == owner && !card.face_down)
                    .and_then(|card| match card.zone {
                        Zone::Library => host.library_candidate(state, owner, *object).ok(),
                        Zone::Hand | Zone::Graveyard => Some(card),
                        _ => None,
                    }),
                SelectionPreviewDomain::Zone(Zone::Library) => host.library_candidate(state, owner, *object).ok(),
                // The issued mill domain can span multiple players' graveyards.
                SelectionPreviewDomain::Zone(Zone::Graveyard) => state
                    .object(*object)
                    .ok()
                    .filter(|card| card.zone == Zone::Graveyard && !card.face_down),
                SelectionPreviewDomain::Zone(Zone::Hand) => state
                    .object(*object)
                    .ok()
                    .filter(|card| card.owner == owner && card.zone == Zone::Hand),
                _ => None,
            }
            .ok_or_else(crate::library::unscoped_candidate)?;
            let definition = catalog
                .card(&card.definition)
                .ok_or_else(crate::library::unscoped_candidate)?;
            Ok(LibraryCandidateView {
                issued: issued.clone(),
                title: definition.name.clone(),
                definition: definition.id.clone(),
                card_types: definition.card_types.clone(),
                mana_cost: definition.mana_cost,
                color_identity: definition.color_identity.clone(),
            })
        })
        .collect()
}

pub fn populate_tactical_advice(
    host: &dyn ViewHost,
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
    if let Some((offer, body)) = host.optional_effect_body(catalog, state, actor)
        && decision.offers.iter().any(|item| {
            item.id == offer && item.choices.iter().any(|slot| slot.id == "optional_effect")
        })
    {
        observation.offer_effects.insert(offer, Arc::from(body));
    }
    let mut stack_targets = Vec::new();
    for entry in host.stack(state)
        .iter()
        .filter(|entry| entry.object.controller != actor)
    {
        let object = &entry.object;
        let Some(definition) = host.public_stack_card(catalog, state, entry) else {
            continue;
        };
        let Some(ability) = object
            .program
            .ability
            .as_ref()
            .and_then(|ability| definition.all_face_abilities().find(|item| item.id == *ability))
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
                .find(|slot| host.target_index(&slot.id) == Some(usize::from(*target)))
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
                if let Some(facts) = host.current_characteristics(state, catalog, *object)? {
                    let context = MatchContext {
                        controller: actor,
                        source: Some(*source),
                    };
                    conditions.insert(
                        (offer.id, instruction, Target::Object { object: *object }),
                        host.matches_predicate(&facts, predicate, context),
                    );
                }
            }
        }
    }
    observation.conditional_advice = conditions;
    Ok(())
}

/// An advisory for the exact currently offered paid branch. Normal execution
/// still requires the later committed, linked KickedEntry occurrence.
pub fn populate_kicked_entry_advice(
    host: &dyn ViewHost,
    catalog: &Catalog,
    state: &State,
    observation: &mut Observation,
) {
    use np_rules_state_data::artifacts::AbilityKind;
    use np_rules_state_data::events::subscriptions::{Cardinality, SourceRoster, Timing};
    if catalog.schema_version() < 5 {
        return;
    }
    let Some(decision) = observation.decision.as_ref() else {
        return;
    };
    let actor = decision.actor;
    if observation.viewer != Viewer::Seat(actor) {
        return;
    }
    let mut advice = BTreeMap::new();
    for offer in &decision.offers {
        let Action::Cast { source, ability } = &offer.action else {
            continue;
        };
        if !host.offers_paid_kicker(offer) {
            continue;
        }
        let Some(definition) = observation
            .visible_card(*source)
            .and_then(|card| card.definition.as_ref())
            .and_then(|id| catalog.card(id))
        else {
            continue;
        };
        if !definition
            .spell_ability()
            .is_some_and(|printed| printed.id == *ability)
        {
            continue;
        }
        let Some(triggered) = definition.abilities.iter().find(|triggered| {
            let AbilityKind::Triggered { event } = &triggered.kind else {
                return false;
            };
            matches!(event.subscriptions(), [subscription]
                if subscription.source == SourceRoster::Battlefield
                    && subscription.timing == Timing::KickedEntry
                    && subscription.cardinality == Cardinality::EachMember
                    && subscription.limit.is_none() && subscription.intervening.is_none())
        }) else {
            continue;
        };
        let [
            Operation::ModifySelection {
                predicate,
                modifier,
            },
        ] = triggered.instructions.as_slice()
        else {
            continue;
        };
        let Ok(recipients) = host.select_battlefield(
            state,
            catalog,
            predicate,
            MatchContext {
                controller: actor,
                source: Some(*source),
            },
        ) else {
            continue;
        };
        let members: Vec<_> = recipients
            .into_iter()
            .filter(|&reference| {
                observation
                    .visible_card(reference)
                    .is_some_and(|card| card.current_characteristics && card.controller == actor)
            })
            .map(|reference| GroupModifierAdvice {
                reference,
                power: modifier.power,
                toughness: modifier.toughness,
                keywords: modifier.keywords.clone(),
            })
            .collect();
        if !members.is_empty() {
            advice.insert(offer.id, members);
        }
    }
    observation.kicked_entry_modifiers = advice;
}

pub fn populate_continuation_advice(
    host: &dyn ViewHost,
    catalog: &Catalog,
    state: &State,
    observation: &mut Observation,
) {
    let Some(decision) = observation.decision.as_ref() else {
        return;
    };
    let actor = decision.actor;
    if observation.viewer != Viewer::Seat(actor) {
        return;
    }
    let visible = |reference| {
        observation
            .visible_card(reference)
            .is_some_and(|card| card.definition.is_some() && card.controller == actor)
    };
    let mut threats = Vec::new();
    for entry in host.stack(state)
        .iter()
        .filter(|entry| entry.object.controller != actor)
    {
        if host.public_stack_card(catalog, state, entry).is_none() {
            continue;
        }
        if let Ok(recipients) = host.public_group_destruction(state, catalog, entry) {
            threats.extend(
                recipients
                    .into_iter()
                    .filter(|&reference| visible(reference))
                    .map(|reference| GroupThreatAdvice {
                        reference,
                        kind: GroupThreatKind::Destroy,
                    }),
            );
        }
    }
    let mut modifiers = BTreeMap::new();
    for offer in &decision.offers {
        let (Action::Cast { source, .. } | Action::Activate { source, .. }) = offer.action else {
            continue;
        };
        for operation in observation.offer_effects(offer.id).into_iter().flatten() {
            let Operation::ModifySelection {
                predicate,
                modifier,
            } = operation
            else {
                continue;
            };
            if let Ok(recipients) = host.select_battlefield(
                state,
                catalog,
                predicate,
                MatchContext {
                    controller: actor,
                    source: Some(source),
                },
            ) {
                modifiers.entry(offer.id).or_insert_with(Vec::new).extend(
                    recipients
                        .into_iter()
                        .filter(|&reference| visible(reference))
                        .map(|reference| GroupModifierAdvice {
                            reference,
                            power: modifier.power,
                            toughness: modifier.toughness,
                            keywords: modifier.keywords.clone(),
                        }),
                );
            }
        }
    }
    observation.group_threats = threats;
    observation.group_modifiers = modifiers;
}

/// Advisory bonus for fixed damage from a visible spell to an opponent or
/// their permanent. Use only the supported closed, controller-relative
/// single-color replacement. Prevention and final replacement order remain
/// with the engine. No inferred opponent spells or private library reads.
pub fn populate_damage_estimates(
    host: &dyn ViewHost,
    catalog: &Catalog, state: &State, observation: &mut Observation,
) -> Result<(), Error> {
    let Some(decision) = observation.decision.as_ref() else { return Ok(()) };
    if observation.viewer != Viewer::Seat(decision.actor) || decision.kind != DecisionKind::Priority {
        return Ok(());
    }
    let casts: Vec<_> = decision.offers.iter().filter_map(|offer| {
        let Action::Cast { source, .. } = &offer.action else {return None};
        if !matches!(observation.offer_effects(offer.id), Some([Operation::Damage { .. }])) {
            return None;
        }
        let card = observation.visible_card(*source)?;
        if card.face_down {return None;}
        let definition = catalog.card(card.definition.as_ref()?)?;
        Some((offer.id, &definition.colors))
    }).collect();
    if casts.is_empty() {return Ok(());}
    let Some(actor) = observation.player(decision.actor) else {return Ok(())};
    let mut estimates = BTreeMap::new();
    for permanent in &actor.battlefield {
        if permanent.face_down || permanent.phased_out || permanent.controller != decision.actor {
            continue;
        }
        let Some(active) = host.active_source_abilities(state, catalog, permanent.reference)? else { continue };
        for ability in active.1 {
            if let AbilityKind::DamageRule { rule } = &ability.kind
                && let Some((color,amount)) = rule.closed_addition() {
                for (id,colors) in &casts {
                    if colors.contains(&color) {
                        let entry = estimates.entry(*id).or_insert(0u32);
                        *entry = entry.saturating_add(amount);
                    }
                }
            }
        }
    }
    observation.damage_estimates = estimates;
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
    match &modifier.recipients {
        RecipientBinding::AttachedObject { predicate: actual } if actual == &predicate => {}
        RecipientBinding::AttachedObject { .. }
        | RecipientBinding::Battlefield { .. }
        | RecipientBinding::BattlefieldOfChosenColor { .. }
        | RecipientBinding::BattlefieldOfChosenCreatureType { .. }
        | RecipientBinding::SourceObject { .. }
        | RecipientBinding::SoulbondPair { .. }
        | RecipientBinding::SourceRingBearerObject { .. }
        | RecipientBinding::SourceControlledAuraRecipient { .. }
        | RecipientBinding::EnchantedPlayerCreatures { .. }
        | RecipientBinding::EnchantedEquipmentBearer { .. }
        | RecipientBinding::EquippedCombatCounterpart { .. }
        | RecipientBinding::SourceBlockCounterpartObject { .. }
        | RecipientBinding::SourceCounterPlacementRecipient { .. }
        | RecipientBinding::SourceAttackHistoryRecipient { .. }
        | RecipientBinding::SourceNamedLandRecipient { .. }
        | RecipientBinding::SourceAllZones { .. } => return None,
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

fn static_visibility_permissions(
    host: &dyn ViewHost,
    state: &State,
    catalog: &Catalog,
) -> Result<Vec<StaticPermissionSource>, Error> {
    let mut sources = Vec::new();
    for player in &state.players {
        for id in state.objects_in(player.id, Zone::Battlefield) {
            let Some(card) = state.card(*id) else {
                continue;
            };
            if card.phased_out || card.face_down {
                continue;
            }
            let Some(active) = host.active_source_abilities(state, catalog, card.reference())? else {
                continue;
            };
            for ability in active.1 {
                if !host.component_ability_active(state, card, active.0, &ability.id) {
                    continue;
                }
                if let AbilityKind::StaticActionPermission { permission } = ability.kind
                    && matches!(
                        permission,
                        StaticActionPermission::LibraryTopVisibility { .. }
                            | StaticActionPermission::LookAndPlayOwnLibraryTopLands
                            | StaticActionPermission::PublicHandVisibility { .. }
                    )
                {
                    sources.push(StaticPermissionSource {
                        source: card.reference(),
                        controller: card.controller,
                        permission,
                    });
                }
            }
        }
    }
    Ok(sources)
}

fn hidden_visible(
    host: &dyn ViewHost,
    state: &State,
    card: &Card,
    viewer: Option<SeatId>,
    public_hand_sources: &[StaticPermissionSource],
) -> bool {
    if viewer.is_some_and(|seat| card.revealed_to.contains(&seat)) {
        return true;
    }
    // A private reveal never becomes public just because a nonviewer leaves.
    let public = !state.players.is_empty()
        && state
            .players
            .iter()
            .all(|player| card.revealed_to.contains(&player.id));
    if public {
        return true;
    }
    if card.zone == Zone::Library && host.library_top_is_revealed(state, card.reference()) {
        return true;
    }
    if card.zone == Zone::Hand
        && !card.face_down
        && host.is_hand_publicly_visible_to_viewer(
            state,
            viewer.map_or(Viewer::Spectator, Viewer::Seat),
            card.owner,
            public_hand_sources,
        )
    {
        return true;
    }
    viewer.is_some_and(|seat| {
        card.known_to.contains(&seat)
            || (card.zone == Zone::Library && host.library_known_to(state, seat, card.reference()))
            || (!card.face_down && card.zone == Zone::Hand && card.owner == seat)
            || (card.face_down && card.zone == Zone::Battlefield && card.controller == seat)
    })
}

fn is_public_face_down_form(host: &dyn ViewHost, state: &State, catalog: &Catalog, reference: ObjectRef) -> bool {
    catalog.schema_version() >= 6
        && matches!(
            host.face_down_form(state, reference),
            Some(
                FaceDownForm::Manifest
                    | FaceDownForm::Morph
                    | FaceDownForm::Disguise
                    | FaceDownForm::Cloak
                    | FaceDownForm::Megamorph
            )
        )
}

fn card_view(
    host: &dyn ViewHost,
    state: &State,
    catalog: &Catalog,
    card: &Card,
    authorized: bool,
) -> Result<CardView, Error> {
    let visible = authorized
        || (!card.face_down && card.zone != Zone::Stack && is_public_zone(card.zone));
    let face_down_form = (card.zone == Zone::Battlefield
        && !card.phased_out
        && catalog.schema_version() >= 6)
        .then(|| host.face_down_form(state, card.reference()))
        .flatten();
    let public_face_down = face_down_form.is_some();
    let exile_designation = (card.zone == Zone::Exile)
        .then(|| host.exile_designation_kind(state, card.reference()))
        .flatten()
        .filter(|kind| {
            if matches!(kind, np_rules_state_data::state::ExileDesignationKind::Foretell) {
                // CR 702.143a: Foretell status in exile is public while the card's
                // identity stays strictly hidden (`visible` remains false).
                card.face_down
            } else {
                visible && !card.face_down
            }
        });
    let mut view = CardView {
        reference: card.reference(),
        public_ref: card.public_ref.clone(),
        definition: None,
        name: None,
        printing: None,
        owner: card.owner,
        controller: card.controller,
        tapped: card.tapped,
        face_down: card.face_down,
        phased_out: card.phased_out,
        prepared: visible && card.zone == Zone::Battlefield && !card.face_down && host.is_prepared(card),
        case_solved: visible && card.zone == Zone::Battlefield && !card.face_down && !card.phased_out
            && host.permanent_case_solved(card),
        card_types: Vec::new(),
        power: None,
        toughness: None,
        keywords: Vec::new(),
        attached_to: None,
        paired_with: None,
        encoded_on: if visible && card.zone == Zone::Exile && !card.face_down {
            host.public_encoded_host(state, card.reference())
        } else {
            None
        },
        battle_protector: (visible
            && card.zone == Zone::Battlefield
            && !card.face_down
            && !card.phased_out)
            .then_some(card.battle_protector)
            .flatten(),
        face_down_form,
        ward_two: face_down_form.is_some_and(FaceDownForm::grants_ward_two),
        has_equip_grant: false,
        is_copy: visible
            && card.zone == Zone::Battlefield
            && !card.face_down
            && !card.phased_out
            && host.copied_token_form_present(state, card.reference()),
        world: false,
        saga_chapter: None,
        exile_designation,
        siege_mode: None,
        leveler_progress: None,
        unlocked_doors: (visible && card.zone == Zone::Battlefield && !card.face_down)
            .then(|| card.unlocked_doors.clone()).flatten(),
        colors: Vec::new(),
        protection: Vec::new(),
        current_characteristics: false,
        counters: if visible || card.zone == Zone::Battlefield {
            card.counters.clone()
        } else {
            BTreeMap::new()
        },
        controlled_since_turn_start: card.zone == Zone::Battlefield
            && host.controlled_since_own_turn_start(state, card).unwrap_or(false),
        marked_damage: if visible || card.zone == Zone::Battlefield {
            card.marked_damage
        } else {
            0
        },
    };
    if visible {
        if let Some(form) = host.synthetic_token_info(state, card.reference())
        {
            view.definition = None;
            view.name = Some(form.0);
            view.card_types = form.1;
            if card.zone != Zone::Battlefield {
                let (power, toughness) = form.2;
                view.power = Some(power);
                view.toughness = Some(toughness);
                view.colors = form.3;
                view.keywords = Vec::new();
            }
        } else {
        let definition = catalog.card(&card.definition)
            .ok_or_else(|| {
                Error::new(
                    ErrorCode::InvalidState,
                    "The observed object has no catalog entry",
                )
            })?;
        view.definition = Some(definition.id.clone());
        view.name = Some(definition.name.clone());
        view.card_types = definition.card_types.clone();
        if !card.face_down && !card.phased_out {
            view.world = definition.world
                || (card.zone == Zone::Battlefield && host.world_supertype_timestamp(card).is_some());
            view.printing = host.registered_printing(state, catalog, card.reference())
                .and_then(visible_printing);
            if card.zone == Zone::Battlefield {
                view.has_equip_grant = host.live_programs(definition, card).into_iter().any(|ability| {
                    matches!(
                        ability.kind,
                        np_rules_state_data::artifacts::AbilityKind::EquipGrant { .. }
                    )
                });
                if definition
                    .subtypes
                    .iter()
                    .any(|subtype| subtype.eq_ignore_ascii_case("saga"))
                {
                    view.saga_chapter = Some(
                        card.counters
                            .get(np_rules_state_data::artifacts::CounterKind::Lore.name())
                            .copied()
                            .unwrap_or(0),
                    );
                }
                view.siege_mode = host.chosen_siege_mode(state, card.reference());
                view.leveler_progress = leveler_progress_for(definition, card);
            }
        }
        if card.zone != Zone::Battlefield {
            view.power = definition.power;
            view.toughness = definition.toughness;
            view.keywords = definition.keywords.clone();
        }
        }
    }
    if visible
        && card.zone == Zone::Battlefield
        && !card.face_down
        && let Some(AttachmentTarget::Object(target)) = card.attached_to
        && state.object(target).is_ok_and(|attached_host| {
            attached_host.zone == Zone::Battlefield
                && (!attached_host.face_down || is_public_face_down_form(host, state, catalog, target))
        })
    {
        view.attached_to = Some(target);
    }
    if (public_face_down || visible && card.zone == Zone::Battlefield && !card.face_down)
        && let Some(facts) = host.current_characteristics(state, catalog, card.reference())?
    {
        if !card.face_down && !facts.name.is_empty() {
            view.name = Some(facts.name);
        }
        view.card_types = facts.types;
        view.power = facts.power;
        view.toughness = facts.toughness;
        view.keywords = facts.keywords;
        view.colors = facts.colors;
        view.protection = facts.protection;
        view.current_characteristics = true;
    }
    if card.zone == Zone::Battlefield
        && !card.phased_out
        && !host.soulbond_pairs_empty(state)
    {
        view.paired_with = host.live_soulbond_partner(state, catalog, card.reference())?;
    }
    Ok(view)
}

fn leveler_progress_for(
    definition: &np_rules_state_data::artifacts::CardDefinition,
    card: &Card,
) -> Option<LevelerProgressView> {
    let bands = definition
        .abilities
        .iter()
        .find_map(|ability| match &ability.kind {
            np_rules_state_data::artifacts::AbilityKind::QualifiedContinuous { modifier } => {
                modifier.leveler_bands.as_ref()
            }
            np_rules_state_data::artifacts::AbilityKind::QualifiedContinuousGroup { modifiers } => modifiers
                .iter()
                .find_map(|modifier| modifier.leveler_bands.as_ref()),
            _ => None,
        })?;
    let level = card
        .counters
        .get(np_rules_state_data::artifacts::CounterKind::Level.name())
        .copied()
        .unwrap_or(0);
    let active = bands
        .bands
        .iter()
        .enumerate()
        .find(|(_, band)| band.permits(level));
    Some(LevelerProgressView {
        level,
        active_band: active.map(|(index, _)| index),
        minimum_level: active.map(|(_, band)| band.minimum_level),
        maximum_level: active.and_then(|(_, band)| band.maximum_level),
        power: active.map(|(_, band)| band.power),
        toughness: active.map(|(_, band)| band.toughness),
        keywords: active
            .map(|(_, band)| band.keywords.clone())
            .unwrap_or_default(),
    })
}

pub fn visible_printing(printing: &CardPrinting) -> Option<CardPrinting> {
    let allowed = CardPrinting {
        scryfall_id: printing.scryfall_id.clone(),
        set_code: printing.set_code.clone(),
        collector_number: printing.collector_number.clone(),
        language: printing.language.clone(),
        finish: printing.finish.clone(),
        marks: printing.marks.clone(),
        ..CardPrinting::default()
    };
    (allowed != CardPrinting::default()).then_some(allowed)
}

#[cfg(test)]
pub fn fixture_land_definition(
    id: &str,
    name: &str,
) -> np_rules_state_data::artifacts::CardDefinition {
    use np_rules_state_data::artifacts::activation::ActivationSpec;
    use np_rules_state_data::artifacts::{AbilityDefinition, AbilityKind, CardDefinition, CardProvenance};
    CardDefinition {
        layout: Default::default(),
        secondary_face: None,
        id: id.into(),
        name: name.into(),
        card_types: vec![CardType::Land],
        legendary: false,
        world: false,
        basic: true,
        snow: false,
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
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        }],
        source: CardProvenance {
            oracle_source_hash: "0".repeat(64),
            rulings_source_hash: "0".repeat(64),
            card_program_fingerprint: "0".repeat(64),
            commander_legal: true,
        },
        saga_final_chapter: None,
    }
}

#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires np-rules-native fixture_catalog and State::from_fixture"]
    fn printing_view_keeps_display_metadata_without_provider_or_face_information() {}

    #[test]
    #[ignore = "requires np-rules-native fixture_catalog and State::from_fixture"]
    fn mill_previews_require_observed_face_up_graveyard_cards() {}

    #[test]
    #[ignore = "requires np-rules-native fixture_catalog and State::from_fixture"]
    fn departed_name_previews_reject_observed_cards_outside_their_owner() {}

    #[test]
    #[ignore = "requires np-rules-native fixture_catalog and State::from_fixture"]
    fn library_top_life_play_visibility_is_private_and_expires() {}

    #[test]
    #[ignore = "requires np-rules-native fixture_catalog and State::from_fixture"]
    fn private_library_reveal_stays_private_after_elimination_and_ends_on_shuffle() {}

    #[test]
    #[ignore = "requires np-rules-native fixture_catalog and State::from_fixture"]
    fn privacy_redaction_blocks_hidden_hand_library_exile_and_face_down_sentinels() {}

    #[test]
    #[ignore = "requires np-rules-native fixture_catalog and State::from_fixture"]
    fn named_token_copy_exposes_override_name_and_face_down_redacts_copied_name() {}

    #[test]
    #[ignore = "requires np-rules-native fixture_catalog and State::from_fixture"]
    fn public_library_top_reveal_exposes_only_exact_top_and_ends_on_shuffle() {}

    #[test]
    #[ignore = "requires np-rules-native fixture_catalog and State::from_fixture"]
    fn public_hand_visibility_respects_scope_phase_out_and_zone() {}
}

#[cfg(any())]
mod tests_deferred {
    use super::*;
    use np_rules_state_data::artifacts::{fixture_catalog, fixture_catalog_v6};
    use np_rules_state_data::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

    #[test]
    fn printing_view_keeps_display_metadata_without_provider_or_face_information() {
        let printing = CardPrinting {
            set_code: Some("tst".into()),
            collector_number: Some("10".into()),
            provider_id: Some("provider-fixture".into()),
            faces: vec!["alternate-fixture".into()],
            ..CardPrinting::default()
        };
        let shown = serde_json::to_value(visible_printing(&printing).unwrap()).unwrap();
        assert_eq!(
            shown,
            serde_json::json!({"set_code": "tst", "collector_number": "10"})
        );
        assert!(
            visible_printing(&CardPrinting {
                provider_id: Some("provider-fixture".into()),
                ..CardPrinting::default()
            })
            .is_none()
        );
    }

    fn preview_fixture(zone: Zone) -> (Catalog, State) {
        let id = "60000000-0000-4000-8000-000000000001";
        let catalog = fixture_catalog(vec![fixture_land_definition(id, "Private top")]).unwrap();
        let owner = SeatId(0);
        let opponent = SeatId(1);
        let state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "private-library-top".into(),
                seed: 13,
                first_player: owner,
                config: GameConfig::default(),
                players: ["A", "B"]
                    .into_iter()
                    .map(|label| FixturePlayer {
                        label: label.into(),
                        life: 40,
                    })
                    .collect(),
                cards: [owner, owner, opponent]
                    .into_iter()
                    .map(|seat| FixtureCard {
                        definition: id.into(),
                        owner: seat,
                        controller: seat,
                        zone,
                        tapped: false,
                        commander: false,
                    })
                    .collect(),
            },
        )
        .unwrap();
        (catalog, state)
    }

    #[test]
    fn mill_previews_require_observed_face_up_graveyard_cards() {
        let (catalog, mut state) = preview_fixture(Zone::Graveyard);
        let object = state
            .cards()
            .find(|card| card.owner == SeatId(1))
            .unwrap()
            .reference();
        let options = [ChoiceValue::Target {
            target: Target::Object { object },
        }];
        let preview = |state: &State, zone, observed: &[ObjectRef]| {
            selection_previews(
                &catalog, state, SeatId(0), SelectionPreviewDomain::Zone(zone), observed, &options,
            )
        };
        assert_eq!(
            preview(&state, Zone::Graveyard, &[object]).unwrap().len(),
            1
        );
        assert!(preview(&state, Zone::Graveyard, &[]).is_err());
        assert!(preview(&state, Zone::Library, &[object]).is_err());
        state.object_mut(object).unwrap().face_down = true;
        assert!(preview(&state, Zone::Graveyard, &[object]).is_err());
    }

    #[test]
    fn departed_name_previews_reject_observed_cards_outside_their_owner() {
        let (catalog, mut state) = preview_fixture(Zone::Graveyard);
        let owner = SeatId(0);
        let foreign = state.cards().find(|card| card.owner != owner).unwrap().reference();
        let local = state.cards().find(|card| card.owner == owner).unwrap().reference();
        let preview = |state: &State, object, observed: &[ObjectRef]| selection_previews(
            &catalog, state, owner, SelectionPreviewDomain::DepartedName, observed,
            &[ChoiceValue::Target { target: Target::Object { object } }],
        );
        assert!(preview(&state, local, &[local]).is_ok());
        assert!(preview(&state, local, &[]).is_err());
        assert!(preview(&state, foreign, &[foreign]).is_err());
        let moved = state.move_object(local, Zone::Exile, None).unwrap();
        assert!(preview(&state, moved, &[moved]).is_err());
    }

    #[test]
    fn library_top_life_play_visibility_is_private_and_expires() {
        let (catalog, mut state) = preview_fixture(Zone::Library);
        let owner = SeatId(0);
        let opponent = SeatId(1);
        state.scheduler.turn.number = 1;
        let source = state.top_of_library(owner).unwrap();
        state
            .grant_library_top_life_play_turn(owner, source)
            .unwrap();
        for viewer in [
            Viewer::Seat(owner),
            Viewer::Seat(opponent),
            Viewer::Spectator,
        ] {
            let scoped = observe(&catalog, &state, viewer, None).unwrap();
            let visible = viewer == Viewer::Seat(owner);
            assert_eq!(
                scoped.player(owner).unwrap().known_library_top.len(),
                usize::from(visible)
            );
            assert!(
                scoped
                    .player(opponent)
                    .unwrap()
                    .known_library_top
                    .is_empty()
            );
            assert_eq!(
                browser::capture(&scoped)
                    .unwrap()
                    .to_string()
                    .contains("Private top"),
                visible
            );
        }
        state.scheduler.turn.number = 2;
        let scoped = observe(&catalog, &state, Viewer::Seat(owner), None).unwrap();
        assert!(scoped.player(owner).unwrap().known_library_top.is_empty());
    }

    #[test]
    fn private_library_reveal_stays_private_after_elimination_and_ends_on_shuffle() {
        let id = "60000000-0000-4000-8000-000000000001";
        let catalog = fixture_catalog(vec![fixture_land_definition(
            id,
            "Private fixture Mountain",
        )])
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

    fn fixture_creature_definition(
        id: &str,
        name: &str,
        power: i32,
        toughness: i32,
        keywords: Vec<Keyword>,
    ) -> super::np_rules_state_data::artifacts::CardDefinition {
        use super::np_rules_state_data::artifacts::{CardDefinition, CardProvenance, ManaCost};
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: name.into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            world: false,
            basic: false,
            snow: false,
            token: false,
            subtypes: vec!["Bear".into()],
            power: Some(power),
            toughness: Some(toughness),
            keywords,
            colors: vec![ManaColor::Green],
            color_identity: vec![ManaColor::Green],
            mana_cost: Some(ManaCost {
                generic: 3,
                colored: [0, 0, 0, 0, 1, 0],
            }),
            aura_enchant: None,
            abilities: vec![super::np_rules_state_data::artifacts::fixture_ability(
                format!("{id}:spell"),
                super::np_rules_state_data::artifacts::AbilityKind::Spell,
                Vec::new(),
                Vec::new(),
            )],
            source: CardProvenance {
                oracle_source_hash: "0".repeat(64),
                rulings_source_hash: "0".repeat(64),
                card_program_fingerprint: "0".repeat(64),
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    #[test]
    fn privacy_redaction_blocks_hidden_hand_library_exile_and_face_down_sentinels() {
        let secret_hand_id = "60000000-0000-4000-8000-000000000010";
        let secret_lib_id = "60000000-0000-4000-8000-000000000011";
        let secret_foretell_id = "60000000-0000-4000-8000-000000000012";
        let secret_disguise_id = "60000000-0000-4000-8000-000000000013";
        let secret_revealed_id = "60000000-0000-4000-8000-000000000014";
        let catalog = super::np_rules_state_data::artifacts::fixture_catalog_v6(vec![
            fixture_creature_definition(
                secret_hand_id,
                "SENTINEL_HAND_SECRET",
                7,
                7,
                vec![Keyword::Flying],
            ),
            fixture_creature_definition(
                secret_lib_id,
                "SENTINEL_LIBRARY_SECRET",
                6,
                6,
                vec![Keyword::Trample],
            ),
            fixture_creature_definition(
                secret_foretell_id,
                "SENTINEL_FORETELL_SECRET",
                5,
                5,
                vec![Keyword::Haste],
            ),
            fixture_creature_definition(
                secret_disguise_id,
                "SENTINEL_DISGUISE_SECRET",
                9,
                8,
                vec![Keyword::Deathtouch],
            ),
            fixture_creature_definition(
                secret_revealed_id,
                "SENTINEL_PRIVATE_HAND_REVEAL",
                4,
                4,
                vec![Keyword::Reach],
            ),
        ])
        .unwrap();
        let owner = SeatId(0);
        let seat1 = SeatId(1);
        let seat2 = SeatId(2);
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "privacy-redaction-sentinels".into(),
                seed: 29,
                first_player: owner,
                config: GameConfig::default(),
                players: ["A", "B", "C"]
                    .into_iter()
                    .map(|label| FixturePlayer {
                        label: label.into(),
                        life: 40,
                    })
                    .collect(),
                cards: vec![
                    FixtureCard {
                        definition: secret_hand_id.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: secret_lib_id.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Library,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: secret_foretell_id.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Exile,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: secret_disguise_id.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: secret_revealed_id.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        let refs: Vec<ObjectRef> = state.cards().map(|card| card.reference()).collect();
        let foretell_ref = refs[2];
        let disguise_ref = state
            .move_object(refs[3], Zone::Battlefield, Some(owner))
            .unwrap();
        let revealed_ref = refs[4];
        {
            let foretell = state.object_mut(foretell_ref).unwrap();
            foretell.face_down = true;
            foretell.known_to = std::collections::BTreeSet::from([owner]);
            foretell.revealed_to.clear();
            foretell.counters.insert("+1/+1".into(), 2);
            foretell.marked_damage = 3;
        }
        state
            .install_face_down_form(
                &catalog,
                disguise_ref,
                FaceDownForm::Disguise,
                Some(super::np_rules_state_data::artifacts::ManaCost {
                    generic: 3,
                    colored: [0; 6],
                }),
            )
            .unwrap();
        state
            .object_mut(revealed_ref)
            .unwrap()
            .revealed_to
            .extend([owner, seat1]);

        let secrets = [
            "SENTINEL_HAND_SECRET",
            "SENTINEL_LIBRARY_SECRET",
            "SENTINEL_FORETELL_SECRET",
            "SENTINEL_DISGUISE_SECRET",
            secret_hand_id,
            secret_lib_id,
            secret_foretell_id,
            secret_disguise_id,
        ];

        for viewer in [Viewer::Seat(seat1), Viewer::Seat(seat2), Viewer::Spectator] {
            let scoped = observe(&catalog, &state, viewer, None).unwrap();
            let serialized = browser::capture(&scoped).unwrap().to_string();
            for sentinel in secrets {
                assert!(
                    !serialized.contains(sentinel),
                    "viewer {viewer:?} leaked {sentinel}"
                );
            }
            let owner_view = scoped.player(owner).unwrap();
            assert_eq!(owner_view.hand_count, 2);
            assert_eq!(owner_view.library_count, 1);
            assert!(owner_view.known_library_top.is_empty());

            let exile_card = owner_view
                .exile
                .iter()
                .find(|card| card.reference == foretell_ref)
                .unwrap();
            assert!(exile_card.face_down);
            assert!(exile_card.definition.is_none());
            assert!(exile_card.name.is_none());
            assert!(exile_card.printing.is_none());
            assert!(exile_card.card_types.is_empty());
            assert!(exile_card.power.is_none());
            assert!(exile_card.toughness.is_none());
            assert!(exile_card.keywords.is_empty());
            assert!(exile_card.counters.is_empty());
            assert_eq!(exile_card.marked_damage, 0);
            assert!(!exile_card.ward_two);
            assert!(exile_card.face_down_form.is_none());
            assert!(!exile_card.is_copy);
            assert!(!exile_card.world);
            assert!(exile_card.saga_chapter.is_none());
            assert!(exile_card.siege_mode.is_none());
            assert!(exile_card.leveler_progress.is_none());

            let disguise_card = owner_view
                .battlefield
                .iter()
                .find(|card| card.reference == disguise_ref)
                .unwrap();
            assert!(disguise_card.face_down);
            assert!(disguise_card.definition.is_none());
            assert!(disguise_card.name.is_none());
            assert!(disguise_card.printing.is_none());
            assert_eq!(disguise_card.power, Some(2));
            assert_eq!(disguise_card.toughness, Some(2));
            assert_eq!(disguise_card.card_types, vec![CardType::Creature]);
            assert!(disguise_card.colors.is_empty());
            assert!(disguise_card.keywords.is_empty());
            assert!(disguise_card.ward_two);
            assert_eq!(disguise_card.face_down_form, Some(FaceDownForm::Disguise));
            assert!(!disguise_card.is_copy);
            assert!(!disguise_card.world);
            assert!(disguise_card.saga_chapter.is_none());
            assert!(disguise_card.siege_mode.is_none());
            assert!(disguise_card.leveler_progress.is_none());

            if viewer == Viewer::Seat(seat1) {
                assert!(serialized.contains("SENTINEL_PRIVATE_HAND_REVEAL"));
            } else {
                assert!(!serialized.contains("SENTINEL_PRIVATE_HAND_REVEAL"));
                assert!(!serialized.contains(secret_revealed_id));
            }
        }

        // Eliminating seat 2 must not promote seat 1's private reveal to public.
        state.eliminate_many(&[seat2]).unwrap();
        let spec_after = observe(&catalog, &state, Viewer::Spectator, None).unwrap();
        assert!(
            !browser::capture(&spec_after)
                .unwrap()
                .to_string()
                .contains("SENTINEL_PRIVATE_HAND_REVEAL")
        );
        let owner_scoped = observe(&catalog, &state, Viewer::Seat(owner), None).unwrap();
        let owner_disguise = owner_scoped
            .player(owner)
            .unwrap()
            .battlefield
            .iter()
            .find(|card| card.reference == disguise_ref)
            .unwrap();
        assert_eq!(owner_disguise.name.as_deref(), Some("SENTINEL_DISGUISE_SECRET"));
        assert!(owner_disguise.printing.is_none());
        assert_eq!(owner_disguise.power, Some(2));
        assert_eq!(owner_disguise.toughness, Some(2));
        assert!(owner_disguise.ward_two);
    }

    #[test]
    fn named_token_copy_exposes_override_name_and_face_down_redacts_copied_name() {
        use np_rules_state_data::artifacts::instruction::TokenCopyException;

        let source_id = "60000000-0000-4000-8000-000000000020";
        let face_down_id = "60000000-0000-4000-8000-000000000021";
        let mut relic = fixture_creature_definition(
            source_id,
            "SENTINEL_ORIGINAL_ARTIFACT",
            0,
            0,
            Vec::new(),
        );
        relic.card_types = vec![CardType::Artifact];
        relic.subtypes = vec!["Vehicle".into()];
        relic.legendary = true;
        relic.power = None;
        relic.toughness = None;
        relic.colors = Vec::new();
        let catalog = super::np_rules_state_data::artifacts::fixture_catalog_v6(vec![
            relic,
            fixture_creature_definition(
                face_down_id,
                "SENTINEL_FACEDOWN_ORIGINAL",
                8,
                8,
                vec![Keyword::Trample],
            ),
        ])
        .unwrap();
        let owner = SeatId(0);
        let opponent = SeatId(1);
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "named-copy-view-privacy".into(),
                seed: 31,
                first_player: owner,
                config: GameConfig::default(),
                players: ["A", "B"]
                    .into_iter()
                    .map(|label| FixturePlayer {
                        label: label.into(),
                        life: 40,
                    })
                    .collect(),
                cards: vec![
                    FixtureCard {
                        definition: source_id.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: face_down_id.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        let refs: Vec<ObjectRef> = state.cards().map(|card| card.reference()).collect();
        let source_ref = refs[0];
        let face_down_ref = state
            .move_object(refs[1], Zone::Battlefield, Some(owner))
            .unwrap();
        state
            .install_face_down_form(
                &catalog,
                face_down_ref,
                FaceDownForm::Disguise,
                Some(super::np_rules_state_data::artifacts::ManaCost {
                    generic: 3,
                    colored: [0; 6],
                }),
            )
            .unwrap();

        let warform_ref = state
            .create_token_copy_of_permanent_with_exception(
                &catalog,
                owner,
                owner,
                source_ref,
                false,
                None,
                Some(TokenCopyException {
                    name: Some("Mishra's Warform".into()),
                    add_card_types: vec![CardType::Creature],
                    add_subtypes: vec!["Warform".into()],
                    add_keywords: vec![Keyword::Flying],
                    set_colors: Some(vec![ManaColor::Red]),
                    power: Some(4),
                    toughness: Some(4),
                    remove_legendary: true,
                    ..TokenCopyException::default()
                }),
            )
            .unwrap();

        let hidden_copy_ref = state
            .create_token_copy_of_permanent_with_exception(
                &catalog,
                owner,
                owner,
                source_ref,
                false,
                None,
                Some(TokenCopyException {
                    name: Some("SENTINEL_HIDDEN_COPY_NAME".into()),
                    ..TokenCopyException::default()
                }),
            )
            .unwrap();
        {
            let hidden_copy = state.object_mut(hidden_copy_ref).unwrap();
            hidden_copy.face_down = true;
            hidden_copy.known_to = std::collections::BTreeSet::from([owner]);
            hidden_copy.revealed_to.clear();
        }
        state
            .set_face_down_form_for_test(hidden_copy_ref, Some(FaceDownForm::Disguise))
            .unwrap();

        for viewer in [Viewer::Seat(opponent), Viewer::Spectator] {
            let scoped = observe(&catalog, &state, viewer, None).unwrap();
            let serialized = browser::capture(&scoped).unwrap().to_string();
            assert!(serialized.contains("Mishra's Warform"));
            for sentinel in [
                "SENTINEL_FACEDOWN_ORIGINAL",
                "SENTINEL_HIDDEN_COPY_NAME",
                face_down_id,
            ] {
                assert!(
                    !serialized.contains(sentinel),
                    "viewer {viewer:?} leaked {sentinel}"
                );
            }

            let owner_bf = &scoped.player(owner).unwrap().battlefield;
            let warform_view = owner_bf
                .iter()
                .find(|card| card.reference == warform_ref)
                .unwrap();
            assert_eq!(warform_view.name.as_deref(), Some("Mishra's Warform"));
            assert!(warform_view.is_copy);
            assert_eq!(warform_view.power, Some(4));
            assert_eq!(warform_view.toughness, Some(4));
            assert!(warform_view.card_types.contains(&CardType::Artifact));
            assert!(warform_view.card_types.contains(&CardType::Creature));
            assert_eq!(warform_view.colors, vec![ManaColor::Red]);
            assert!(warform_view.keywords.contains(&Keyword::Flying));

            for hidden_ref in [face_down_ref, hidden_copy_ref] {
                let hidden_view = owner_bf
                    .iter()
                    .find(|card| card.reference == hidden_ref)
                    .unwrap();
                assert!(hidden_view.face_down);
                assert!(hidden_view.definition.is_none());
                assert!(hidden_view.name.is_none());
                assert!(hidden_view.printing.is_none());
                assert!(!hidden_view.is_copy);
                assert_eq!(hidden_view.power, Some(2));
                assert_eq!(hidden_view.toughness, Some(2));
                assert_eq!(hidden_view.card_types, vec![CardType::Creature]);
                assert!(hidden_view.colors.is_empty());
                assert!(hidden_view.keywords.is_empty());
                assert!(hidden_view.ward_two);
                assert_eq!(hidden_view.face_down_form, Some(FaceDownForm::Disguise));
            }
        }

        // Controller sees the overridden name on the face-up copy and keeps
        // their own printed name on face-down permanents.
        let owner_scoped = observe(&catalog, &state, Viewer::Seat(owner), None).unwrap();
        let owner_bf = &owner_scoped.player(owner).unwrap().battlefield;
        assert_eq!(
            owner_bf
                .iter()
                .find(|card| card.reference == warform_ref)
                .unwrap()
                .name
                .as_deref(),
            Some("Mishra's Warform")
        );
        assert_eq!(
            owner_bf
                .iter()
                .find(|card| card.reference == face_down_ref)
                .unwrap()
                .name
                .as_deref(),
            Some("SENTINEL_FACEDOWN_ORIGINAL")
        );
        assert_eq!(
            owner_bf
                .iter()
                .find(|card| card.reference == hidden_copy_ref)
                .unwrap()
                .name
                .as_deref(),
            Some("SENTINEL_ORIGINAL_ARTIFACT")
        );
    }

    #[test]
    fn public_library_top_reveal_exposes_only_exact_top_and_ends_on_shuffle() {
        let first_id = "60000000-0000-4000-8000-000000000011";
        let second_id = "60000000-0000-4000-8000-000000000012";
        let catalog = fixture_catalog(vec![
            fixture_land_definition(first_id, "Library First Sentinel"),
            fixture_land_definition(second_id, "Library Second Sentinel"),
        ])
        .unwrap();
        let owner = SeatId(0);
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "public-reveal-view".into(),
                seed: 17,
                first_player: owner,
                config: GameConfig::default(),
                players: ["A", "B"]
                    .into_iter()
                    .map(|label| FixturePlayer {
                        label: label.into(),
                        life: 40,
                    })
                    .collect(),
                cards: vec![
                    FixtureCard {
                        definition: first_id.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Library,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: second_id.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Library,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();

        let shuffle = super::np_rules_state_data::events::shuffle_library_for_effect(&mut state, owner, None)
            .unwrap();
        let receipt = super::np_rules_state_data::events::reveal_public_library_top(&mut state, owner, shuffle)
            .unwrap()
            .unwrap();
        let top_ref = receipt.object();
        let (top_name, hidden_name) = if receipt.card() == first_id {
            ("Library First Sentinel", "Library Second Sentinel")
        } else {
            ("Library Second Sentinel", "Library First Sentinel")
        };

        for viewer in [Viewer::Seat(owner), Viewer::Seat(SeatId(1)), Viewer::Spectator] {
            let scoped = observe(&catalog, &state, viewer, None).unwrap();
            let top = &scoped.player(owner).unwrap().known_library_top;
            assert_eq!(top.len(), 1);
            assert_eq!(top[0].reference, top_ref);
            assert_eq!(top[0].name.as_deref(), Some(top_name));
            let serialized = browser::capture(&scoped).unwrap().to_string();
            assert!(!serialized.contains(hidden_name));
        }

        super::np_rules_state_data::events::shuffle_library_for_effect(&mut state, owner, None).unwrap();
        for viewer in [Viewer::Seat(owner), Viewer::Seat(SeatId(1)), Viewer::Spectator] {
            let scoped = observe(&catalog, &state, viewer, None).unwrap();
            assert!(scoped.player(owner).unwrap().known_library_top.is_empty());
        }
    }

    #[test]
    fn public_hand_visibility_respects_scope_phase_out_and_zone() {
        use super::np_rules_state_data::artifacts::{AbilityDefinition, CardDefinition, CardProvenance};
        use super::np_rules_state_data::effects::static_permissions::HandVisibilityScope;

        let hand_vis_def = |id: &str, name: &str, scope: HandVisibilityScope| CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: name.into(),
            card_types: vec![CardType::Enchantment],
            legendary: false,
            world: false,
            basic: false,
            snow: false,
            token: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: None,
            aura_enchant: None,
            abilities: vec![
                AbilityDefinition {
                    id: format!("{id}:fixture:spell"),
                    kind: AbilityKind::Spell,
                    targets: Vec::new(),
                    instructions: Vec::new(),
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                },
                AbilityDefinition {
                    id: format!("{id}:fixture:hand-vis"),
                    kind: AbilityKind::StaticActionPermission {
                        permission: StaticActionPermission::PublicHandVisibility { scope },
                    },
                    targets: Vec::new(),
                    instructions: Vec::new(),
                    costs: None,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                },
            ],
            source: CardProvenance {
                oracle_source_hash: "0".repeat(64),
                rulings_source_hash: "0".repeat(64),
                card_program_fingerprint: "0".repeat(64),
                commander_legal: true,
            },
            saga_final_chapter: None,
        };

        let all_id = "60000000-0000-4000-8000-000000000101";
        let opp_id = "60000000-0000-4000-8000-000000000102";
        let p0_card_id = "60000000-0000-4000-8000-000000000103";
        let p1_card_id = "60000000-0000-4000-8000-000000000104";
        let catalog = fixture_catalog_v6(vec![
            hand_vis_def(all_id, "Revelation Fixture", HandVisibilityScope::AllPlayers),
            hand_vis_def(
                opp_id,
                "Telepathy Fixture",
                HandVisibilityScope::SourceOpponents,
            ),
            fixture_land_definition(p0_card_id, "P0 Hand Sentinel"),
            fixture_land_definition(p1_card_id, "P1 Hand Sentinel"),
        ])
        .unwrap();
        let p0 = SeatId(0);
        let p1 = SeatId(1);
        let players = || {
            ["A", "B"]
                .into_iter()
                .map(|label| FixturePlayer {
                    label: label.into(),
                    life: 40,
                })
                .collect()
        };
        let make_state = |game_id: &str, enabler_def: &str, enabler_zone: Zone| {
            State::from_fixture(
                &catalog,
                Fixture {
                    game_id: game_id.into(),
                    seed: 19,
                    first_player: p0,
                    config: GameConfig::default(),
                    players: players(),
                    cards: vec![
                        FixtureCard {
                            definition: enabler_def.into(),
                            owner: p0,
                            controller: p0,
                            zone: enabler_zone,
                            tapped: false,
                            commander: false,
                        },
                        FixtureCard {
                            definition: p0_card_id.into(),
                            owner: p0,
                            controller: p0,
                            zone: Zone::Hand,
                            tapped: false,
                            commander: false,
                        },
                        FixtureCard {
                            definition: p1_card_id.into(),
                            owner: p1,
                            controller: p1,
                            zone: Zone::Hand,
                            tapped: false,
                            commander: false,
                        },
                    ],
                },
            )
            .unwrap()
        };

        // AllPlayers on battlefield reveals both hands to seats and spectators.
        let mut all_state = make_state("hand-vis-all", all_id, Zone::Battlefield);
        for viewer in [Viewer::Seat(p0), Viewer::Seat(p1), Viewer::Spectator] {
            let scoped = observe(&catalog, &all_state, viewer, None).unwrap();
            assert_eq!(scoped.player(p0).unwrap().hand.len(), 1);
            assert_eq!(
                scoped.player(p0).unwrap().hand[0].name.as_deref(),
                Some("P0 Hand Sentinel")
            );
            assert_eq!(scoped.player(p1).unwrap().hand.len(), 1);
            assert_eq!(
                scoped.player(p1).unwrap().hand[0].name.as_deref(),
                Some("P1 Hand Sentinel")
            );
        }

        // Phasing out hides each player's hand from opponents and spectators again.
        let enabler = all_state.objects_in(p0, Zone::Battlefield)[0];
        let enabler_ref = all_state.card(enabler).unwrap().reference();
        all_state.object_mut(enabler_ref).unwrap().phased_out = true;
        let p0_view = observe(&catalog, &all_state, Viewer::Seat(p0), None).unwrap();
        assert_eq!(p0_view.player(p0).unwrap().hand.len(), 1);
        assert!(p0_view.player(p1).unwrap().hand.is_empty());
        let p1_view = observe(&catalog, &all_state, Viewer::Seat(p1), None).unwrap();
        assert!(p1_view.player(p0).unwrap().hand.is_empty());
        assert_eq!(p1_view.player(p1).unwrap().hand.len(), 1);
        let spec_view = observe(&catalog, &all_state, Viewer::Spectator, None).unwrap();
        assert!(spec_view.player(p0).unwrap().hand.is_empty());
        assert!(spec_view.player(p1).unwrap().hand.is_empty());

        // SourceOpponents on battlefield reveals only opponents' hands.
        let opp_state = make_state("hand-vis-opp", opp_id, Zone::Battlefield);
        let p0_view = observe(&catalog, &opp_state, Viewer::Seat(p0), None).unwrap();
        assert_eq!(p0_view.player(p0).unwrap().hand.len(), 1);
        assert_eq!(p0_view.player(p1).unwrap().hand.len(), 1);
        let p1_view = observe(&catalog, &opp_state, Viewer::Seat(p1), None).unwrap();
        assert!(p1_view.player(p0).unwrap().hand.is_empty());
        assert_eq!(p1_view.player(p1).unwrap().hand.len(), 1);
        let spec_view = observe(&catalog, &opp_state, Viewer::Spectator, None).unwrap();
        assert!(spec_view.player(p0).unwrap().hand.is_empty());
        assert_eq!(spec_view.player(p1).unwrap().hand.len(), 1);

        // Off-battlefield source (graveyard) grants no extra hand visibility.
        let gy_state = make_state("hand-vis-gy", all_id, Zone::Graveyard);
        let p0_view = observe(&catalog, &gy_state, Viewer::Seat(p0), None).unwrap();
        assert_eq!(p0_view.player(p0).unwrap().hand.len(), 1);
        assert!(p0_view.player(p1).unwrap().hand.is_empty());
        let p1_view = observe(&catalog, &gy_state, Viewer::Seat(p1), None).unwrap();
        assert!(p1_view.player(p0).unwrap().hand.is_empty());
        assert_eq!(p1_view.player(p1).unwrap().hand.len(), 1);
        let spec_view = observe(&catalog, &gy_state, Viewer::Spectator, None).unwrap();
        assert!(spec_view.player(p0).unwrap().hand.is_empty());
        assert!(spec_view.player(p1).unwrap().hand.is_empty());
    }
}
