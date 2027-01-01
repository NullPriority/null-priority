//! Copiable base and face-down status of exact object occurrences.

use std::collections::BTreeSet;

use crate::game::artifacts::instruction::TokenCopyException;
use crate::game::artifacts::{CardDefinition, CardLayout, ManaColor, ManaCost};
use crate::game::events::{self, EventId, EventKind};
use crate::game::layers::{
    CharacteristicRead, PermanentStatusChange, PermanentStatuses, PhaseReturn, PhaseStatusUpdate,
    PhasingRecord, PreparedSoulbond, SoulbondPair, SourceContinuityHistory, SourceTransition,
    expired_soulbond_pairs, prepare_soulbond, validate_soulbond_book,
};
use serde::{Deserialize, Deserializer, Serialize};

use super::{
    Card, CardId, CardType, Catalog, ObjectKind, ObjectRef, SeatId, State, StateError, Zone,
};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CopiedTokenForm {
    pub definition: CardId,
    pub source: ObjectRef,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub additional_type: Option<CardType>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub exception: Option<TokenCopyException>,
}

/// Non-copy runtime-created synthetic token forms (e.g. CR 701.44 Amass Army,
/// CR 701.50 Incubate Incubator/Phyrexian) that do not require a pre-registered
/// `TokenDefinition` `CardId` in the catalog.
///
/// The token occurrence's `Card::definition` reuses `source`'s real catalog
/// `CardId` strictly as a provenance anchor (never a fake `CardId`). Layer
/// projection (`layers/forms.rs`) and view rendering (`view.rs`) must derive
/// characteristics exclusively from this form rather than from `Card::definition`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", tag = "kind", deny_unknown_fields)]
pub enum SyntheticTokenForm {
    /// CR 701.44a: 0/0 black `[subtype]` Army creature token with no abilities.
    Army {
        source: ObjectRef,
        subtype: String,
    },
    /// CR 701.50a / 111.10i: Double-faced Incubator / Phyrexian token.
    /// Front face: colorless Incubator artifact with "{2}: Transform this token."
    /// Back face: 0/0 colorless Phyrexian artifact creature with no abilities.
    Incubator {
        source: ObjectRef,
    },
}

impl SyntheticTokenForm {
    /// Fail-closed validation matching `Operation::Amass` / `Operation::Incubate` rules.
    pub fn validate(&self) -> Result<(), StateError> {
        match self {
            Self::Army { subtype, .. } => {
                if subtype.is_empty() || subtype.trim() != subtype {
                    return Err(StateError::InvalidMutation(
                        "synthetic Army token requires a non-empty trimmed creature subtype",
                    ));
                }
                Ok(())
            }
            Self::Incubator { .. } => Ok(()),
        }
    }

    pub const fn source(&self) -> ObjectRef {
        match self {
            Self::Army { source, .. } | Self::Incubator { source } => *source,
        }
    }

    pub const fn is_double_faced(&self) -> bool {
        matches!(self, Self::Incubator { .. })
    }

    /// CR 111.4: unnamed tokens take their subtype(s) followed by `" Token"`.
    pub fn name(&self) -> String {
        self.face_name(FaceState::Front)
    }

    pub fn face_name(&self, face: FaceState) -> String {
        match self {
            Self::Army { subtype, .. } => {
                if subtype.eq_ignore_ascii_case("army") {
                    "Army Token".to_owned()
                } else {
                    format!("{subtype} Army Token")
                }
            }
            Self::Incubator { .. } => match face {
                FaceState::Front => "Incubator Token".to_owned(),
                FaceState::Back => "Phyrexian Token".to_owned(),
            },
        }
    }

    pub const fn card_types(&self) -> &'static [CardType] {
        self.face_card_types(FaceState::Front)
    }

    pub const fn face_card_types(&self, face: FaceState) -> &'static [CardType] {
        match self {
            Self::Army { .. } => &[CardType::Creature],
            Self::Incubator { .. } => match face {
                FaceState::Front => &[CardType::Artifact],
                FaceState::Back => &[CardType::Artifact, CardType::Creature],
            },
        }
    }

    /// Subtypes with case-insensitive deduplication when `subtype` is `"Army"`.
    pub fn subtypes(&self) -> Vec<String> {
        self.face_subtypes(FaceState::Front)
    }

    pub fn face_subtypes(&self, face: FaceState) -> Vec<String> {
        match self {
            Self::Army { subtype, .. } => {
                if subtype.eq_ignore_ascii_case("army") {
                    vec!["Army".to_owned()]
                } else {
                    vec![subtype.clone(), "Army".to_owned()]
                }
            }
            Self::Incubator { .. } => match face {
                FaceState::Front => vec!["Incubator".to_owned()],
                FaceState::Back => vec!["Phyrexian".to_owned()],
            },
        }
    }

    pub const fn colors(&self) -> &'static [ManaColor] {
        match self {
            Self::Army { .. } => &[ManaColor::Black],
            Self::Incubator { .. } => &[],
        }
    }

    pub const fn base_power_toughness(&self) -> (i32, i32) {
        match self {
            Self::Army { .. } | Self::Incubator { .. } => (0, 0),
        }
    }

    pub const fn face_base_power_toughness(&self, face: FaceState) -> Option<(i32, i32)> {
        match self {
            Self::Army { .. } => Some((0, 0)),
            Self::Incubator { .. } => match face {
                FaceState::Front => None,
                FaceState::Back => Some((0, 0)),
            },
        }
    }
}

/// Active face of a transforming double-faced object (CR 712).
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum FaceState {
    #[default]
    Front,
    Back,
}

impl FaceState {
    pub const fn is_default(&self) -> bool {
        matches!(self, Self::Front)
    }

    pub const fn is_back(self) -> bool {
        matches!(self, Self::Back)
    }

    pub const fn toggled(self) -> Self {
        match self {
            Self::Front => Self::Back,
            Self::Back => Self::Front,
        }
    }
}

/// Identifies one door (half) of a Room split permanent (CR 709.5).
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum RoomDoor {
    Left,
    Right,
}

impl RoomDoor {
    pub const fn other(self) -> Self {
        match self {
            Self::Left => Self::Right,
            Self::Right => Self::Left,
        }
    }

    pub const fn index(self) -> usize {
        match self {
            Self::Left => 0,
            Self::Right => 1,
        }
    }

    pub const fn bit(self) -> u8 {
        match self {
            Self::Left => 0b01,
            Self::Right => 0b10,
        }
    }
}

/// Outcome of unlocking or locking one door on a `SharedTypeDoors` state.
///
/// `changed` is `false` when the door was already in the requested state so callers
/// never emit duplicate door-unlock or full-unlock events. `became_fully_unlocked`
/// is `true` only on the transition from one unlocked door to both doors unlocked.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct RoomDoorTransition {
    pub door: RoomDoor,
    pub door_name: String,
    pub unlocked: bool,
    pub changed: bool,
    pub became_fully_unlocked: bool,
}

/// Per-object shared-type door state for a Room split permanent (CR 709.5).
///
/// Matches the closed admission schema in `read_shared_type_doors`:
/// `faces` holds the two distinct printed door names `[left, right]`,
/// `unlocked_mask` stores the active door bitmask (`0b00..=0b11`), and
/// `printed` tracks whether the doors come from a printed Room definition.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SharedTypeDoors {
    pub faces: [String; 2],
    #[serde(default)]
    pub unlocked_mask: u8,
    pub printed: bool,
}

impl SharedTypeDoors {
    const ALL_DOORS_MASK: u8 = RoomDoor::Left.bit() | RoomDoor::Right.bit();

    /// Construct a new door state with both doors locked.
    pub fn new(
        left_face: impl Into<String>,
        right_face: impl Into<String>,
        printed: bool,
    ) -> Result<Self, StateError> {
        let doors = Self {
            faces: [left_face.into(), right_face.into()],
            unlocked_mask: 0,
            printed,
        };
        doors.validate()?;
        Ok(doors)
    }

    /// Construct a door state for battlefield entry.
    ///
    /// Cast-side arrivals pass `Some(RoomDoor::Left)` or `Some(RoomDoor::Right)` (CR 709.5b);
    /// uncast arrivals pass `None` so both doors enter locked (CR 709.5c).
    pub fn with_initial_door(
        faces: [String; 2],
        initial: Option<RoomDoor>,
        printed: bool,
    ) -> Result<Self, StateError> {
        let doors = Self {
            faces,
            unlocked_mask: initial.map_or(0, RoomDoor::bit),
            printed,
        };
        doors.validate()?;
        Ok(doors)
    }

    /// Construct from canonical unlocked door names (parity with `read_shared_type_doors`).
    pub fn from_unlocked_names(
        faces: [String; 2],
        unlocked: &[String],
        printed: bool,
    ) -> Result<Self, StateError> {
        let mut mask = 0u8;
        for name in unlocked {
            if name == &faces[0] {
                mask |= RoomDoor::Left.bit();
            } else if name == &faces[1] {
                mask |= RoomDoor::Right.bit();
            } else {
                return Err(StateError::InvalidMutation(
                    "unlocked door name does not match either Room face",
                ));
            }
        }
        let doors = Self {
            faces,
            unlocked_mask: mask,
            printed,
        };
        doors.validate()?;
        let canonical: Vec<&str> = doors.unlocked_names();
        let actual: Vec<&str> = unlocked.iter().map(String::as_str).collect();
        if actual != canonical {
            return Err(StateError::InvalidMutation(
                "unlocked door names must be unique and in printed door order",
            ));
        }
        Ok(doors)
    }

    pub fn validate(&self) -> Result<(), StateError> {
        if self.faces[0].is_empty()
            || self.faces[1].is_empty()
            || self.faces[0].trim() != self.faces[0]
            || self.faces[1].trim() != self.faces[1]
            || self.faces[0] == self.faces[1]
            || (self.unlocked_mask & !Self::ALL_DOORS_MASK) != 0
        {
            return Err(StateError::InvalidSnapshot(
                "invalid shared-type Room door faces or unlock mask",
            ));
        }
        Ok(())
    }

    pub const fn is_empty(&self) -> bool {
        self.unlocked_mask == 0
    }

    pub const fn is_unlocked(&self, door: RoomDoor) -> bool {
        (self.unlocked_mask & door.bit()) != 0
    }

    pub const fn is_fully_unlocked(&self) -> bool {
        self.unlocked_mask == Self::ALL_DOORS_MASK
    }

    pub fn face_name(&self, door: RoomDoor) -> &str {
        &self.faces[door.index()]
    }

    pub fn door_for_name(&self, name: &str) -> Option<RoomDoor> {
        if name == self.faces[0] {
            Some(RoomDoor::Left)
        } else if name == self.faces[1] {
            Some(RoomDoor::Right)
        } else {
            None
        }
    }

    pub fn unlocked_names(&self) -> Vec<&str> {
        let mut names = Vec::with_capacity(2);
        if self.is_unlocked(RoomDoor::Left) {
            names.push(self.faces[0].as_str());
        }
        if self.is_unlocked(RoomDoor::Right) {
            names.push(self.faces[1].as_str());
        }
        names
    }

    pub fn unlock_door(&mut self, door: RoomDoor) -> RoomDoorTransition {
        let was_unlocked = self.is_unlocked(door);
        let was_full = self.is_fully_unlocked();
        self.unlocked_mask |= door.bit();
        let changed = !was_unlocked;
        RoomDoorTransition {
            door,
            door_name: self.faces[door.index()].clone(),
            unlocked: true,
            changed,
            became_fully_unlocked: changed && !was_full && self.is_fully_unlocked(),
        }
    }

    pub fn lock_door(&mut self, door: RoomDoor) -> RoomDoorTransition {
        let was_unlocked = self.is_unlocked(door);
        self.unlocked_mask &= !door.bit();
        RoomDoorTransition {
            door,
            door_name: self.faces[door.index()].clone(),
            unlocked: false,
            changed: was_unlocked,
            became_fully_unlocked: false,
        }
    }

    pub fn unlock_by_name(&mut self, name: &str) -> Result<RoomDoorTransition, StateError> {
        let door = self
            .door_for_name(name)
            .ok_or(StateError::InvalidMutation(
                "door name does not match either Room face",
            ))?;
        Ok(self.unlock_door(door))
    }

    pub fn lock_by_name(&mut self, name: &str) -> Result<RoomDoorTransition, StateError> {
        let door = self
            .door_for_name(name)
            .ok_or(StateError::InvalidMutation(
                "door name does not match either Room face",
            ))?;
        Ok(self.lock_door(door))
    }

    /// Clear all unlocked doors (used when leaving the battlefield / flickering).
    pub fn clear_all(&mut self) {
        self.unlocked_mask = 0;
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum FaceDownForm {
    /// CR 701.34: Manifested permanent (2/2 colorless nameless creature; may turn face up for its mana cost if it is a creature card).
    Manifest,
    /// CR 702.37: Face-down permanent cast with morph (2/2 colorless nameless creature; turns face up via morph cost special action).
    Morph,
    /// CR 702.168: Face-down permanent cast with disguise (2/2 colorless nameless creature with ward {2}; turns face up via disguise cost special action).
    Disguise,
    /// CR 701.58: Cloaked permanent (2/2 colorless nameless creature with ward {2}; may turn face up for its mana cost if it is a creature card).
    Cloak,
    /// CR 702.37b: Face-down permanent cast with megamorph (2/2 colorless nameless creature; turns face up via megamorph cost special action with a +1/+1 counter).
    Megamorph,
}

impl FaceDownForm {
    /// CR 708.2: Face-down permanents are 2/2 creatures by default.
    pub const fn base_power_toughness(self) -> (i32, i32) {
        (2, 2)
    }

    /// CR 708.2: Face-down permanents have no name, no colors, and no subtypes.
    pub const fn is_colorless_nameless(self) -> bool {
        true
    }

    /// CR 701.58a / 702.168a: Disguise and cloak grant ward {2} while face down.
    pub const fn grants_ward_two(self) -> bool {
        matches!(self, Self::Disguise | Self::Cloak)
    }

    /// CR 116.2b / 708.5 / 708.6: Turning these face-down forms face up is a special action.
    pub const fn is_turn_face_up_special_action(self) -> bool {
        matches!(
            self,
            Self::Manifest | Self::Morph | Self::Disguise | Self::Cloak | Self::Megamorph
        )
    }

    /// CR 701.34b / 701.58b: Manifest and cloak turn face up by paying the card's printed mana cost if it is a creature card.
    pub const fn uses_printed_mana_cost(self) -> bool {
        matches!(self, Self::Manifest | Self::Cloak)
    }

    /// CR 702.37 / 702.168: Morph, disguise, and megamorph track an explicit turn-face-up keyword cost.
    pub const fn uses_face_down_keyword_cost(self) -> bool {
        matches!(self, Self::Morph | Self::Disguise | Self::Megamorph)
    }

    /// CR 702.37b: Turning a megamorph permanent face up puts a +1/+1 counter on it.
    pub const fn grants_megamorph_counter(self) -> bool {
        matches!(self, Self::Megamorph)
    }

    /// True when the printed definition may be turned face up via its printed mana cost (Manifest / Cloak).
    pub fn can_turn_face_up_with_mana_cost(self, definition: &CardDefinition) -> bool {
        self.uses_printed_mana_cost()
            && definition.has_type(CardType::Creature)
            && definition.mana_cost.is_some()
    }
}

/// Fail-closed metadata describing a face-down permanent's form and turn-face-up eligibility.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct FaceDownMetadata {
    pub(super) form: FaceDownForm,
    /// Explicit turn-face-up cost for Morph / Disguise / Megamorph (must be `None` for Manifest / Cloak).
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(super) turn_face_up_cost: Option<ManaCost>,
    /// Whether this face-down permanent currently qualifies for a turn-face-up special action.
    pub(super) can_turn_face_up: bool,
    /// Whether the underlying card is a permanent card (Manifest / Cloak eligibility).
    pub(super) card_is_permanent: bool,
    /// Whether the underlying card is a creature card (Manifest / Cloak printed-cost eligibility).
    pub(super) card_is_creature: bool,
}

impl FaceDownMetadata {
    /// Construct validated face-down metadata from a card's printed definition.
    pub(super) fn from_definition(
        form: FaceDownForm,
        definition: &CardDefinition,
        turn_face_up_cost: Option<ManaCost>,
    ) -> Result<Self, StateError> {
        let card_is_permanent = is_permanent_definition(definition);
        let card_is_creature = definition.has_type(CardType::Creature);
        let can_turn_face_up = match form {
            FaceDownForm::Manifest | FaceDownForm::Cloak => {
                if turn_face_up_cost.is_some() {
                    return Err(StateError::InvalidMutation(
                        "manifest and cloak use the printed mana cost, not a keyword cost",
                    ));
                }
                card_is_creature && definition.mana_cost.is_some()
            }
            FaceDownForm::Morph | FaceDownForm::Disguise | FaceDownForm::Megamorph => {
                if turn_face_up_cost.is_none() {
                    return Err(StateError::InvalidMutation(
                        "morph, disguise, and megamorph require a turn-face-up cost",
                    ));
                }
                true
            }
        };
        let metadata = Self {
            form,
            turn_face_up_cost,
            can_turn_face_up,
            card_is_permanent,
            card_is_creature,
        };
        metadata.validate()?;
        Ok(metadata)
    }

    /// Fail-closed invariant check for face-down metadata.
    pub(super) fn validate(&self) -> Result<(), StateError> {
        if self.card_is_creature && !self.card_is_permanent {
            return Err(StateError::InvalidSnapshot(
                "creature card must be classified as a permanent card",
            ));
        }
        match self.form {
            FaceDownForm::Manifest | FaceDownForm::Cloak => {
                if self.turn_face_up_cost.is_some() {
                    return Err(StateError::InvalidSnapshot(
                        "manifest and cloak cannot carry a separate keyword turn-face-up cost",
                    ));
                }
                if self.can_turn_face_up && (!self.card_is_permanent || !self.card_is_creature) {
                    return Err(StateError::InvalidSnapshot(
                        "manifest and cloak turn-face-up requires a permanent creature card",
                    ));
                }
            }
            FaceDownForm::Morph | FaceDownForm::Disguise | FaceDownForm::Megamorph => {
                if self.can_turn_face_up && self.turn_face_up_cost.is_none() {
                    return Err(StateError::InvalidSnapshot(
                        "morph, disguise, and megamorph turn-face-up requires a recorded cost",
                    ));
                }
            }
        }
        Ok(())
    }
}

pub(super) fn is_permanent_definition(definition: &CardDefinition) -> bool {
    definition.card_types.iter().any(|kind| {
        matches!(
            kind,
            CardType::Land
                | CardType::Creature
                | CardType::Artifact
                | CardType::Enchantment
                | CardType::Planeswalker
                | CardType::Battle
        )
    })
}

pub(super) fn deserialize_soulbond_pairs<'de, D>(
    deserializer: D,
) -> Result<Option<Vec<SoulbondPair>>, D::Error>
where
    D: Deserializer<'de>,
{
    Vec::deserialize(deserializer).map(Some)
}

impl State {
    pub(crate) fn commit_permanent_status_change(
        &mut self,
        object: ObjectRef,
        change: PermanentStatusChange,
    ) -> Result<PermanentStatuses, StateError> {
        let current = self.require_present_permanent(
            object,
            "permanent status change requires a present battlefield occurrence",
        )?;
        if self.rules_profile().edition() != super::RulesEdition::StateAuthority {
            return Err(StateError::InvalidMutation(
                "permanent status change requires a present battlefield occurrence",
            ));
        }
        let statuses = current
            .permanent_statuses
            .applying(change)
            .map_err(|_| StateError::InvalidMutation("invalid permanent status change"))?;
        self.object_mut(object)?.permanent_statuses = statuses;
        Ok(statuses)
    }

    pub(crate) fn set_world_supertype_timestamp(
        &mut self,
        object: ObjectRef,
        timestamp: u64,
    ) -> Result<(), StateError> {
        let current = self.require_present_permanent(
            object,
            "world supertype timestamp requires a present battlefield occurrence",
        )?;
        if self.rules_profile().edition() != super::RulesEdition::StateAuthority
            || current.face_down
            || timestamp == 0
            || timestamp > self.timestamp
            || (current.legacy_identity.is_none() && timestamp < current.timestamp)
        {
            return Err(StateError::InvalidMutation(
                "world supertype timestamp is outside this occurrence's clock",
            ));
        }
        self.object_mut(object)?.world_supertype_timestamp = Some(timestamp);
        Ok(())
    }

    pub(crate) fn clear_world_supertype_timestamp(
        &mut self,
        object: ObjectRef,
    ) -> Result<(), StateError> {
        self.require_present_permanent(
            object,
            "world supertype timestamp requires a present battlefield occurrence",
        )?;
        self.object_mut(object)?.world_supertype_timestamp = None;
        Ok(())
    }

    pub(super) fn validate_permanent_status_state(&self, card: &Card) -> Result<(), StateError> {
        if (card.world_supertype_timestamp.is_some() || !card.permanent_statuses.is_empty())
            && (self.rules_profile().edition() != super::RulesEdition::StateAuthority
                || card.zone != Zone::Battlefield
                || card.world_supertype_timestamp.is_some_and(|stamp| {
                    card.face_down
                        || stamp == 0
                        || stamp > self.timestamp
                        || (card.legacy_identity.is_none() && stamp < card.timestamp)
                })
                || card.permanent_statuses.validate().is_err())
        {
            return Err(StateError::InvalidSnapshot(
                "invalid retained permanent status",
            ));
        }
        Ok(())
    }

    pub(crate) fn commit_soulbond(
        &mut self,
        catalog: &Catalog,
        prepared: PreparedSoulbond,
    ) -> Result<SoulbondPair, StateError> {
        if self.rules_profile().state_modes().control_history
            != super::ControlHistoryMode::Continuity
        {
            return Err(StateError::InvalidMutation(
                "soulbond requires current continuity rules and an active controller",
            ));
        }
        self.require_live_seat(
            prepared.controller,
            "soulbond requires current continuity rules and an active controller",
        )?;
        let read = CharacteristicRead::new(self, catalog);
        let current = prepare_soulbond(
            &read,
            prepared.first.object,
            prepared.second.object,
            prepared.controller,
        )
        .map_err(|_| StateError::InvalidMutation("soulbond members are no longer eligible"))?;
        if prepared != current {
            return Err(StateError::InvalidMutation("soulbond continuity changed"));
        }
        let expired = expired_soulbond_pairs(&read)
            .map_err(|_| StateError::InvalidMutation("cannot reconcile soulbond pairs"))?;
        let pair = SoulbondPair {
            id: self.next_timestamp()?,
            controller: current.controller,
            first: current.first,
            second: current.second,
        };
        for member in pair.members() {
            let card = self
                .object_mut(member.object)
                .expect("eligible soulbond member");
            card.source_continuity
                .get_or_insert_with(SourceContinuityHistory::default);
        }
        self.remove_soulbond_pairs(&expired);
        self.soulbond_pairs.get_or_insert_with(Vec::new).push(pair);
        Ok(pair)
    }

    pub(crate) fn reconcile_soulbond(
        &mut self,
        catalog: &Catalog,
    ) -> Result<Vec<SoulbondPair>, StateError> {
        let expired = expired_soulbond_pairs(&CharacteristicRead::new(self, catalog))
            .map_err(|_| StateError::InvalidMutation("cannot reconcile soulbond pairs"))?;
        self.remove_soulbond_pairs(&expired);
        Ok(expired)
    }

    fn remove_soulbond_pairs(&mut self, expired: &[SoulbondPair]) {
        if let Some(pairs) = &mut self.soulbond_pairs {
            let ids: BTreeSet<_> = expired.iter().map(|pair| pair.id).collect();
            pairs.retain(|pair| !ids.contains(&pair.id));
        }
    }

    pub(super) fn forget_soulbond_member(&mut self, object: ObjectRef) {
        if let Some(pairs) = &mut self.soulbond_pairs {
            pairs.retain(|pair| pair.partner(object).is_none());
        }
    }

    pub(super) fn validate_retained_soulbond(&self, catalog: &Catalog) -> Result<(), StateError> {
        let Some(pairs) = &self.soulbond_pairs else {
            return Ok(());
        };
        if self.rules_profile().state_modes().control_history
            != super::ControlHistoryMode::Continuity
            || pairs.last().is_some_and(|pair| pair.id > self.timestamp)
            || pairs.windows(2).any(|pair| pair[0].id >= pair[1].id)
            || pairs.iter().any(|pair| {
                !self
                    .player(pair.controller)
                    .is_ok_and(|player| player.in_game)
            })
        {
            return Err(StateError::InvalidSnapshot(
                "invalid soulbond clock or controller",
            ));
        }
        validate_soulbond_book(&CharacteristicRead::new(self, catalog))
            .map_err(|_| StateError::InvalidSnapshot("invalid retained soulbond pair"))
    }

    pub(crate) fn set_battle_protector(
        &mut self,
        catalog: &Catalog,
        object: ObjectRef,
        protector: SeatId,
    ) -> Result<(), StateError> {
        let current = self.require_present_permanent(
            object,
            "Battle protector requires the current Battle and an eligible opponent",
        )?;
        self.require_live_seat(
            protector,
            "Battle protector requires the current Battle and an eligible opponent",
        )?;
        if catalog.schema_version() < 6
            || current.face_down
            || current.face_state != FaceState::Front
            || protector == current.controller
            || !catalog
                .card(&current.definition)
                .is_some_and(|card| card.has_type(CardType::Battle))
        {
            return Err(StateError::InvalidMutation(
                "Battle protector requires the current Battle and an eligible opponent",
            ));
        }
        self.object_mut(object)?.battle_protector = Some(protector);
        Ok(())
    }

    pub(crate) fn start_source_continuity(
        &mut self,
        object: ObjectRef,
    ) -> Result<SourceContinuityHistory, StateError> {
        if self.rules_profile().state_modes().control_history
            != super::ControlHistoryMode::Continuity
        {
            return Err(StateError::Unsupported(
                "source continuity needs its active control rule mode",
            ));
        }
        self.require_present_permanent(
            object,
            "source continuity needs a present battlefield occurrence",
        )?;
        let card = self.object_mut(object).expect("checked permanent");
        Ok(*card
            .source_continuity
            .get_or_insert_with(SourceContinuityHistory::default))
    }

    pub(crate) fn apply_phase_status_updates(
        &mut self,
        updates: &[PhaseStatusUpdate],
    ) -> Result<(), StateError> {
        if !updates.is_empty() && self.rules_profile().layers_modes().phasing.is_none() {
            return Err(StateError::Unsupported(
                "phasing needs an active lifecycle mode",
            ));
        }
        let mut seen = BTreeSet::new();
        let mut plan = Vec::with_capacity(updates.len());
        let mut clock = self.timestamp;
        for update in updates {
            let card = self.object(update.object)?;
            if card.zone != Zone::Battlefield
                || !seen.insert(update.object)
                || card.phasing_record != update.expected
                || card.phased_out != update.expected.is_some()
                || (update.tap_on_return && (update.expected.is_none() || update.after.is_some()))
                || (update.expected == update.after && !update.tap_on_return)
            {
                return Err(StateError::InvalidMutation(
                    "phasing plan differs from the current exact battlefield state",
                ));
            }
            if let Some(record) = update.after {
                self.validate_phase_record(update.object, record)?;
            }
            let mut continuity = card.source_continuity;
            if update.expected.is_some() != update.after.is_some() {
                let transition = if update.after.is_some() {
                    SourceTransition::PhasedOut
                } else {
                    SourceTransition::PhasedIn
                };
                continuity = continued_source(continuity, transition, &mut clock)?;
            }
            if update.tap_on_return && !card.tapped {
                continuity = continued_source(continuity, SourceTransition::Tapped, &mut clock)?;
            }
            plan.push((update, continuity));
        }
        for (update, continuity) in plan {
            if update.expected.is_none() && update.after.is_some() {
                self.forget_soulbond_member(update.object);
                crate::game::layers::expire_tapped_source_modifiers(self, update.object);
                crate::game::layers::expire_bound_land_source(self, update.object, true);
            }
            let card = self
                .object_mut(update.object)
                .expect("preflighted phasing occurrence");
            card.phasing_record = update.after;
            card.phased_out = update.after.is_some();
            card.tapped |= update.tap_on_return;
            card.source_continuity = continuity;
        }
        self.timestamp = clock;
        Ok(())
    }

    fn validate_phase_record(
        &self,
        object: ObjectRef,
        record: PhasingRecord,
    ) -> Result<(), StateError> {
        record
            .validate()
            .map_err(|_| StateError::InvalidSnapshot("invalid phasing return shape"))?;
        self.player(record.return_seat)?;
        match record.remembered_attachment {
            Some(super::AttachmentTarget::Object(host))
                if host == object || !self.recognized_incarnation(host) =>
            {
                return Err(StateError::InvalidSnapshot(
                    "phasing attachment occurrence is unknown",
                ));
            }
            Some(super::AttachmentTarget::Player(seat)) => {
                self.player(seat)?;
            }
            _ => {}
        }
        let source = match record.return_rule {
            PhaseReturn::WhileSourceControlled {
                source, controller, ..
            } => {
                self.player(controller)?;
                Some(source)
            }
            PhaseReturn::UntilSourceLeaves { source, .. } => Some(source),
            _ => None,
        };
        if source.is_some_and(|source| !self.recognized_incarnation(source)) {
            return Err(StateError::InvalidSnapshot(
                "phasing return source occurrence is unknown",
            ));
        }
        Ok(())
    }

    pub(super) fn validate_phasing_and_continuity(&self, card: &Card) -> Result<(), StateError> {
        if card.phased_out != card.phasing_record.is_some() {
            return Err(StateError::InvalidSnapshot(
                "phased status conflicts with its return record",
            ));
        }
        if let Some(record) = card.phasing_record {
            if self.rules_profile().layers_modes().phasing.is_none()
                || card.zone != Zone::Battlefield
            {
                return Err(StateError::InvalidSnapshot(
                    "phasing record is outside its admitted battlefield scope",
                ));
            }
            self.validate_phase_record(card.reference(), record)?;
        }
        if let Some(history) = card.source_continuity {
            if self.rules_profile().state_modes().control_history
                != super::ControlHistoryMode::Continuity
                || card.zone != Zone::Battlefield
                || history.last_control_timestamp > self.timestamp
                || history.last_tap_timestamp > self.timestamp
                || history.last_phase_in_timestamp > self.timestamp
                || (history.control_epoch == 0) != (history.last_control_timestamp == 0)
            {
                return Err(StateError::InvalidSnapshot(
                    "source continuity clocks are outside their actual rules state",
                ));
            }
        }
        Ok(())
    }

    /// Return the active face of a face-up occurrence (`None` if unknown or face down).
    pub fn face_state(&self, occurrence: ObjectRef) -> Option<FaceState> {
        let card = self.object(occurrence).ok()?;
        (!card.face_down).then_some(card.face_state())
    }

    pub fn is_transformed(&self, occurrence: ObjectRef) -> bool {
        self.object(occurrence).is_ok_and(|card| {
            !card.face_down && card.face_state == FaceState::Back
                && card.transformed_timestamp.is_some()
        })
    }

    pub fn transformed_timestamp(&self, occurrence: ObjectRef) -> Option<u64> {
        self.object(occurrence).ok()?.transformed_timestamp
    }

    /// CR 710: change the status of this permanent once, without moving it.
    pub(crate) fn flip_permanent(
        &mut self,
        catalog: &Catalog,
        occurrence: ObjectRef,
    ) -> Result<bool, StateError> {
        if catalog.schema_version() < 6 {
            return Err(StateError::Unsupported("flipping requires catalog schema v6"));
        }
        let Ok(card) = self.object(occurrence) else {
            return Ok(false);
        };
        if card.zone != Zone::Battlefield || card.phased_out || card.face_down || card.flipped {
            return Ok(false);
        }
        if card.face_state != FaceState::Front || card.transformed_timestamp.is_some()
            || !catalog.card(&card.definition).is_some_and(|definition| {
                definition.layout == CardLayout::Flip && definition.secondary_face.is_some()
            }) {
            return Ok(false);
        }
        self.object_mut(occurrence)?.flipped = true;
        self.reconcile_soulbond(catalog)?;
        Ok(true)
    }

    /// CR 701.27 / 712.18: transform a present face-up permanent between `Front`
    /// and `Back` without changing zone or incarnation. Fails closed on schema < 6,
    /// face-down permanents (CR 712.16), and non-token copies (`ObjectKind::Copy`).
    pub(crate) fn transform_object(
        &mut self,
        catalog: &Catalog,
        occurrence: ObjectRef,
    ) -> Result<FaceState, StateError> {
        let face = self.change_transform_face(catalog, occurrence)?;
        self.reconcile_soulbond(catalog)?;
        Ok(face)
    }

    /// Every member was selected before any face changed. Reconcile lasting
    /// relationships against the completed simultaneous transformation.
    pub(crate) fn transform_cohort(
        &mut self,
        catalog: &Catalog,
        members: &[ObjectRef],
    ) -> Result<(), StateError> {
        for &member in members {
            self.change_transform_face(catalog, member)?;
        }
        self.reconcile_soulbond(catalog).map(|_| ())
    }

    fn change_transform_face(
        &mut self,
        catalog: &Catalog,
        occurrence: ObjectRef,
    ) -> Result<FaceState, StateError> {
        if catalog.schema_version() < 6 {
            return Err(StateError::Unsupported(
                "transforming double-faced objects require catalog schema v6 or newer",
            ));
        }
        let card = self.require_present_permanent(
            occurrence,
            "transform requires a phased-in battlefield permanent",
        )?;
        if card.face_down || card.kind == ObjectKind::Copy
            || catalog.card(&card.definition).is_some_and(|definition| definition.layout == CardLayout::Flip)
        {
            return Err(StateError::InvalidMutation("permanent cannot transform"));
        }
        let next_face = card.face_state.toggled();
        let stamp = self.next_timestamp()?;
        let card = self.object_mut(occurrence)?;
        card.face_state = next_face;
        card.transformed_timestamp = Some(stamp);
        if next_face == FaceState::Back {
            card.battle_protector = None;
            card.saga_final_chapter = None;
            card.world_supertype_timestamp = None;
        }
        Ok(next_face)
    }

    /// CR 701.27f: transform only if this permanent has not already transformed
    /// at or after `ability_timestamp`.
    pub(crate) fn transform_object_if_untransformed_since(
        &mut self,
        catalog: &Catalog,
        occurrence: ObjectRef,
        ability_timestamp: u64,
    ) -> Result<Option<FaceState>, StateError> {
        if catalog.schema_version() < 6 {
            return Err(StateError::Unsupported(
                "transforming double-faced objects require catalog schema v6 or newer",
            ));
        }
        if ability_timestamp == 0 || ability_timestamp > self.timestamp {
            return Err(StateError::InvalidMutation(
                "transform guard timestamp is outside the game clock",
            ));
        }
        let card = self.require_present_permanent(
            occurrence,
            "transform requires a phased-in battlefield permanent",
        )?;
        if card.face_down || card.kind == ObjectKind::Copy {
            return Err(StateError::InvalidMutation(
                "face-down permanents and non-token copies cannot transform",
            ));
        }
        if card
            .transformed_timestamp
            .is_some_and(|stamp| stamp >= ability_timestamp)
        {
            return Ok(None);
        }
        self.transform_object(catalog, occurrence).map(Some)
    }

    /// Place a fresh battlefield arrival onto its transformed (`Back`) face (CR 712.14a).
    pub(crate) fn install_transformed_entry(
        &mut self,
        catalog: &Catalog,
        occurrence: ObjectRef,
    ) -> Result<(), StateError> {
        if catalog.schema_version() < 6 {
            return Err(StateError::Unsupported(
                "transforming double-faced objects require catalog schema v6 or newer",
            ));
        }
        let card = self.require_present_permanent(
            occurrence,
            "transformed entry requires a fresh battlefield permanent",
        )?;
        if card.kind == ObjectKind::Copy
            || card.incarnation == 0
            || card.face_down
            || card.face_state != FaceState::Front
            || card.transformed_timestamp.is_some()
            || card.battle_protector.is_some()
            || card.saga_final_chapter.is_some()
        {
            return Err(StateError::InvalidMutation(
                "transformed entry requires a clean front-face arrival",
            ));
        }
        let stamp = self.next_timestamp()?;
        let card = self.object_mut(occurrence)?;
        card.face_state = FaceState::Back;
        card.transformed_timestamp = Some(stamp);
        Ok(())
    }

    /// Install a selected face on the new stack or modal permanent incarnation
    /// before any observer sees the zone arrival.
    pub(crate) fn install_declared_back_face(
        &mut self,
        catalog: &Catalog,
        arrival: ObjectRef,
        destination: Zone,
    ) -> Result<(), StateError> {
        let object = self.object(arrival)?;
        let definition = catalog.card(&object.definition)
            .ok_or(StateError::InvalidMutation("selected face has no registered definition"))?;
        let allowed = match destination {
            Zone::Stack => (definition.layout.allows_back_face_on_stack()
                && (definition.layout != CardLayout::Prepare || object.kind == ObjectKind::Copy))
                || crate::game::effects::siege_defeat::back_spell(definition).is_some(),
            Zone::Battlefield => definition.layout.allows_non_transformed_back_on_battlefield(),
            _ => false,
        };
        if catalog.schema_version() < 6 || !allowed || definition.secondary_face.is_none()
            || object.zone != destination || object.face_down
            || !(object.kind.is_card()
                || (object.kind == ObjectKind::Copy && object.copied_token_form.is_some()))
            || object.face_state != FaceState::Front || object.transformed_timestamp.is_some()
        {
            return Err(StateError::InvalidMutation("invalid selected face arrival"));
        }
        self.object_mut(arrival)?.face_state = FaceState::Back;
        Ok(())
    }

    pub(crate) fn install_room_entry(
        &mut self, catalog: &Catalog, object: ObjectRef, initial: Option<RoomDoor>,
    ) -> Result<(), StateError> {
        let card = self.object_mut(object)?;
        if card.zone != Zone::Battlefield || card.face_down || card.unlocked_doors.is_some() {
            return Err(StateError::InvalidMutation("invalid Room battlefield arrival"));
        }
        let definition = catalog.card(&card.definition)
            .ok_or(StateError::InvalidMutation("Room definition is missing"))?;
        let names = definition.printed_room_faces()
            .ok_or(StateError::InvalidMutation("Room definition is not a shared-type split"))?;
        card.unlocked_doors = Some(SharedTypeDoors::with_initial_door(
            names.map(str::to_owned), initial, true,
        )?);
        Ok(())
    }

    pub(crate) fn unlock_room_door(
        &mut self, object: ObjectRef, actor: SeatId, door: RoomDoor,
    ) -> Result<RoomDoorTransition, StateError> {
        let card = self.object_mut(object)?;
        if card.zone != Zone::Battlefield || card.face_down || card.phased_out || card.controller != actor {
            return Err(StateError::InvalidMutation("Room unlock requires a live controlled Room"));
        }
        let doors = card.unlocked_doors.as_mut()
            .ok_or(StateError::InvalidMutation("Room unlock lacks its shared-type state"))?;
        if doors.is_unlocked(door) {
            return Err(StateError::InvalidMutation("Room door is already unlocked"));
        }
        Ok(doors.unlock_door(door))
    }

    pub(super) fn validate_face_state(
        &self,
        catalog: &Catalog,
        card: &Card,
    ) -> Result<(), StateError> {
        if card.flipped {
            if catalog.schema_version() >= 6 && card.zone == Zone::Battlefield
                && card.face_state == FaceState::Front && card.transformed_timestamp.is_none()
                && catalog.card(&card.definition).is_some_and(|definition| {
                    definition.layout == CardLayout::Flip && definition.secondary_face.is_some()
                })
            {
                return Ok(());
            }
            return Err(StateError::InvalidSnapshot("invalid flipped permanent status"));
        }
        if card.face_state == FaceState::Front && card.transformed_timestamp.is_none() {
            return Ok(());
        }
        if catalog.schema_version() < 6 {
            return Err(StateError::Unsupported(
                "transforming double-faced objects require catalog schema v6 or newer",
            ));
        }
        if card.face_down {
            return Err(StateError::InvalidSnapshot("invalid transformed face state scope"));
        }
        if card.face_state == FaceState::Back && card.transformed_timestamp.is_none() {
            let layout = catalog.card(&card.definition)
                .filter(|def| def.secondary_face.is_some())
                .map(|def| def.layout);
            let allowed = match card.zone {
                // CR 712.11: ModalDfc back face may enter/exist on battlefield without transform.
                Zone::Battlefield => {
                    layout.is_some_and(CardLayout::allows_non_transformed_back_on_battlefield)
                }
                // CR 712.11 / CR 715.3b: ModalDfc and Adventure back faces may exist on stack.
                Zone::Stack => layout.is_some_and(|layout| layout.allows_back_face_on_stack()
                    && (layout != CardLayout::Prepare || card.kind == ObjectKind::Copy))
                    || catalog.card(&card.definition)
                        .and_then(crate::game::effects::siege_defeat::back_spell).is_some(),
                _ => false,
            };
            if allowed && (card.kind.is_card()
                || (card.kind == ObjectKind::Copy && card.copied_token_form.is_some()))
            {
                return Ok(());
            }
        }
        if card.zone != Zone::Battlefield || card.kind == ObjectKind::Copy {
            return Err(StateError::InvalidSnapshot(
                "invalid transformed face state scope",
            ));
        }
        match card.transformed_timestamp {
            Some(stamp) if stamp > 0 && stamp <= self.timestamp && stamp >= card.timestamp => Ok(()),
            _ => Err(StateError::InvalidSnapshot(
                "invalid transformed face timestamp",
            )),
        }
    }

    /// Return the persisted final chapter number for a face-up battlefield Saga.
    pub fn saga_final_chapter(&self, occurrence: ObjectRef) -> Option<u32> {
        let card = self.require_battlefield_object(occurrence).ok()?;
        (!card.face_down && card.face_state == FaceState::Front)
            .then_some(card.saga_final_chapter)
            .flatten()
    }

    /// Current lore counter count on a present battlefield object (`0` if absent).
    pub fn saga_lore_counters(&self, occurrence: ObjectRef) -> u32 {
        self.require_present_permanent(occurrence, "lore counters require a present permanent")
            .ok()
            .and_then(|card| card.counters.get("lore").copied())
            .unwrap_or(0)
    }

    /// CR 704.5s predicate: true when a face-up battlefield Saga has lore counters
    /// greater than or equal to its recorded `final_chapter`.
    pub fn saga_is_at_final_chapter(&self, occurrence: ObjectRef) -> bool {
        let Some(final_chapter) = self.saga_final_chapter(occurrence) else {
            return false;
        };
        self.require_present_permanent(occurrence, "saga requires a present permanent")
            .is_ok_and(|card| card.counters.get("lore").copied().unwrap_or(0) >= final_chapter)
    }

    pub(crate) fn set_saga_final_chapter(
        &mut self,
        catalog: &Catalog,
        occurrence: ObjectRef,
        final_chapter: u32,
    ) -> Result<(), StateError> {
        if catalog.schema_version() < 6 {
            return Err(StateError::Unsupported(
                "Saga chapter tracking requires catalog schema v6 or newer",
            ));
        }
        if final_chapter == 0 {
            return Err(StateError::InvalidMutation(
                "Saga final chapter must be at least 1",
            ));
        }
        let card = self.require_present_permanent(
            occurrence,
            "Saga final chapter requires a phased-in battlefield permanent",
        )?;
        if card.face_down
            || card.face_state != FaceState::Front
            || !catalog
                .card(&card.definition)
                .is_some_and(is_saga_definition)
        {
            return Err(StateError::InvalidMutation(
                "Saga final chapter requires a face-up Enchantment Saga",
            ));
        }
        self.object_mut(occurrence)?.saga_final_chapter = Some(final_chapter);
        Ok(())
    }

    pub(crate) fn clear_saga_final_chapter(
        &mut self,
        occurrence: ObjectRef,
    ) -> Result<(), StateError> {
        self.require_present_permanent(
            occurrence,
            "Saga final chapter requires a phased-in battlefield permanent",
        )?;
        self.object_mut(occurrence)?.saga_final_chapter = None;
        Ok(())
    }

    pub(super) fn validate_saga_state(
        &self,
        catalog: &Catalog,
        card: &Card,
        definition: &CardDefinition,
    ) -> Result<(), StateError> {
        let Some(final_chapter) = card.saga_final_chapter else {
            return Ok(());
        };
        if catalog.schema_version() < 6 {
            return Err(StateError::Unsupported(
                "Saga chapter tracking requires catalog schema v6 or newer",
            ));
        }
        if final_chapter == 0
            || card.zone != Zone::Battlefield
            || card.face_down
            || card.face_state != FaceState::Front
            || !is_saga_definition(definition)
        {
            return Err(StateError::InvalidSnapshot(
                "invalid retained Saga final chapter state",
            ));
        }
        Ok(())
    }

    pub fn copied_token_form(&self, occurrence: ObjectRef) -> Option<&CopiedTokenForm> {
        self.object(occurrence).ok()?.copied_token_form.as_ref()
    }

    pub fn synthetic_token_form(&self, occurrence: ObjectRef) -> Option<&SyntheticTokenForm> {
        self.object(occurrence).ok()?.synthetic_token_form.as_ref()
    }

    /// Create a 0/0 black `[subtype]` Army creature token (CR 701.44a) without
    /// requiring a pre-registered `TokenDefinition` `CardId` in the catalog.
    ///
    /// Reuses `source`'s real catalog `CardId` strictly as a provenance anchor
    /// (works even if `source` is a non-permanent spell or has since changed
    /// zones to the graveyard or ceased as a token). Callers must never copy
    /// characteristics or abilities from the anchor `Card::definition`.
    pub(crate) fn create_synthetic_army_token(
        &mut self,
        catalog: &Catalog,
        owner: SeatId,
        controller: SeatId,
        source: ObjectRef,
        subtype: String,
    ) -> Result<ObjectRef, StateError> {
        if catalog.schema_version() < 6 {
            return Err(StateError::Unsupported(
                "synthetic Army tokens require catalog schema v6 or newer",
            ));
        }
        self.require_live_seat(owner, "synthetic Army token owner is no longer in the game")?;
        self.require_live_seat(
            controller,
            "synthetic Army token controller is no longer in the game",
        )?;
        let form = SyntheticTokenForm::Army { source, subtype };
        form.validate()?;
        let definition = self
            .provenance_definition(source)
            .cloned()
            .ok_or(StateError::InvalidMutation(
                "synthetic Army token source is not a recognized object incarnation",
            ))?;
        if catalog.card(&definition).is_none() {
            return Err(StateError::UnknownCard(definition));
        }
        let occurrence = self.insert_token(definition, owner, controller)?;
        self.object_mut(occurrence)?.synthetic_token_form = Some(form);
        Ok(occurrence)
    }

    /// Create a double-faced Incubator / Phyrexian token (CR 701.50a / 111.10i)
    /// without requiring a pre-registered `TokenDefinition` `CardId` in the catalog.
    ///
    /// Reuses `source`'s real catalog `CardId` strictly as a provenance anchor.
    /// Callers must never copy characteristics or abilities from the anchor
    /// `Card::definition`. Entering `+1/+1` counters are applied by the caller.
    pub(crate) fn create_synthetic_incubator_token(
        &mut self,
        catalog: &Catalog,
        owner: SeatId,
        controller: SeatId,
        source: ObjectRef,
    ) -> Result<ObjectRef, StateError> {
        if catalog.schema_version() < 6 {
            return Err(StateError::Unsupported(
                "synthetic Incubator tokens require catalog schema v6 or newer",
            ));
        }
        self.require_live_seat(
            owner,
            "synthetic Incubator token owner is no longer in the game",
        )?;
        self.require_live_seat(
            controller,
            "synthetic Incubator token controller is no longer in the game",
        )?;
        let form = SyntheticTokenForm::Incubator { source };
        form.validate()?;
        let definition = self
            .provenance_definition(source)
            .cloned()
            .ok_or(StateError::InvalidMutation(
                "synthetic Incubator token source is not a recognized object incarnation",
            ))?;
        if catalog.card(&definition).is_none() {
            return Err(StateError::UnknownCard(definition));
        }
        let occurrence = self.insert_token(definition, owner, controller)?;
        self.object_mut(occurrence)?.synthetic_token_form = Some(form);
        Ok(occurrence)
    }

    /// Materialize a copied token from a live face-up creature card in
    /// `Zone::Graveyard`, or in `Zone::Exile` when the caller (e.g.
    /// `effects::tokens::plan_graveyard_copy` for Embalm/Eternalize) has
    /// verified the graveyard-to-exile paid departure. Non-graveyard/non-exile
    /// zones, face-down cards, non-card objects, and schema < 6 are rejected.
    pub(crate) fn create_copied_token(
        &mut self,
        catalog: &Catalog,
        owner: SeatId,
        controller: SeatId,
        form: CopiedTokenForm,
    ) -> Result<ObjectRef, StateError> {
        let source = self.object(form.source)?;
        if catalog.schema_version() < 6
            || !matches!(source.zone, Zone::Graveyard | Zone::Exile)
            || source.kind != ObjectKind::Card
            || source.definition != form.definition
            || source.face_down
            || !self.player(owner)?.in_game
            || !self.player(controller)?.in_game
            || !copiable_graveyard_creature(catalog, &form)
        {
            return Err(StateError::Unsupported(
                "copy token lacks its admitted exact graveyard or exiled creature",
            ));
        }
        let occurrence = self.insert_token(form.definition.clone(), owner, controller)?;
        self.object_mut(occurrence)?.copied_token_form = Some(form);
        Ok(occurrence)
    }

    pub(crate) fn copy_departed_squad_source(
        &mut self, catalog: &Catalog, controller: SeatId, source: ObjectRef, entry: EventId,
    ) -> Result<ObjectRef, StateError> {
        self.require_live_seat(controller, "squad copy controller left the game")?;
        let Some(receipt) = events::departure(self, source) else {
            return Err(StateError::InvalidMutation("squad source has no departure facts"));
        };
        if catalog.schema_version() < 6 || !receipt.facts.ordinary_squad_source
            || receipt.event <= entry || receipt.before.origin != Zone::Battlefield
            || !receipt.before.is_physical_card()
            || !receipt.effective().is_some_and(|facts| facts.reference == source)
            || !matches!(events::event_at(self, entry).map(|row| &row.kind),
                Some(EventKind::ZoneChanged { origin:Zone::Stack, destination:Zone::Battlefield,
                    to:Some(arrival), details:Some(details), .. })
                    if *arrival == source && details.paid_entry_copy.as_ref().is_some_and(|paid| paid.count > 0))
        {
            return Err(StateError::InvalidMutation("squad copy lacks exact paid arrival and departure"));
        }
        let form = CopiedTokenForm {
            definition: receipt.before.definition.clone(), source, additional_type:None, exception:None,
        };
        if !copiable_token_definition(catalog, &form) {
            return Err(StateError::Unsupported("squad departure lacks a copiable permanent definition"));
        }
        let occurrence = self.insert_token(form.definition.clone(), controller, controller)?;
        self.object_mut(occurrence)?.copied_token_form = Some(form);
        Ok(occurrence)
    }

    /// Create a token copy of a present face-up battlefield permanent (CR 707.2)
    /// for `Operation::CreateTokenCopy`. Supports any permanent type and tokens;
    /// fails closed on face-down sources and schema < 6.
    pub(crate) fn create_token_copy_of_permanent(
        &mut self,
        catalog: &Catalog,
        owner: SeatId,
        controller: SeatId,
        source: ObjectRef,
        tapped: bool,
        additional_type: Option<CardType>,
    ) -> Result<ObjectRef, StateError> {
        self.create_token_copy_of_permanent_with_exception(
            catalog,
            owner,
            controller,
            source,
            tapped,
            additional_type,
            None,
        )
    }

    /// Create a token copy of a present face-up battlefield permanent (CR 707.2)
    /// with an optional CR 707.9 copy-exception overlay. Fails closed on
    /// face-down sources, schema < 6, or invalid copy exceptions.
    pub(crate) fn create_token_copy_of_permanent_with_exception(
        &mut self,
        catalog: &Catalog,
        owner: SeatId,
        controller: SeatId,
        source: ObjectRef,
        tapped: bool,
        additional_type: Option<CardType>,
        exception: Option<TokenCopyException>,
    ) -> Result<ObjectRef, StateError> {
        if catalog.schema_version() < 6 {
            return Err(StateError::Unsupported(
                "token copy creation requires catalog schema v6 or newer",
            ));
        }
        self.require_live_seat(owner, "token copy owner is no longer in the game")?;
        self.require_live_seat(controller, "token copy controller is no longer in the game")?;
        let source_card = self.require_present_permanent(
            source,
            "token copy source must be a phased-in battlefield permanent",
        )?;
        if source_card.face_down {
            return Err(StateError::Unsupported(
                "copying a face-down permanent is not supported without a face-down token form",
            ));
        }
        let form = CopiedTokenForm {
            definition: source_card.definition.clone(),
            source,
            additional_type,
            exception: exception.and_then(TokenCopyException::into_option),
        };
        if !copiable_token_definition(catalog, &form) {
            return Err(StateError::InvalidMutation(
                "token copy requires a supported permanent definition, additional type, and copy exception",
            ));
        }
        let occurrence = self.insert_token(form.definition.clone(), owner, controller)?;
        let card = self.object_mut(occurrence)?;
        card.copied_token_form = Some(form);
        card.tapped = tapped;
        Ok(occurrence)
    }

    /// Create a non-token copy (`ObjectKind::Copy`, CR 704.5e / 707.10 / 707.12)
    /// of a live face-up object in `Zone::Stack` or `Zone::Battlefield`.
    /// Callers inserting into `Zone::Stack` must push the corresponding
    /// `StackKind::Spell` entry referencing this object before `State::validate`.
    pub(crate) fn create_copy_of_object(
        &mut self,
        catalog: &Catalog,
        owner: SeatId,
        controller: SeatId,
        source: ObjectRef,
        zone: Zone,
        tapped: bool,
        additional_type: Option<CardType>,
    ) -> Result<ObjectRef, StateError> {
        if catalog.schema_version() < 6 {
            return Err(StateError::Unsupported(
                "non-token copy creation requires catalog schema v6 or newer",
            ));
        }
        if !matches!(zone, Zone::Stack | Zone::Battlefield) {
            return Err(StateError::WrongZone(zone));
        }
        if tapped && zone != Zone::Battlefield {
            return Err(StateError::InvalidMutation(
                "only a battlefield copy may enter tapped",
            ));
        }
        if !matches!(additional_type, None | Some(CardType::Artifact)) {
            return Err(StateError::InvalidMutation(
                "unsupported additional type on copied object",
            ));
        }
        self.require_live_seat(owner, "copy owner is no longer in the game")?;
        self.require_live_seat(controller, "copy controller is no longer in the game")?;
        let source_card = self.object(source)?;
        if source_card.face_down || source_card.zone == Zone::Outside {
            return Err(StateError::InvalidMutation(
                "copy source must be a live face-up object",
            ));
        }
        let definition = catalog
            .card(&source_card.definition)
            .ok_or_else(|| StateError::UnknownCard(source_card.definition.clone()))?;
        if definition.token
            || (zone == Zone::Battlefield && !is_permanent_definition(definition))
        {
            return Err(StateError::InvalidMutation(
                "non-token copy requires a non-token definition valid for the target zone",
            ));
        }
        let back = definition.live_secondary_face(source_card).is_some();
        if back && !(zone == Zone::Stack && source_card.zone == Zone::Stack
            && definition.layout.allows_back_face_on_stack())
        {
            return Err(StateError::Unsupported("copying this active secondary permanent needs its copiable face"));
        }
        let form = CopiedTokenForm {
            definition: source_card.definition.clone(),
            source,
            additional_type,
            exception: None,
        };
        let occurrence = self.insert_copy(form.definition.clone(), owner, controller, zone, tapped)?;
        self.object_mut(occurrence)?.copied_token_form = Some(form);
        if back {
            self.install_declared_back_face(catalog, occurrence, Zone::Stack)?;
        }
        Ok(occurrence)
    }

    /// Stage a castable copy in exile inside one resolving choice transaction.
    pub(crate) fn create_cipher_copy(
        &mut self, actor: SeatId, original: ObjectRef,
    ) -> Result<ObjectRef, StateError> {
        self.require_live_seat(actor, "Cipher caster left the game")?;
        let card = self.object(original)?;
        if card.zone != Zone::Exile || card.face_down || card.kind != ObjectKind::Card {
            return Err(StateError::InvalidMutation("Cipher may copy only its face-up card in exile"));
        }
        let definition = card.definition.clone();
        let copy = self.insert_card(super::FixtureCard {
            definition: definition.clone(), owner: actor, controller: actor, zone: Zone::Exile,
            tapped: false, commander: false,
        }, ObjectKind::Copy)?;
        self.object_mut(copy)?.copied_token_form = Some(CopiedTokenForm {
            definition, source: original, additional_type: None, exception: None,
        });
        Ok(copy)
    }

    /// Return the persisted `FaceDownForm` for a battlefield face-down occurrence,
    /// defaulting legacy `face_down == true && face_down_form.is_none()` to `Manifest`.
    pub fn face_down_form(&self, occurrence: ObjectRef) -> Option<FaceDownForm> {
        let card = self.object(occurrence).ok()?;
        (card.face_down && (card.zone == Zone::Battlefield
            || card.zone == Zone::Stack && card.face_down_form == Some(FaceDownForm::Disguise)))
            .then_some(card.face_down_form.unwrap_or(FaceDownForm::Manifest))
    }

    /// Return the persisted explicit turn-face-up keyword cost for a battlefield
    /// face-down occurrence, if any.
    pub fn turn_face_up_cost(&self, occurrence: ObjectRef) -> Option<ManaCost> {
        let card = self.object(occurrence).ok()?;
        (card.face_down && card.zone == Zone::Battlefield)
            .then_some(card.turn_face_up_cost)
            .flatten()
    }

    /// Validate a face-down entry for any supported `FaceDownForm` and derive its metadata.
    pub(crate) fn validate_face_down_entry(
        &self,
        catalog: &Catalog,
        card: &Card,
        form: FaceDownForm,
        turn_face_up_cost: Option<ManaCost>,
    ) -> Result<FaceDownMetadata, StateError> {
        if catalog.schema_version() < 6 {
            return Err(StateError::Unsupported(
                "face-down occurrences require catalog schema v6 or newer",
            ));
        }
        if card.kind != ObjectKind::Card
            || card.zone != Zone::Battlefield
            || card.incarnation == 0
            || card.face_down
            || card.phased_out
            || card.face_state != FaceState::Front
            || card.transformed_timestamp.is_some()
            || card.battle_protector.is_some()
            || card.saga_final_chapter.is_some()
            || card.world_supertype_timestamp.is_some()
        {
            return Err(StateError::InvalidMutation(
                "face-down entry requires a new battlefield card occurrence",
            ));
        }
        let definition = face_down_definition(catalog, card)?;
        FaceDownMetadata::from_definition(form, definition, turn_face_up_cost)
    }

    pub(crate) fn install_disguised_stack_face(
        &mut self,
        arrival: ObjectRef,
        actor: SeatId,
    ) -> Result<(), StateError> {
        let card = self.object_mut(arrival)?;
        if card.zone != Zone::Stack || card.controller != actor {
            return Err(StateError::InvalidMutation("Disguise cast lost its stack arrival"));
        }
        card.face_down = true;
        card.face_down_form = Some(FaceDownForm::Disguise);
        card.known_to = BTreeSet::from([actor]);
        card.revealed_to.clear();
        Ok(())
    }

    /// Install a non-manifest face-down form (Morph, Disguise, Cloak, or Megamorph)
    /// on a fresh battlefield occurrence. Manifest must use
    /// `install_face_down_manifest` + `bind_manifest_receipt`.
    pub(crate) fn install_face_down_form(
        &mut self,
        catalog: &Catalog,
        arrival: ObjectRef,
        form: FaceDownForm,
        turn_face_up_cost: Option<ManaCost>,
    ) -> Result<FaceDownMetadata, StateError> {
        if catalog.schema_version() < 6 {
            return Err(StateError::Unsupported(
                "face-down occurrences require catalog schema v6 or newer",
            ));
        }
        if form == FaceDownForm::Manifest {
            return Err(StateError::InvalidMutation(
                "manifest requires install_face_down_manifest and event receipt binding",
            ));
        }
        let metadata = {
            let card = self.object(arrival)?;
            if card.manifest_arrival.is_some() {
                return Err(StateError::InvalidMutation(
                    "face-down entry cannot overwrite a manifest arrival receipt",
                ));
            }
            self.validate_face_down_entry(catalog, card, form, turn_face_up_cost)?
        };
        let card = self.object_mut(arrival)?;
        card.face_down = true;
        card.face_down_form = Some(form);
        card.turn_face_up_cost = turn_face_up_cost;
        card.known_to = BTreeSet::from([card.controller]);
        card.revealed_to.clear();
        Ok(metadata)
    }

    #[cfg(test)]
    pub(crate) fn set_face_down_form_for_test(
        &mut self,
        occurrence: ObjectRef,
        form: Option<FaceDownForm>,
    ) -> Result<(), StateError> {
        let card = self.object_mut(occurrence)?;
        card.face_down_form = form;
        Ok(())
    }

    /// Fail-closed check before paying and committing a turn-face-up special action.
    pub(crate) fn validate_face_down_turn_face_up(
        &self,
        catalog: &Catalog,
        actor: SeatId,
        occurrence: ObjectRef,
        form: FaceDownForm,
        metadata: Option<&FaceDownMetadata>,
    ) -> Result<(), StateError> {
        if catalog.schema_version() < 6 {
            return Err(StateError::Unsupported(
                "face-down occurrences require catalog schema v6 or newer",
            ));
        }
        let reason = "face-down permanent cannot turn face up with this actor or state";
        let card = self.require_present_permanent(occurrence, reason)?;
        self.require_live_seat(actor, reason)?;
        if !card.face_down
            || card.controller != actor
            || !form.is_turn_face_up_special_action()
            || card.face_down_form.unwrap_or(FaceDownForm::Manifest) != form
        {
            return Err(StateError::InvalidMutation(reason));
        }
        let definition = face_down_definition(catalog, card)?;
        match form {
            FaceDownForm::Manifest | FaceDownForm::Cloak => {
                if card.turn_face_up_cost.is_some()
                    || !form.can_turn_face_up_with_mana_cost(definition)
                {
                    return Err(StateError::InvalidMutation(
                        "manifest or cloak cannot turn face up without a creature card mana cost",
                    ));
                }
                if let Some(meta) = metadata {
                    meta.validate()?;
                    if meta.form != form || !meta.can_turn_face_up {
                        return Err(StateError::InvalidMutation(
                            "face-down metadata does not authorize turning face up",
                        ));
                    }
                }
            }
            FaceDownForm::Morph | FaceDownForm::Disguise | FaceDownForm::Megamorph => {
                let meta = metadata.ok_or(StateError::InvalidMutation(
                    "morph, disguise, and megamorph require recorded turn-face-up metadata",
                ))?;
                meta.validate()?;
                if meta.form != form
                    || !meta.can_turn_face_up
                    || card.turn_face_up_cost.is_none()
                    || meta.turn_face_up_cost != card.turn_face_up_cost
                {
                    return Err(StateError::InvalidMutation(
                        "face-down metadata does not authorize turning face up",
                    ));
                }
            }
        }
        Ok(())
    }

    /// Called within the authorized library-to-battlefield transaction before
    /// the arrival or an after-entry ability can become observable.
    pub(crate) fn install_face_down_manifest(
        &mut self,
        arrival: ObjectRef,
    ) -> Result<(), StateError> {
        let card = self.object_mut(arrival)?;
        if card.kind != ObjectKind::Card
            || card.zone != Zone::Battlefield
            || card.incarnation == 0
            || card.face_down
            || card.phased_out
            || card.manifest_arrival.is_some()
            || card.face_state != FaceState::Front
            || card.transformed_timestamp.is_some()
            || card.battle_protector.is_some()
            || card.saga_final_chapter.is_some()
            || card.world_supertype_timestamp.is_some()
        {
            return Err(StateError::InvalidMutation(
                "manifest requires a new battlefield card occurrence",
            ));
        }
        card.face_down = true;
        card.face_down_form = Some(FaceDownForm::Manifest);
        card.turn_face_up_cost = None;
        card.known_to = BTreeSet::from([card.controller]);
        card.revealed_to.clear();
        Ok(())
    }

    pub(crate) fn bind_manifest_receipt(
        &mut self,
        arrival: ObjectRef,
        event: EventId,
    ) -> Result<(), StateError> {
        let card = self.object(arrival)?;
        if !card.face_down
            || card.manifest_arrival.is_some()
            || !self.manifest_receipt_matches(card, event, Some(card.controller))
        {
            return Err(StateError::InvalidMutation(
                "manifest arrival lacks its actual private-safe event chain",
            ));
        }
        self.object_mut(arrival)?.manifest_arrival = Some(event);
        Ok(())
    }

    /// Turn any face-down battlefield occurrence face up after its special-action
    /// cost has been paid. Turning face up preserves zone and incarnation and
    /// places a `+1/+1` counter for Megamorph (CR 702.37b).
    pub(crate) fn turn_face_down_face_up(
        &mut self,
        catalog: &Catalog,
        actor: SeatId,
        occurrence: ObjectRef,
        metadata: Option<&FaceDownMetadata>,
    ) -> Result<FaceDownForm, StateError> {
        if catalog.schema_version() < 6 {
            return Err(StateError::Unsupported(
                "face-down occurrences require catalog schema v6 or newer",
            ));
        }
        let form = self.face_down_form(occurrence).ok_or(StateError::InvalidMutation(
            "object is not a face-down battlefield permanent",
        ))?;
        if form == FaceDownForm::Manifest {
            self.turn_manifest_face_up(catalog, actor, occurrence)?;
            return Ok(form);
        }
        self.validate_face_down_turn_face_up(catalog, actor, occurrence, form, metadata)?;
        if form.grants_megamorph_counter() {
            self.object(occurrence)?
                .counters
                .get("+1/+1")
                .copied()
                .unwrap_or(0)
                .checked_add(1)
                .ok_or(StateError::Limit("counters"))?;
        }
        let everyone: BTreeSet<_> = self.players().iter().map(|player| player.id).collect();
        let card = self.object_mut(occurrence)?;
        card.face_down = false;
        card.face_down_form = None;
        card.turn_face_up_cost = None;
        card.known_to = everyone.clone();
        card.revealed_to = everyone;
        if form.grants_megamorph_counter() {
            self.add_counters(occurrence, "+1/+1", 1)?;
        }
        self.reconcile_soulbond(catalog).map(|_| form)
    }

    /// CR 701.34b uses the underlying card, not the face-down permanent's
    /// 2/2 characteristics. The printed price has to be fully representable.
    pub(crate) fn face_up_special_action_price(
        &self,
        catalog: &Catalog,
        actor: SeatId,
        reference: ObjectRef,
    ) -> Option<ManaCost> {
        if self.face_down_form(reference) != Some(FaceDownForm::Disguise) {
            return self.manifest_turn_price(catalog, actor, reference);
        }
        let card = self.object(reference).ok()?;
        let definition = catalog.card(&card.definition)?;
        let price = crate::game::actions::disguise::turn_price(definition)?;
        let metadata = FaceDownMetadata::from_definition(FaceDownForm::Disguise, definition, Some(price)).ok()?;
        self.validate_face_down_turn_face_up(
            catalog, actor, reference, FaceDownForm::Disguise, Some(&metadata),
        ).ok()?;
        crate::game::actions::disguise::arrival(self, reference)?;
        Some(price)
    }

    pub(crate) fn turn_disguise_face_up(
        &mut self,
        catalog: &Catalog,
        actor: SeatId,
        reference: ObjectRef,
    ) -> Result<(), crate::game::wire::Error> {
        let invalid = || crate::game::wire::Error::new(
            crate::game::wire::ErrorCode::IllegalAction, "Disguised permanent cannot turn face up",
        );
        let price = self.face_up_special_action_price(catalog, actor, reference).ok_or_else(invalid)?;
        let definition = catalog.card(&self.object(reference)?.definition).ok_or_else(invalid)?;
        let metadata = FaceDownMetadata::from_definition(FaceDownForm::Disguise, definition, Some(price))?;
        self.turn_face_down_face_up(catalog, actor, reference, Some(&metadata))?;
        if !crate::game::layers::current_characteristics(self, catalog, reference)?
            .is_some_and(|facts| facts.has_type(CardType::Creature))
        {
            crate::game::combat::remove_from_combat(self, reference)?;
        }
        Ok(())
    }

    pub(crate) fn manifest_turn_price(
        &self,
        catalog: &Catalog,
        actor: SeatId,
        reference: ObjectRef,
    ) -> Option<ManaCost> {
        let card = self.object(reference).ok()?;
        if !crate::game::actions::uses_native_mana_receipts(self)
            || self.face_down_form(reference) != Some(FaceDownForm::Manifest)
            || card.kind != ObjectKind::Card
            || !card.known_to.contains(&actor)
            || !self.manifest_receipt_matches(card, card.manifest_arrival?, None)
        {
            return None;
        }
        self.validate_face_down_turn_face_up(
            catalog, actor, reference, FaceDownForm::Manifest, None,
        ).ok()?;
        Self::printed_manifest_price(catalog, card)
    }

    pub(crate) fn printed_manifest_price(catalog: &Catalog, card: &Card) -> Option<ManaCost> {
        let definition = catalog.card(&card.definition)?;
        if catalog.schema_version() < 6
            || !matches!(definition.layout, CardLayout::Single | CardLayout::Transform
                | CardLayout::ModalDfc | CardLayout::Adventure)
            || !FaceDownForm::Manifest.can_turn_face_up_with_mana_cost(definition)
            || definition.abilities.iter().any(|ability| {
                matches!(ability.kind, crate::game::artifacts::AbilityKind::Spell)
                    // X is zero off the stack. Never silently discard special symbols.
                    && ability.costs.as_ref().and_then(|spec| spec.extended_mana.as_ref())
                        .is_some_and(|price| !price.symbols.is_empty())
            })
        {
            return None;
        }
        definition.mana_cost
    }

    pub(crate) fn manifest_origin(&self, reference: ObjectRef) -> Option<EventId> {
        let card = self.object(reference).ok()?;
        card.manifest_arrival.filter(|id| self.manifest_receipt_matches(card, *id, None))
    }

    /// The authorized special action pays the printed cost before this call.
    /// Turning a permanent face up does not change its zone or incarnation.
    pub(crate) fn turn_manifest_face_up(
        &mut self,
        catalog: &Catalog,
        actor: SeatId,
        occurrence: ObjectRef,
    ) -> Result<(), StateError> {
        if catalog.schema_version() < 6 {
            return Err(StateError::Unsupported(
                "face-down occurrences require catalog schema v6 or newer",
            ));
        }
        let card = self.object(occurrence)?;
        self.require_live_seat(
            actor,
            "manifest cannot turn face up with this actor or printed card",
        )?;
        if self.face_down_form(occurrence) != Some(FaceDownForm::Manifest)
            || card.manifest_arrival.is_none()
            || card.controller != actor
            || !catalog.card(&card.definition).is_some_and(|definition| {
                definition.has_type(CardType::Creature) && definition.mana_cost.is_some()
            })
        {
            return Err(StateError::InvalidMutation(
                "manifest cannot turn face up with this actor or printed card",
            ));
        }
        let everyone: BTreeSet<_> = self.players().iter().map(|player| player.id).collect();
        let card = self.object_mut(occurrence)?;
        card.face_down = false;
        card.face_down_form = None;
        card.turn_face_up_cost = None;
        card.known_to = everyone.clone();
        card.revealed_to = everyone;
        self.reconcile_soulbond(catalog).map(|_| ())
    }

    /// Revalidate payment and the retained private-zone to battlefield receipt.
    /// A later zone change or change of controller does not invalidate
    /// a historical turn, and a prior incarnation cannot pay for a new one.
    pub(super) fn validate_manifest_turns(&self, catalog: &Catalog) -> Result<(), StateError> {
        let invalid = || StateError::InvalidSnapshot("invalid paid manifest turn");
        let mut seen = BTreeSet::new();
        for row in events::journal(self) {
            let EventKind::TurnedFaceUp { permanent, controller, facts, spent, .. } = &row.kind else {
                continue;
            };
            let card = self.card(permanent.id).ok_or_else(invalid)?;
            let origin = row.cause.ok_or_else(invalid)?;
            if crate::game::actions::disguise::arrival(self, *permanent) == Some(origin) {
                if !seen.insert(*permanent)
                    || !crate::game::actions::disguise::validate_turn_receipt(
                        self, catalog, row.id, *permanent, *controller, facts, spent,
                    )
                {
                    return Err(invalid());
                }
                continue;
            }
            let price = Self::printed_manifest_price(catalog, card).ok_or_else(invalid)?;
            if !crate::game::actions::uses_native_mana_receipts(self)
                || !seen.insert(*permanent)
                || !self.recognized_incarnation(*permanent)
                || self.player(*controller).is_err()
                || facts.reference != *permanent
                || facts.zone != Zone::Battlefield || facts.controller != *controller
                || origin >= row.id
                || !self.manifest_receipt_for(*permanent, card.owner, origin, None)
                || !events::exact_mana_cost_payment(spent, &price)
                || !events::historical_battlefield_control(self, row.id, *permanent, *controller)
                || (card.reference() == *permanent
                    && (card.face_down || card.manifest_arrival != Some(origin)))
            {
                return Err(invalid());
            }
        }
        for card in self.battlefield() {
            let printed_price = catalog.card(&card.definition).and_then(crate::game::actions::disguise::turn_price);
            let disguised = printed_price.is_some()
                && crate::game::actions::disguise::arrival(self, card.reference()).is_some();
            if disguised && card.face_down &&
                (card.face_down_form != Some(FaceDownForm::Disguise)
                    || card.turn_face_up_cost != printed_price)
            {
                return Err(invalid());
            }
            if (card.manifest_arrival.is_some() || disguised)
                && !card.face_down && !seen.contains(&card.reference()) {
                return Err(invalid());
            }
        }
        Ok(())
    }

    pub(super) fn validate_face_down_form(
        &self,
        catalog: &Catalog,
        card: &Card,
    ) -> Result<(), StateError> {
        let has_face_down_state = card.face_down
            || card.face_down_form.is_some()
            || card.turn_face_up_cost.is_some()
            || card.manifest_arrival.is_some();
        if !has_face_down_state {
            return Ok(());
        }
        if catalog.schema_version() < 6 {
            return Err(StateError::Unsupported(
                "face-down occurrences require catalog schema v6 or newer",
            ));
        }
        // Foretell is a private exile orientation rather than a permanent form.
        // The exact action and zone receipts are checked by validate_hand_special_exiles.
        if card.zone == Zone::Exile && card.kind == ObjectKind::Card && card.face_down
            && card.face_down_form.is_none() && card.turn_face_up_cost.is_none()
            && card.manifest_arrival.is_none() && card.face_state == FaceState::Front
            && card.known_to.iter().copied().eq([card.owner]) && card.revealed_to.is_empty()
            && self.exile_designation(card.reference()).is_some_and(|designation|
                designation.kind == super::ExileDesignationKind::Foretell
                    && designation.actor == card.owner && designation.action_event.is_some())
        {
            return Ok(());
        }
        if card.zone == Zone::Stack
            && card.kind == ObjectKind::Card
            && card.face_down && !card.phased_out
            && card.known_to.iter().copied().eq([card.controller])
            && card.revealed_to.is_empty()
            && card.face_down_form == Some(FaceDownForm::Disguise)
            && card.turn_face_up_cost.is_none()
            && card.manifest_arrival.is_none()
            && catalog.card(&card.definition).and_then(crate::game::actions::disguise::turn_price).is_some()
            && crate::game::scheduler::stack(self).iter().any(|entry|
                entry.object.source == Some(card.reference())
                && crate::game::actions::disguise::is_disguised_spell(entry))
        {
            return Ok(());
        }
        if card.zone != Zone::Battlefield || card.kind != ObjectKind::Card {
            return Err(StateError::InvalidSnapshot(
                "unsupported or invalid face-down occurrence",
            ));
        }
        if !card.face_down {
            if card.face_down_form.is_some()
                || card.turn_face_up_cost.is_some()
                || !card
                    .manifest_arrival
                    .is_some_and(|event| self.manifest_receipt_matches(card, event, None))
            {
                return Err(StateError::InvalidSnapshot(
                    "unsupported or invalid face-down occurrence",
                ));
            }
            return Ok(());
        }
        if !card.known_to.iter().copied().eq([card.controller])
            || !card.revealed_to.is_empty()
            || card.face_state != FaceState::Front
            || card.transformed_timestamp.is_some()
            || card.world_supertype_timestamp.is_some()
        {
            return Err(StateError::InvalidSnapshot(
                "unsupported or invalid face-down occurrence",
            ));
        }
        let form = card.face_down_form.unwrap_or(FaceDownForm::Manifest);
        let valid = match form {
            FaceDownForm::Manifest => {
                card.turn_face_up_cost.is_none()
                    && card
                        .manifest_arrival
                        .is_some_and(|event| self.manifest_receipt_matches(card, event, None))
            }
            FaceDownForm::Cloak => {
                card.turn_face_up_cost.is_none() && card.manifest_arrival.is_none()
            }
            FaceDownForm::Morph | FaceDownForm::Disguise | FaceDownForm::Megamorph => {
                card.turn_face_up_cost.is_some() && card.manifest_arrival.is_none()
            }
        };
        if !valid {
            return Err(StateError::InvalidSnapshot(
                "unsupported or invalid face-down occurrence",
            ));
        }
        Ok(())
    }

    fn manifest_receipt_matches(&self, card: &Card, id: EventId, initial: Option<SeatId>) -> bool {
        self.manifest_receipt_for(card.reference(), card.owner, id, initial)
    }

    fn manifest_receipt_for(&self, reference: ObjectRef, owner: SeatId, id: EventId, initial: Option<SeatId>) -> bool {
        let Some(fact) = events::event_at(self, id) else {
            return false;
        };
        let EventKind::ObjectManifested { object, controller } = fact.kind else {
            return false;
        };
        if object != reference || controller != owner
            || initial.is_some_and(|seat| seat != controller)
            || self.player(controller).is_err()
        {
            return false;
        }
        let Some(move_event) = fact.cause.filter(|parent| *parent < id)
            .and_then(|parent| events::event_at(self, parent)) else {
            return false;
        };
        matches!(&move_event.kind, EventKind::ZoneChanged {
            from: None, origin: Zone::Library | Zone::Hand, to: Some(arrival),
            destination: Zone::Battlefield, entry: Some(entry), details: Some(details),
        } if *arrival == object && entry.reference == object && entry.zone == Zone::Battlefield
            && entry.controller == controller && details.mana_value == Some(0)
            && details.matches_participants_if_known(owner, controller))
    }

    pub(super) fn valid_synthetic_form(
        &self,
        catalog: &Catalog,
        definition: &CardId,
        form: Option<&CopiedTokenForm>,
    ) -> bool {
        if let Some(form) = form {
            catalog.schema_version() >= 6
                && &form.definition == definition
                && self.recognized_incarnation(form.source)
                && form
                    .exception
                    .as_ref()
                    .is_none_or(|exception| exception.validate().is_ok())
                && copiable_token_definition(catalog, form)
        } else {
            catalog.card(definition).is_some_and(|row| row.token)
        }
    }

    pub(super) fn valid_synthetic_token_form(
        &self,
        catalog: &Catalog,
        definition: &CardId,
        form: &SyntheticTokenForm,
    ) -> bool {
        if catalog.schema_version() < 6 || form.validate().is_err() {
            return false;
        }
        match form {
            SyntheticTokenForm::Army { source, .. }
            | SyntheticTokenForm::Incubator { source } => {
                self.provenance_definition(*source) == Some(definition)
                    && catalog.card(definition).is_some()
            }
        }
    }

    fn provenance_definition(&self, source: ObjectRef) -> Option<&CardId> {
        if let Some(card) = self.card(source.id) {
            (card.incarnation >= source.incarnation).then_some(&card.definition)
        } else {
            self.tombstones
                .get(&source.id)
                .filter(|last| last.reference.incarnation >= source.incarnation)
                .map(|last| &last.definition)
        }
    }
}

pub(super) fn continued_source(
    history: Option<SourceContinuityHistory>,
    transition: SourceTransition,
    clock: &mut u64,
) -> Result<Option<SourceContinuityHistory>, StateError> {
    let Some(history) = history else {
        return Ok(None);
    };
    if matches!(
        transition,
        SourceTransition::ControlChanged | SourceTransition::Tapped | SourceTransition::PhasedIn
    ) {
        *clock = clock
            .checked_add(1)
            .ok_or(StateError::Limit("source continuity timestamp"))?;
    }
    Ok(Some(history.observed(transition, *clock)?))
}

fn face_down_definition<'a>(
    catalog: &'a Catalog,
    card: &Card,
) -> Result<&'a CardDefinition, StateError> {
    catalog.card(&card.definition).ok_or(StateError::InvalidSnapshot(
        "face-down card lacks its catalog definition",
    ))
}

fn is_saga_definition(definition: &CardDefinition) -> bool {
    definition.has_type(CardType::Enchantment)
        && definition
            .subtypes
            .iter()
            .any(|subtype| subtype.eq_ignore_ascii_case("saga"))
}

fn is_permanent_card_type(card_type: CardType) -> bool {
    matches!(
        card_type,
        CardType::Land
            | CardType::Creature
            | CardType::Artifact
            | CardType::Enchantment
            | CardType::Planeswalker
            | CardType::Battle
    )
}

fn valid_copy_exception(form: &CopiedTokenForm) -> bool {
    matches!(form.additional_type, None | Some(CardType::Artifact))
        && form.exception.as_ref().is_none_or(|exception| {
            exception.validate().is_ok()
                && exception
                    .add_card_types
                    .iter()
                    .copied()
                    .all(is_permanent_card_type)
        })
}

fn copiable_graveyard_creature(catalog: &Catalog, form: &CopiedTokenForm) -> bool {
    valid_copy_exception(form)
        && catalog
            .card(&form.definition)
            .is_some_and(|row| !row.token && row.has_type(CardType::Creature))
}

fn copiable_token_definition(catalog: &Catalog, form: &CopiedTokenForm) -> bool {
    valid_copy_exception(form)
        && catalog
            .card(&form.definition)
            .is_some_and(is_permanent_definition)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        AbilityKind, ActivationSpec, CardProvenance, ManaColor, fixture_ability, fixture_catalog,
        fixture_catalog_v6,
    };
    use crate::game::state::FixtureCard;

    fn creature_def(id: &str) -> CardDefinition {
        let pin = "0".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: "Test Creature".into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: vec!["Bear".into()],
            power: Some(2),
            toughness: Some(2),
            keywords: Vec::new(),
            colors: vec![ManaColor::Green],
            color_identity: vec![ManaColor::Green],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 0, 0, 0, 1, 0],
            }),
            aura_enchant: None,
            abilities: vec![fixture_ability(
                format!("{id}:spell"),
                AbilityKind::Spell,
                Vec::new(),
                Vec::new(),
            )],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
                saga_final_chapter: None,
        }
    }

    fn land_def(id: &str) -> CardDefinition {
        let mut def = creature_def(id);
        def.name = "Test Land".into();
        def.card_types = vec![CardType::Land];
        def.subtypes.clear();
        def.power = None;
        def.toughness = None;
        def.colors.clear();
        def.color_identity.clear();
        def.mana_cost = None;
        def.abilities = vec![fixture_ability(
            format!("{id}:mana"),
            AbilityKind::Activated {
                activation: ActivationSpec::from_v1(ManaColor::Colorless),
            },
            Vec::new(),
            Vec::new(),
        )];
        def
    }

    fn fresh_bf_card(state: &mut State, owner: SeatId, def_id: &str) -> ObjectRef {
        let hand = state
            .insert_card(
                FixtureCard {
                    definition: def_id.into(),
                    owner,
                    controller: owner,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                ObjectKind::Card,
            )
            .unwrap();
        state
            .move_object(hand, Zone::Battlefield, Some(owner))
            .unwrap()
    }

    #[test]
    fn flip_uses_the_back_face_once_and_resets_for_a_new_incarnation() {
        use crate::game::artifacts::CardFaceDefinition;
        let id = "10000000-0000-0000-0000-000000000014";
        let other_id = "10000000-0000-0000-0000-000000000015";
        let mut definition = creature_def(id);
        definition.layout = CardLayout::Flip;
        definition.secondary_face = Some(CardFaceDefinition {
            face_id: "Flipped Form".into(),
            name: "Flipped Form".into(),
            card_types: vec![CardType::Creature],
            legendary: true,
            basic: false,
            snow: false,
            world: false,
            subtypes: vec!["spirit".into()],
            power: Some(4),
            toughness: Some(3),
            loyalty: None,
            defense: None,
            keywords: vec![crate::game::artifacts::Keyword::Trample],
            colors: vec![],
            mana_cost: None,
            aura_enchant: None,
            saga_final_chapter: None,
            abilities: vec![],
        });
        let catalog = fixture_catalog_v6(vec![definition, creature_def(other_id)]).unwrap();
        let mut state = super::super::tests::match_state(1114, 2);
        let player = SeatId(0);
        let source = fresh_bf_card(&mut state, player, id);
        let other = fresh_bf_card(&mut state, player, other_id);
        assert!(!state.flip_permanent(&catalog, other).unwrap());
        assert_eq!(state.face_state(source), Some(FaceState::Front));
        assert!(state.flip_permanent(&catalog, source).unwrap());
        assert_eq!(state.face_state(source), Some(FaceState::Back));
        assert!(!state.is_transformed(source));
        assert!(!state.flip_permanent(&catalog, source).unwrap());
        assert!(state.transform_object(&catalog, source).is_err());
        let facts = crate::game::layers::current_characteristics(&state, &catalog, source)
            .unwrap().unwrap();
        assert_eq!(facts.power, Some(4));
        assert_eq!(facts.toughness, Some(3));
        assert!(facts.legendary);
        assert_eq!(facts.colors, vec![ManaColor::Green]);
        let encoded = serde_json::to_string(state.object(source).unwrap()).unwrap();
        let decoded: Card = serde_json::from_str(&encoded).unwrap();
        assert_eq!(decoded.face_state(), FaceState::Back);
        assert!(state.validate_face_state(&catalog, &decoded).is_ok());
        let hand = state.move_object(source, Zone::Hand, None).unwrap();
        let returned = state.move_object(hand, Zone::Battlefield, Some(player)).unwrap();
        assert!(!state.flip_permanent(&catalog, source).unwrap());
        assert_eq!(state.face_state(returned), Some(FaceState::Front));
        assert!(state.flip_permanent(&catalog, returned).unwrap());
    }

    #[test]
    fn all_five_face_down_forms_metadata_gating_and_serde_round_trip() {
        let creature_id = "10000000-0000-0000-0000-000000000001";
        let land_id = "10000000-0000-0000-0000-000000000002";
        let creature = creature_def(creature_id);
        let land = land_def(land_id);
        let v5 = fixture_catalog(vec![creature.clone(), land.clone()]).unwrap();
        let v6 = fixture_catalog_v6(vec![creature.clone(), land.clone()]).unwrap();
        let cost = ManaCost {
            generic: 2,
            colored: [0, 0, 0, 0, 1, 0],
        };

        for form in [
            FaceDownForm::Manifest,
            FaceDownForm::Morph,
            FaceDownForm::Disguise,
            FaceDownForm::Cloak,
            FaceDownForm::Megamorph,
        ] {
            assert_eq!(form.base_power_toughness(), (2, 2));
            assert!(form.is_colorless_nameless());
            assert!(form.is_turn_face_up_special_action());
            let json = serde_json::to_string(&form).unwrap();
            let round: FaceDownForm = serde_json::from_str(&json).unwrap();
            assert_eq!(round, form);
        }
        assert!(FaceDownForm::Disguise.grants_ward_two());
        assert!(FaceDownForm::Cloak.grants_ward_two());
        assert!(!FaceDownForm::Morph.grants_ward_two());
        assert!(FaceDownForm::Megamorph.grants_megamorph_counter());

        // Metadata validation fails closed on mismatched costs.
        assert!(FaceDownMetadata::from_definition(FaceDownForm::Manifest, &creature, Some(cost)).is_err());
        assert!(FaceDownMetadata::from_definition(FaceDownForm::Cloak, &creature, Some(cost)).is_err());
        assert!(FaceDownMetadata::from_definition(FaceDownForm::Morph, &creature, None).is_err());
        assert!(
            !FaceDownMetadata::from_definition(FaceDownForm::Manifest, &land, None)
                .unwrap()
                .can_turn_face_up
        );

        let mut state = super::super::tests::match_state(1101, 2);
        let alice = SeatId(0);
        let bob = SeatId(1);
        let perm = fresh_bf_card(&mut state, alice, creature_id);

        // Strict schema_version < 6 gating returns StateError::Unsupported.
        assert!(matches!(
            state.install_face_down_form(&v5, perm, FaceDownForm::Megamorph, Some(cost)),
            Err(StateError::Unsupported(_))
        ));
        // Manifest must use receipt-bound helper.
        assert!(state
            .install_face_down_form(&v6, perm, FaceDownForm::Manifest, None)
            .is_err());

        let meta = state
            .install_face_down_form(&v6, perm, FaceDownForm::Megamorph, Some(cost))
            .unwrap();
        assert_eq!(state.face_down_form(perm), Some(FaceDownForm::Megamorph));
        assert_eq!(state.turn_face_up_cost(perm), Some(cost));
        assert!(state.object(perm).unwrap().known_to.contains(&alice));
        assert!(!state.object(perm).unwrap().known_to.contains(&bob));
        assert!(matches!(
            state.validate_face_down_form(&v5, state.object(perm).unwrap()),
            Err(StateError::Unsupported(_))
        ));
        state
            .validate_face_down_form(&v6, state.object(perm).unwrap())
            .unwrap();

        // Turn face up preserves incarnation, clears face-down state, and adds +1/+1 for Megamorph.
        let turned = state
            .turn_face_down_face_up(&v6, alice, perm, Some(&meta))
            .unwrap();
        assert_eq!(turned, FaceDownForm::Megamorph);
        assert_eq!(state.face_down_form(perm), None);
        assert_eq!(state.turn_face_up_cost(perm), None);
        assert_eq!(state.counter_count(perm, "+1/+1").unwrap(), 1);
        assert!(state.object(perm).unwrap().revealed_to.contains(&bob));
    }

    #[test]
    fn synthetic_army_token_form_serde_validation_and_creation() {
        let source_id = "10000000-0000-0000-0000-000000000003";
        let sorcery_id = "10000000-0000-0000-0000-000000000004";
        let creature = creature_def(source_id);
        let mut sorcery = creature_def(sorcery_id);
        sorcery.name = "Test Amass Sorcery".into();
        sorcery.card_types = vec![CardType::Sorcery];
        sorcery.subtypes.clear();
        sorcery.power = None;
        sorcery.toughness = None;
        sorcery.abilities = vec![fixture_ability(
            format!("{sorcery_id}:spell"),
            AbilityKind::Spell,
            Vec::new(),
            vec![crate::game::artifacts::instruction::Operation::Draw { amount: 1 }],
        )];

        let v5 = fixture_catalog(vec![creature.clone(), sorcery.clone()]).unwrap();
        let v6 = fixture_catalog_v6(vec![creature, sorcery]).unwrap();

        let mut state = super::super::tests::match_state(1102, 2);
        let alice = SeatId(0);
        let perm = fresh_bf_card(&mut state, alice, source_id);
        let spell_in_gy = state
            .insert_card(
                FixtureCard {
                    definition: sorcery_id.into(),
                    owner: alice,
                    controller: alice,
                    zone: Zone::Graveyard,
                    tapped: false,
                    commander: false,
                },
                ObjectKind::Card,
            )
            .unwrap();

        let zombie = SyntheticTokenForm::Army {
            source: perm,
            subtype: "Zombie".into(),
        };
        assert_eq!(zombie.name(), "Zombie Army Token");
        assert_eq!(zombie.card_types(), &[CardType::Creature]);
        assert_eq!(zombie.subtypes(), vec!["Zombie", "Army"]);
        assert_eq!(zombie.colors(), &[ManaColor::Black]);
        assert_eq!(zombie.base_power_toughness(), (0, 0));
        assert_eq!(zombie.source(), perm);
        zombie.validate().unwrap();
        let json = serde_json::to_string(&zombie).unwrap();
        let round: SyntheticTokenForm = serde_json::from_str(&json).unwrap();
        assert_eq!(round, zombie);

        let army_only = SyntheticTokenForm::Army {
            source: perm,
            subtype: "army".into(),
        };
        assert_eq!(army_only.name(), "Army Token");
        assert_eq!(army_only.subtypes(), vec!["Army"]);

        // Schema < 6 fails closed with Unsupported.
        assert!(matches!(
            state.create_synthetic_army_token(&v5, alice, alice, perm, "Orc".into()),
            Err(StateError::Unsupported(_))
        ));
        // Invalid subtypes fail closed.
        for bad in ["", "  ", " Orc", "Orc "] {
            assert!(
                state
                    .create_synthetic_army_token(&v6, alice, alice, perm, bad.into())
                    .is_err()
            );
        }

        // Works even with a non-permanent spell source anchor.
        let token = state
            .create_synthetic_army_token(&v6, alice, alice, spell_in_gy, "Orc".into())
            .unwrap();
        let form = state.synthetic_token_form(token).unwrap();
        assert_eq!(form.name(), "Orc Army Token");
        assert_eq!(form.subtypes(), vec!["Orc", "Army"]);
        assert!(state.copied_token_form(token).is_none());
        let token_card = state.object(token).unwrap();
        assert_eq!(token_card.kind, ObjectKind::Token);
        assert_eq!(token_card.zone, Zone::Battlefield);
        assert_eq!(token_card.definition, sorcery_id);
        assert!(state.valid_synthetic_token_form(&v6, &token_card.definition, form));
        assert!(!state.valid_synthetic_token_form(&v5, &token_card.definition, form));
        assert!(!state.valid_synthetic_token_form(&v6, &CardId::from(source_id), form));
    }

    #[test]
    fn synthetic_incubator_token_form_validates_faces_serde_and_creates_with_anchor() {
        let source_id = "10000000-0000-0000-0000-000000000007";
        let sorcery_id = "10000000-0000-0000-0000-000000000008";
        let source = creature_def(source_id);
        let mut sorcery = creature_def(sorcery_id);
        sorcery.name = "Test Incubate Sorcery".into();
        sorcery.card_types = vec![CardType::Sorcery];
        sorcery.subtypes.clear();
        sorcery.power = None;
        sorcery.toughness = None;
        sorcery.abilities = vec![fixture_ability(
            format!("{sorcery_id}:spell"),
            AbilityKind::Spell,
            Vec::new(),
            vec![crate::game::artifacts::instruction::Operation::Draw { amount: 1 }],
        )];
        let v5 = fixture_catalog(vec![source.clone(), sorcery.clone()]).unwrap();
        let v6 = fixture_catalog_v6(vec![source, sorcery]).unwrap();

        let mut state = super::super::tests::match_state(1104, 2);
        let alice = SeatId(0);
        let perm = fresh_bf_card(&mut state, alice, source_id);
        let spell_in_gy = state
            .insert_card(
                FixtureCard {
                    definition: sorcery_id.into(),
                    owner: alice,
                    controller: alice,
                    zone: Zone::Graveyard,
                    tapped: false,
                    commander: false,
                },
                ObjectKind::Card,
            )
            .unwrap();

        let incubator = SyntheticTokenForm::Incubator { source: perm };
        assert!(incubator.is_double_faced());
        assert_eq!(incubator.source(), perm);
        assert_eq!(incubator.name(), "Incubator Token");
        assert_eq!(incubator.face_name(FaceState::Front), "Incubator Token");
        assert_eq!(incubator.face_name(FaceState::Back), "Phyrexian Token");
        assert_eq!(incubator.card_types(), &[CardType::Artifact]);
        assert_eq!(
            incubator.face_card_types(FaceState::Front),
            &[CardType::Artifact]
        );
        assert_eq!(
            incubator.face_card_types(FaceState::Back),
            &[CardType::Artifact, CardType::Creature]
        );
        assert_eq!(incubator.subtypes(), vec!["Incubator"]);
        assert_eq!(
            incubator.face_subtypes(FaceState::Front),
            vec!["Incubator"]
        );
        assert_eq!(
            incubator.face_subtypes(FaceState::Back),
            vec!["Phyrexian"]
        );
        assert_eq!(incubator.colors(), &[]);
        assert_eq!(incubator.face_base_power_toughness(FaceState::Front), None);
        assert_eq!(
            incubator.face_base_power_toughness(FaceState::Back),
            Some((0, 0))
        );
        incubator.validate().unwrap();
        let json = serde_json::to_string(&incubator).unwrap();
        let round: SyntheticTokenForm = serde_json::from_str(&json).unwrap();
        assert_eq!(round, incubator);

        // Schema < 6 fails closed with Unsupported.
        assert!(matches!(
            state.create_synthetic_incubator_token(&v5, alice, alice, perm),
            Err(StateError::Unsupported(_))
        ));

        // Works with a non-permanent spell source anchor.
        let token = state
            .create_synthetic_incubator_token(&v6, alice, alice, spell_in_gy)
            .unwrap();
        let form = state.synthetic_token_form(token).unwrap();
        assert_eq!(form, &SyntheticTokenForm::Incubator { source: spell_in_gy });
        assert!(state.copied_token_form(token).is_none());
        let token_card = state.object(token).unwrap();
        assert_eq!(token_card.kind, ObjectKind::Token);
        assert_eq!(token_card.zone, Zone::Battlefield);
        assert_eq!(token_card.definition, sorcery_id);
        assert!(state.valid_synthetic_token_form(&v6, &token_card.definition, form));
        assert!(!state.valid_synthetic_token_form(&v5, &token_card.definition, form));
        assert!(!state.valid_synthetic_token_form(&v6, &CardId::from(source_id), form));
    }

    #[test]
    fn create_copied_token_accepts_graveyard_and_exiled_source_and_rejects_other_zones_or_face_down()
    {
        let creature_id = "10000000-0000-0000-0000-000000000005";
        let other_id = "10000000-0000-0000-0000-000000000006";
        let creature = creature_def(creature_id);
        let other = creature_def(other_id);
        let v5 = fixture_catalog(vec![creature.clone(), other.clone()]).unwrap();
        let v6 = fixture_catalog_v6(vec![creature, other]).unwrap();

        let mut state = super::super::tests::match_state(1103, 2);
        let alice = SeatId(0);
        let gy_card = state
            .insert_card(
                FixtureCard {
                    definition: creature_id.into(),
                    owner: alice,
                    controller: alice,
                    zone: Zone::Graveyard,
                    tapped: false,
                    commander: false,
                },
                ObjectKind::Card,
            )
            .unwrap();

        let gy_form = CopiedTokenForm {
            definition: creature_id.into(),
            source: gy_card,
            additional_type: None,
            exception: None,
        };
        assert!(matches!(
            state.create_copied_token(&v5, alice, alice, gy_form.clone()),
            Err(StateError::Unsupported(_))
        ));
        let gy_token = state
            .create_copied_token(&v6, alice, alice, gy_form.clone())
            .unwrap();
        assert_eq!(state.copied_token_form(gy_token), Some(&gy_form));
        assert_eq!(state.object(gy_token).unwrap().kind, ObjectKind::Token);
        assert_eq!(state.object(gy_token).unwrap().zone, Zone::Battlefield);

        // Moving the card from graveyard to exile (Embalm/Eternalize cost payment)
        // allows creating the copied token from the live exiled incarnation, while
        // the prior graveyard incarnation fails as stale.
        let exiled_card = state.move_object(gy_card, Zone::Exile, None).unwrap();
        assert!(matches!(
            state.create_copied_token(&v6, alice, alice, gy_form),
            Err(StateError::StaleObject(_))
        ));
        let exiled_form = CopiedTokenForm {
            definition: creature_id.into(),
            source: exiled_card,
            additional_type: None,
            exception: None,
        };
        let exiled_token = state
            .create_copied_token(&v6, alice, alice, exiled_form.clone())
            .unwrap();
        assert_eq!(state.copied_token_form(exiled_token), Some(&exiled_form));
        assert_eq!(state.object(exiled_token).unwrap().kind, ObjectKind::Token);
        assert_eq!(state.object(exiled_token).unwrap().zone, Zone::Battlefield);

        // Mismatched definition is rejected.
        let mismatch_form = CopiedTokenForm {
            definition: other_id.into(),
            source: exiled_card,
            additional_type: None,
            exception: None,
        };
        assert!(matches!(
            state.create_copied_token(&v6, alice, alice, mismatch_form),
            Err(StateError::Unsupported(_))
        ));

        // Non-graveyard / non-exile zones are rejected.
        let bf_card = fresh_bf_card(&mut state, alice, creature_id);
        let bf_form = CopiedTokenForm {
            definition: creature_id.into(),
            source: bf_card,
            additional_type: None,
            exception: None,
        };
        assert!(matches!(
            state.create_copied_token(&v6, alice, alice, bf_form),
            Err(StateError::Unsupported(_))
        ));

        let hand_card = state
            .insert_card(
                FixtureCard {
                    definition: creature_id.into(),
                    owner: alice,
                    controller: alice,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                },
                ObjectKind::Card,
            )
            .unwrap();
        let hand_form = CopiedTokenForm {
            definition: creature_id.into(),
            source: hand_card,
            additional_type: None,
            exception: None,
        };
        assert!(matches!(
            state.create_copied_token(&v6, alice, alice, hand_form),
            Err(StateError::Unsupported(_))
        ));

        // Face-down exiled source is rejected.
        state.object_mut(exiled_card).unwrap().face_down = true;
        assert!(matches!(
            state.create_copied_token(&v6, alice, alice, exiled_form),
            Err(StateError::Unsupported(_))
        ));
    }

    #[test]
    fn shared_type_doors_mask_transitions_and_serde_round_trip() {
        let faces = ["Charred Foyer".to_owned(), "Warped Space".to_owned()];

        // Uncast arrival starts with both doors locked.
        let uncast = SharedTypeDoors::with_initial_door(faces.clone(), None, true).unwrap();
        assert!(uncast.is_empty());
        assert!(!uncast.is_fully_unlocked());
        assert!(uncast.unlocked_names().is_empty());

        // Cast-side arrival unlocks only the chosen door.
        let mut doors =
            SharedTypeDoors::with_initial_door(faces.clone(), Some(RoomDoor::Left), true).unwrap();
        assert!(doors.is_unlocked(RoomDoor::Left));
        assert!(!doors.is_unlocked(RoomDoor::Right));
        assert_eq!(doors.unlocked_names(), vec!["Charred Foyer"]);
        assert_eq!(doors.door_for_name("Warped Space"), Some(RoomDoor::Right));
        assert_eq!(doors.door_for_name("Other"), None);

        // Re-unlocking an already-unlocked door is a no-op with changed=false.
        let repeat = doors.unlock_door(RoomDoor::Left);
        assert!(!repeat.changed);
        assert!(!repeat.became_fully_unlocked);
        assert!(repeat.unlocked);

        // Unlocking the second door sets changed=true and became_fully_unlocked=true.
        let second = doors.unlock_by_name("Warped Space").unwrap();
        assert!(second.changed);
        assert!(second.became_fully_unlocked);
        assert_eq!(second.door, RoomDoor::Right);
        assert_eq!(second.door_name, "Warped Space");
        assert!(doors.is_fully_unlocked());
        assert_eq!(
            doors.unlocked_names(),
            vec!["Charred Foyer", "Warped Space"]
        );

        // Serde round-trip preserves exact bitmask and faces.
        let json = serde_json::to_string(&doors).unwrap();
        let round: SharedTypeDoors = serde_json::from_str(&json).unwrap();
        assert_eq!(round, doors);
        round.validate().unwrap();

        // Locking and re-unlocking tracks exact transition flags.
        let locked = doors.lock_by_name("Charred Foyer").unwrap();
        assert!(locked.changed);
        assert!(!locked.unlocked);
        assert!(!locked.became_fully_unlocked);
        assert!(!doors.is_fully_unlocked());
        let relocked = doors.lock_door(RoomDoor::Left);
        assert!(!relocked.changed);
        let reunlocked = doors.unlock_door(RoomDoor::Left);
        assert!(reunlocked.changed);
        assert!(reunlocked.became_fully_unlocked);

        // Flicker/departure clear resets both doors to locked.
        doors.clear_all();
        assert!(doors.is_empty());

        // Canonical name ordering validation matches read_shared_type_doors.
        assert!(SharedTypeDoors::from_unlocked_names(faces.clone(), &[], true).is_ok());
        assert!(
            SharedTypeDoors::from_unlocked_names(
                faces.clone(),
                &["Charred Foyer".to_owned(), "Warped Space".to_owned()],
                true,
            )
            .is_ok()
        );
        assert!(
            SharedTypeDoors::from_unlocked_names(
                faces.clone(),
                &["Warped Space".to_owned(), "Charred Foyer".to_owned()],
                true,
            )
            .is_err()
        );
        assert!(
            SharedTypeDoors::from_unlocked_names(
                faces.clone(),
                &["Charred Foyer".to_owned(), "Charred Foyer".to_owned()],
                true,
            )
            .is_err()
        );
        assert!(
            SharedTypeDoors::from_unlocked_names(faces, &["Unknown".to_owned()], true).is_err()
        );
        assert!(SharedTypeDoors::new("Same", "Same", true).is_err());
        assert!(SharedTypeDoors::new("", "Valid", true).is_err());
    }
}
