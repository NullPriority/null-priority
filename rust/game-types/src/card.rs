//! Printed card characteristics independent of an authored ability or live object.

use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CardType {
    Land,
    Creature,
    Artifact,
    Enchantment,
    Instant,
    Sorcery,
    Planeswalker,
    Battle,
    Kindred,
    Dungeon,
}

impl CardType {
    pub const fn requires_v6(self) -> bool {
        matches!(self, Self::Planeswalker | Self::Battle | Self::Kindred | Self::Dungeon)
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ManaColor {
    White,
    Blue,
    Black,
    Red,
    Green,
    Colorless,
}

impl ManaColor {
    pub const ALL: [Self; 6] = [
        Self::White,
        Self::Blue,
        Self::Black,
        Self::Red,
        Self::Green,
        Self::Colorless,
    ];

    pub const fn index(self) -> usize {
        self as usize
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ManaCost {
    pub generic: u16,
    pub colored: [u16; 6],
}

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CardLayout {
    #[default]
    Single,
    Transform,
    ModalDfc,
    Adventure,
    Split,
    Prepare,
    Flip,
}

impl CardLayout {
    pub const fn is_default(&self) -> bool {
        matches!(self, Self::Single)
    }

    /// CR 712.8e / CR 709.4: back face derives mana value from front face.
    pub const fn uses_front_mana_value_on_back(self) -> bool {
        matches!(self, Self::Transform | Self::Flip)
    }

    /// FaceState::Back represents the chosen spell face without a transform timestamp.
    pub const fn allows_back_face_on_stack(self) -> bool {
        matches!(self, Self::ModalDfc | Self::Adventure | Self::Split | Self::Prepare)
    }

    /// CR 712.11: FaceState::Back may exist on Zone::Battlefield without transformed_timestamp.
    pub const fn allows_non_transformed_back_on_battlefield(self) -> bool {
        matches!(self, Self::ModalDfc)
    }

    /// CR 715.4: secondary face characteristics apply only on Zone::Stack.
    pub const fn secondary_characteristics_stack_only(self) -> bool {
        matches!(self, Self::Adventure)
    }
}
