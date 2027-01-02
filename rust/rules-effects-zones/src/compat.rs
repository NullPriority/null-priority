//! Pure-data helpers, shared effect progress types, and extension traits over
//! `np-rules-state-data` and `np-card-program` used inside `np-rules-effects-zones`.

use np_card_program::artifacts::{CardType, Operation};
use np_rules_state_data::effects::{
    EffectContinuation, EffectResultReceipt, InstructionFrame, PendingInstruction,
};
use np_rules_state_data::events::damage::{DamageProposal, DamageSource, DamageTarget};
use np_rules_state_data::events::zone::ZoneProposal;
use np_rules_state_data::events::{EventError, EventId};
use np_rules_state_data::layers::CharacteristicFacts;
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{ObjectRef, SeatId, State, Zone};
use np_rules_state_data::wire::{Error, ErrorCode, ErrorContext, Target};

use crate::host::EffectsZonesHost;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct MatchContext {
    pub controller: SeatId,
    pub source: Option<ObjectRef>,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum InstructionOutcome {
    TargetLoses(SeatId),
    ControllerLoses,
    Applied,
    Skipped,
    Exhausted,
}

#[derive(Clone, Debug)]
pub enum EffectProgress {
    Complete(InstructionOutcome),
    CompleteWithReceipt {
        outcome: InstructionOutcome,
        receipt: EffectResultReceipt,
    },
    Pending(EffectDecision),
}

#[derive(Clone, Debug)]
pub struct EffectDecision {
    pub actor: SeatId,
    pub continuation: EffectContinuation,
}

pub fn invalid_state(error: impl std::fmt::Display) -> Error {
    Error::new(ErrorCode::InvalidState, error.to_string())
}

pub(crate) use np_card_program::admission::invalid_artifact;

pub fn effect_error(entry: &StackEntry, error: impl Into<Error>) -> Error {
    error.into().with_context(ErrorContext {
        source: entry.object.source,
        ability: entry.object.program.ability.clone(),
        controller: Some(entry.object.controller),
        ..ErrorContext::default()
    })
}

pub fn cause(entry: &StackEntry) -> Option<EventId> {
    entry
        .trigger_occurrence
        .map(|receipt| receipt.discovery.unwrap_or(receipt.cause))
        .or(entry.action_announcement)
}

pub fn completed(applied: bool) -> EffectProgress {
    EffectProgress::Complete(if applied {
        InstructionOutcome::Applied
    } else {
        InstructionOutcome::Skipped
    })
}

pub fn pending_effect(
    host: &dyn EffectsZonesHost,
    entry: &StackEntry,
    pending: PendingInstruction,
) -> EffectProgress {
    let actor = host.pending_instruction_actor(&pending);
    let effect = EffectContinuation {
        frame: InstructionFrame::from(entry),
        pending,
        branch: None,
        instruction_path: None,
        approved: None,
    };
    EffectProgress::Pending(EffectDecision {
        actor,
        continuation: effect,
    })
}

pub fn object_operand(target: Option<Target>) -> Result<ObjectRef, Error> {
    match target {
        Some(Target::Object { object }) => Ok(object),
        _ => Err(invalid_state(
            "operation needs an announced object incarnation",
        )),
    }
}

pub fn match_context(entry: &StackEntry) -> MatchContext {
    MatchContext {
        controller: entry.object.controller,
        source: entry.object.source,
    }
}

pub fn has_terminal_source_move(host: &dyn EffectsZonesHost, tail: &[Operation]) -> bool {
    host.has_terminal_source_move(tail)
}

pub fn damage_target_from_wire(
    target: Target,
    stack_error: &'static str,
) -> Result<DamageTarget, Error> {
    match target {
        Target::Player { seat } => Ok(DamageTarget::Player(seat)),
        Target::Object { object } => Ok(DamageTarget::Object(object)),
        Target::Stack { .. } => Err(invalid_state(stack_error)),
    }
}

pub fn uniform_damage_proposals(
    source: DamageSource,
    targets: impl IntoIterator<Item = DamageTarget>,
    amount: u32,
) -> Vec<DamageProposal> {
    targets
        .into_iter()
        .map(|target| DamageProposal {
            source: source.clone(),
            target,
            amount,
            combat: false,
        })
        .collect()
}

pub(crate) trait CardStateAccessExt {
    fn set_suspected(&mut self, value: bool);
    fn face_state(&self) -> np_rules_state_data::state::FaceState;
}

impl CardStateAccessExt for np_rules_state_data::state::Card {
    fn set_suspected(&mut self, value: bool) {
        self.suspected = value;
    }

    fn face_state(&self) -> np_rules_state_data::state::FaceState {
        self.face_state
    }
}

pub(crate) trait CardDefinitionExt {
    fn live_secondary_face(
        &self,
        card: &np_rules_state_data::state::Card,
    ) -> Option<&np_card_program::artifacts::CardFaceDefinition>;
    fn live_aura_enchant(
        &self,
        card: &np_rules_state_data::state::Card,
    ) -> Option<&np_card_program::artifacts::attachment::AuraEnchant>;
}

impl CardDefinitionExt for np_card_program::artifacts::CardDefinition {
    fn live_secondary_face(
        &self,
        card: &np_rules_state_data::state::Card,
    ) -> Option<&np_card_program::artifacts::CardFaceDefinition> {
        use np_card_program::artifacts::CardLayout;
        use np_rules_state_data::state::FaceState;
        if card.face_state() != FaceState::Back || card.face_down {
            return None;
        }
        let active = match card.zone {
            Zone::Battlefield => matches!(
                self.layout,
                CardLayout::Transform | CardLayout::Flip | CardLayout::ModalDfc
            ),
            Zone::Stack => {
                self.layout.allows_back_face_on_stack()
                    || np_card_program::vocabulary::siege::back_spell(self).is_some()
            }
            _ => false,
        };
        self.secondary_face.as_ref().filter(|_| active)
    }

    fn live_aura_enchant(
        &self,
        card: &np_rules_state_data::state::Card,
    ) -> Option<&np_card_program::artifacts::attachment::AuraEnchant> {
        if card.face_down {
            return None;
        }
        self.live_secondary_face(card)
            .map_or(self.aura_enchant.as_ref(), |face| face.aura_enchant.as_ref())
    }
}

pub fn is_permanent_definition(def: &np_card_program::artifacts::CardDefinition) -> bool {
    [
        CardType::Artifact,
        CardType::Battle,
        CardType::Creature,
        CardType::Enchantment,
        CardType::Land,
        CardType::Planeswalker,
    ]
    .iter()
    .any(|ty| def.has_type(*ty))
}

pub(crate) trait StateAccessExt {
    fn live_seats(&self) -> impl Iterator<Item = SeatId> + '_;
    fn player_experience(
        &self,
        seat: SeatId,
    ) -> Result<u32, np_rules_state_data::state::StateError>;
    fn player_energy(
        &self,
        seat: SeatId,
    ) -> Result<u32, np_rules_state_data::state::StateError>;

    fn can_return_departed_permanent(
        &self,
        catalog: &np_rules_state_data::artifacts::Catalog,
        arrival: ObjectRef,
        destination: Zone,
    ) -> bool;
    fn validate_reanimate_target(
        &self,
        catalog: &np_rules_state_data::artifacts::Catalog,
        target: ObjectRef,
    ) -> Result<(), np_rules_state_data::state::StateError>;
}

impl StateAccessExt for State {
    fn live_seats(&self) -> impl Iterator<Item = SeatId> + '_ {
        self.players
            .iter()
            .filter(|player| player.in_game)
            .map(|player| player.id)
    }

    fn player_experience(
        &self,
        seat: SeatId,
    ) -> Result<u32, np_rules_state_data::state::StateError> {
        Ok(self
            .player(seat)?
            .player_counters
            .get(&np_rules_state_data::state::PlayerCounterName::experience())
            .copied()
            .unwrap_or(0))
    }

    fn player_energy(
        &self,
        seat: SeatId,
    ) -> Result<u32, np_rules_state_data::state::StateError> {
        Ok(self.player(seat)?.energy)
    }

    fn can_return_departed_permanent(
        &self,
        catalog: &np_rules_state_data::artifacts::Catalog,
        arrival: ObjectRef,
        destination: Zone,
    ) -> bool {
        matches!(destination, Zone::Graveyard | Zone::Exile | Zone::Command)
            && self.object(arrival).is_ok_and(|card| {
                card.zone == destination
                    && card.kind == np_rules_state_data::state::ObjectKind::Card
                    && !card.face_down
                    && self.player(card.owner).is_ok_and(|owner| owner.in_game)
                    && catalog
                        .card(&card.definition)
                        .is_some_and(is_permanent_definition)
            })
    }

    fn validate_reanimate_target(
        &self,
        catalog: &np_rules_state_data::artifacts::Catalog,
        target: ObjectRef,
    ) -> Result<(), np_rules_state_data::state::StateError> {
        use np_rules_state_data::state::{ObjectKind, StateError};
        let card = self.object(target)?;
        if card.kind != ObjectKind::Card
            || card.zone != Zone::Graveyard
            || card.face_down
            || !self.player(card.owner)?.in_game
        {
            return Err(StateError::InvalidMutation(
                "reanimate target must be a face-up card in a live player's graveyard",
            ));
        }
        let definition = catalog
            .card(&card.definition)
            .ok_or_else(|| StateError::UnknownCard(card.definition.clone()))?;
        if !is_permanent_definition(definition) {
            return Err(StateError::InvalidMutation(
                "reanimate target must be a permanent card",
            ));
        }
        Ok(())
    }
}

pub(crate) trait SourceColorsExt: Sized {
    fn from_colors(colors: &[np_card_program::artifacts::ManaColor]) -> Self;
}

impl SourceColorsExt for np_rules_state_data::events::damage::SourceColors {
    fn from_colors(colors: &[np_card_program::artifacts::ManaColor]) -> Self {
        use np_card_program::artifacts::ManaColor;
        let mut bits = 0;
        for color in colors.iter().filter(|&&c| c != ManaColor::Colorless) {
            bits |= 1 << color.index();
        }
        Self(bits)
    }
}

pub(crate) trait PlayPermissionDurationExt: Sized {
    fn from_impulse_duration(
        duration: np_card_program::artifacts::library::ImpulseDuration,
    ) -> Self;
}

impl PlayPermissionDurationExt for np_rules_state_data::state::PlayPermissionDuration {
    fn from_impulse_duration(
        duration: np_card_program::artifacts::library::ImpulseDuration,
    ) -> Self {
        use np_card_program::artifacts::library::ImpulseDuration as Src;
        match duration {
            Src::UntilEndOfNextTurn => Self::ThroughEndOfNextTurn,
            Src::ThisTurn => Self::ThisTurn,
            Src::UntilNextEndStep => Self::UntilNextEndStep,
        }
    }
}

pub(crate) trait DamageContinuationAccessExt {
    fn choice(&self) -> &np_rules_state_data::events::damage::ReplacementChoice;
}

impl DamageContinuationAccessExt for np_rules_state_data::events::damage::DamageContinuation {
    fn choice(&self) -> &np_rules_state_data::events::damage::ReplacementChoice {
        &self.choice
    }
}

pub(crate) trait CharacteristicFactsAccessExt {
    fn has_type(&self, card_type: CardType) -> bool;
    fn has_keyword(&self, keyword: np_card_program::artifacts::Keyword) -> bool;
}

impl CharacteristicFactsAccessExt for CharacteristicFacts {
    fn has_type(&self, card_type: CardType) -> bool {
        self.types.contains(&card_type)
    }
    fn has_keyword(&self, keyword: np_card_program::artifacts::Keyword) -> bool {
        self.keywords.contains(&keyword)
    }
}

pub(crate) trait ZoneProposalExt: Sized {
    fn for_object(
        state: &State,
        object: ObjectRef,
        destination: Zone,
        controller: Option<SeatId>,
    ) -> Result<Self, EventError>;
    fn with_discard_actor(self, actor: SeatId) -> Result<Self, EventError>;
}

impl ZoneProposalExt for ZoneProposal {
    fn for_object(
        state: &State,
        object: ObjectRef,
        destination: Zone,
        controller: Option<SeatId>,
    ) -> Result<Self, EventError> {
        let card = state.object(object)?;
        Ok(Self {
            object,
            origin: card.zone,
            owner: card.owner,
            destination,
            controller,
            discard_actor: None,
        })
    }

    fn with_discard_actor(mut self, actor: SeatId) -> Result<Self, EventError> {
        if self.origin != Zone::Hand || self.destination != Zone::Graveyard {
            return Err(EventError::Invalid(
                "discard actor requires a hand-to-graveyard proposal",
            ));
        }
        self.discard_actor = Some(actor);
        Ok(self)
    }
}

pub(crate) const SELECTION_CARDS: &str = "selection_cards";

pub fn decode_selection_cards(
    selection: &np_rules_state_data::wire::Selection,
    offered: &[ObjectRef],
    min: usize,
    max: usize,
) -> Result<Vec<ObjectRef>, Error> {
    use np_rules_state_data::wire::ChoiceValue;
    use std::collections::BTreeSet;
    let allowed: BTreeSet<ObjectRef> = offered.iter().copied().collect();
    if allowed.len() != offered.len() {
        return Err(invalid_state(
            "Issued private choice contains duplicate incarnations",
        ));
    }
    if min > max || min > allowed.len() {
        return Err(invalid_state(
            "Issued card choice domain and bounds are inconsistent",
        ));
    }
    let values = match selection.choices.as_slice() {
        [] => &[][..],
        [choice] if choice.slot == SELECTION_CARDS => choice.values.as_slice(),
        _ => {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "Invalid card reply slots",
            ))
        }
    };
    if !(min..=max).contains(&values.len()) {
        return Err(Error::new(
            ErrorCode::InvalidSelection,
            "Invalid number of card selections",
        ));
    }
    let mut found = Vec::with_capacity(values.len());
    let mut seen = BTreeSet::new();
    for value in values {
        let ChoiceValue::Target {
            target: Target::Object { object },
        } = value
        else {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "Invalid card selection value",
            ));
        };
        if !allowed.contains(object) || !seen.insert(*object) {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "Card selection is not in offered domain or is duplicated",
            ));
        }
        found.push(*object);
    }
    Ok(found)
}

pub(crate) trait NativeDecisionReceiptAccessExt {
    fn actor(&self) -> SeatId;
}

impl NativeDecisionReceiptAccessExt for np_rules_state_data::scheduler::NativeDecisionReceipt {
    fn actor(&self) -> SeatId {
        self.actor
    }
}

pub(crate) use crate::host::CharacteristicRead;

pub(crate) trait ZoneContinuationAccessExt {
    fn proposals(&self) -> &[ZoneProposal];
    fn options(&self) -> &np_rules_state_data::events::zone::ZoneOptions;
    fn choice(&self) -> &np_rules_state_data::events::zone::ZoneChoice;
}

impl ZoneContinuationAccessExt for np_rules_state_data::events::zone::ZoneContinuation {
    fn proposals(&self) -> &[ZoneProposal] {
        &self.proposals
    }
    fn options(&self) -> &np_rules_state_data::events::zone::ZoneOptions {
        &self.options
    }
    fn choice(&self) -> &np_rules_state_data::events::zone::ZoneChoice {
        &self.choice
    }
}

pub(crate) trait ZoneDepartureAccessExt {
    fn is_physical_card(&self) -> bool;
}

impl ZoneDepartureAccessExt for np_rules_state_data::events::zone::ZoneDeparture {
    fn is_physical_card(&self) -> bool {
        self.physical.is_some()
    }
}

pub(crate) trait DepartureReceiptAccessExt {
    fn left_battlefield_to_graveyard(&self) -> bool;
    fn effective(&self) -> Option<&CharacteristicFacts>;
    fn attacking_before(&self) -> Option<bool>;
    fn damage_source(&self) -> Option<DamageSource>;
    fn had_attachment(&self, source: ObjectRef) -> bool;
    fn was_attached_to(&self, host: np_rules_state_data::state::AttachmentTarget) -> bool;
}

impl DepartureReceiptAccessExt for np_rules_state_data::events::departures::DepartureReceipt {
    fn left_battlefield_to_graveyard(&self) -> bool {
        self.before.origin == Zone::Battlefield && self.destination == Zone::Graveyard
    }
    fn effective(&self) -> Option<&CharacteristicFacts> {
        self.facts.effective.as_ref()
    }
    fn attacking_before(&self) -> Option<bool> {
        self.facts.attacking_before
    }
    fn damage_source(&self) -> Option<DamageSource> {
        self.facts.damage.clone()
    }
    fn had_attachment(&self, source: ObjectRef) -> bool {
        self.facts
            .attachments
            .as_ref()
            .is_some_and(|a| a.attachments.contains(&source))
    }
    fn was_attached_to(&self, host: np_rules_state_data::state::AttachmentTarget) -> bool {
        self.facts
            .attachments
            .as_ref()
            .is_some_and(|a| a.attached_to == Some(host))
    }
}

pub(crate) use np_card_program::vocabulary::attached_permanent::admits_transformed_aura_return;
