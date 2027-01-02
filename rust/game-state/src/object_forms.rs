//! Copiable base and face-down status of exact object occurrences.

use np_card_program::artifacts::CardDefinition;
use np_card_program::artifacts::instruction::TokenCopyException;
use np_game_types::card::{CardType, ManaColor, ManaCost};
use np_game_types::identity::{CardId, ObjectRef};
use serde::{Deserialize, Serialize};

use crate::core::StateError;

pub use np_game_types::object::{FaceState, RoomDoor};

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

/// Outcome of unlocking or locking one door on a `SharedTypeDoors` state.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct RoomDoorTransition {
    pub door: RoomDoor,
    pub door_name: String,
    pub unlocked: bool,
    pub changed: bool,
    pub became_fully_unlocked: bool,
}

/// Per-object shared-type door state for a Room split permanent (CR 709.5).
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
    /// CR 701.34: Manifested permanent.
    Manifest,
    /// CR 702.37: Face-down permanent cast with morph.
    Morph,
    /// CR 702.168: Face-down permanent cast with disguise.
    Disguise,
    /// CR 701.58: Cloaked permanent.
    Cloak,
    /// CR 702.37b: Face-down permanent cast with megamorph.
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
            && definition.card_types.contains(&CardType::Creature)
            && definition.mana_cost.is_some()
    }
}

/// Fail-closed metadata describing a face-down permanent's form and turn-face-up eligibility.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct FaceDownMetadata {
    pub form: FaceDownForm,
    /// Explicit turn-face-up cost for Morph / Disguise / Megamorph (must be `None` for Manifest / Cloak).
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub turn_face_up_cost: Option<ManaCost>,
    /// Whether this face-down permanent currently qualifies for a turn-face-up special action.
    pub can_turn_face_up: bool,
    /// Whether the underlying card is a permanent card (Manifest / Cloak eligibility).
    pub card_is_permanent: bool,
    /// Whether the underlying card is a creature card (Manifest / Cloak printed-cost eligibility).
    pub card_is_creature: bool,
}

impl FaceDownMetadata {
    /// Construct validated face-down metadata from a card's printed definition.
    pub fn from_definition(
        form: FaceDownForm,
        definition: &CardDefinition,
        turn_face_up_cost: Option<ManaCost>,
    ) -> Result<Self, StateError> {
        let card_is_permanent = is_permanent_definition(definition);
        let card_is_creature = definition.card_types.contains(&CardType::Creature);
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
    pub fn validate(&self) -> Result<(), StateError> {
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

pub fn is_permanent_definition(definition: &CardDefinition) -> bool {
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

#[cfg(test)]
mod tests {
    use super::*;
    use crate::core::ObjectId;

    #[test]
    fn synthetic_token_form_validates_and_formats_faces() {
        let source = ObjectRef {
            id: ObjectId(3),
            incarnation: 1,
        };
        let army = SyntheticTokenForm::Army {
            source,
            subtype: "Orc".into(),
        };
        assert!(army.validate().is_ok());
        assert_eq!(army.name(), "Orc Army Token");
        assert_eq!(army.subtypes(), vec!["Orc", "Army"]);
        assert_eq!(army.colors(), &[ManaColor::Black]);

        let dedup = SyntheticTokenForm::Army {
            source,
            subtype: "army".into(),
        };
        assert_eq!(dedup.name(), "Army Token");
        assert_eq!(dedup.subtypes(), vec!["Army"]);

        let bad = SyntheticTokenForm::Army {
            source,
            subtype: " Orc ".into(),
        };
        assert!(bad.validate().is_err());

        let inc = SyntheticTokenForm::Incubator { source };
        assert!(inc.is_double_faced());
        assert_eq!(inc.face_name(FaceState::Front), "Incubator Token");
        assert_eq!(inc.face_name(FaceState::Back), "Phyrexian Token");
        assert_eq!(inc.face_base_power_toughness(FaceState::Front), None);
        assert_eq!(
            inc.face_base_power_toughness(FaceState::Back),
            Some((0, 0))
        );
    }

    #[test]
    fn shared_type_doors_tracks_unlock_and_lock_transitions() {
        let mut doors = SharedTypeDoors::new("Left Hall", "Right Study", true).unwrap();
        assert!(doors.is_empty());
        assert!(!doors.is_fully_unlocked());

        let first = doors.unlock_by_name("Left Hall").unwrap();
        assert!(first.changed);
        assert!(!first.became_fully_unlocked);
        assert!(!doors.unlock_door(RoomDoor::Left).changed);

        let second = doors.unlock_by_name("Right Study").unwrap();
        assert!(second.changed);
        assert!(second.became_fully_unlocked);
        assert!(doors.is_fully_unlocked());
        assert_eq!(doors.unlocked_names(), vec!["Left Hall", "Right Study"]);

        let locked = doors.lock_by_name("Left Hall").unwrap();
        assert!(locked.changed);
        assert!(!doors.is_fully_unlocked());
        doors.clear_all();
        assert!(doors.is_empty());
    }
}
