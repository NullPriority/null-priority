//! Typed source qualities used by stage-specific protection and hexproof-from checks.

use super::object_predicate::ManaValueFilter;
use super::{CardType, ManaColor};
use np_game_types::error::{Error, ErrorCode};
use serde::ser::SerializeMap;
use serde::{Deserialize, Deserializer, Serialize, Serializer};

/// The five actual Magic colors, excluding colorless.
pub const ACTUAL_COLORS: [ManaColor; 5] = [
    ManaColor::White,
    ManaColor::Blue,
    ManaColor::Black,
    ManaColor::Red,
    ManaColor::Green,
];

/// Count distinct actual (non-colorless) colors present on a source.
pub fn actual_color_count(colors: &[ManaColor]) -> usize {
    ACTUAL_COLORS
        .into_iter()
        .filter(|color| colors.contains(color))
        .count()
}

/// Source supertypes evaluated by `ProtectionPredicate`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ProtectionSupertype {
    Basic,
    Legendary,
    Ongoing,
    Snow,
    World,
}

/// Source color-count constraint evaluated by `ProtectionPredicate`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ProtectionColorCount {
    Colorless,
    Colored,
    Monocolored,
    Multicolored,
}

impl ProtectionColorCount {
    pub const fn matches_count(self, count: usize) -> bool {
        match self {
            Self::Colorless => count == 0,
            Self::Colored => count >= 1,
            Self::Monocolored => count == 1,
            Self::Multicolored => count >= 2,
        }
    }
}

/// Conjunction predicate for `ProtectionQuality::Predicate`.
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ProtectionPredicate {
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub types_all: Vec<CardType>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub subtypes_all: Vec<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub excluded_subtypes: Vec<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub supertypes_all: Vec<ProtectionSupertype>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub color_count: Option<ProtectionColorCount>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub minimum_mana_value: Option<u32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub maximum_mana_value: Option<u32>,
}

fn validate_strictly_sorted<T: Ord>(items: &[T], label: &str) -> Result<(), Error> {
    if items.windows(2).any(|pair| pair[0] >= pair[1]) {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            format!("ProtectionPredicate {label} must be strictly sorted and deduplicated"),
        ));
    }
    Ok(())
}

fn validate_subtype_list(subtypes: &[String], label: &str) -> Result<(), Error> {
    for subtype in subtypes {
        if subtype.is_empty()
            || subtype != subtype.trim()
            || !subtype.is_ascii()
            || subtype.bytes().any(|b| b.is_ascii_uppercase())
        {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                format!(
                    "ProtectionPredicate {label} must contain canonical lowercase ASCII subtypes"
                ),
            ));
        }
    }
    validate_strictly_sorted(subtypes, label)
}

impl ProtectionPredicate {
    pub fn is_empty(&self) -> bool {
        self.types_all.is_empty()
            && self.subtypes_all.is_empty()
            && self.excluded_subtypes.is_empty()
            && self.supertypes_all.is_empty()
            && self.color_count.is_none()
            && self.minimum_mana_value.is_none()
            && self.maximum_mana_value.is_none()
    }

    pub const fn requires_mana_value(&self) -> bool {
        self.minimum_mana_value.is_some() || self.maximum_mana_value.is_some()
    }

    pub fn validate(&self) -> Result<(), Error> {
        if self.is_empty() {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "ProtectionPredicate must specify at least one constraint",
            ));
        }
        if self.minimum_mana_value.is_some() && self.maximum_mana_value.is_some() {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "ProtectionPredicate cannot set both minimum_mana_value and maximum_mana_value",
            ));
        }
        validate_strictly_sorted(&self.types_all, "types_all")?;
        validate_strictly_sorted(&self.supertypes_all, "supertypes_all")?;
        validate_subtype_list(&self.subtypes_all, "subtypes_all")?;
        validate_subtype_list(&self.excluded_subtypes, "excluded_subtypes")?;
        if self
            .subtypes_all
            .iter()
            .any(|subtype| self.excluded_subtypes.contains(subtype))
        {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "ProtectionPredicate subtypes_all and excluded_subtypes must be disjoint",
            ));
        }
        Ok(())
    }

    fn matches_non_mana_value(&self, subject: ProtectionSubject<'_>) -> bool {
        if subject.is_player {
            return false;
        }
        if !self.types_all.iter().all(|&t| subject.has_type(t)) {
            return false;
        }
        if !self.subtypes_all.iter().all(|s| subject.has_subtype(s)) {
            return false;
        }
        if self
            .excluded_subtypes
            .iter()
            .any(|s| subject.has_subtype(s))
        {
            return false;
        }
        if !self
            .supertypes_all
            .iter()
            .all(|&st| subject.has_supertype(st))
        {
            return false;
        }
        if let Some(color_count) = self.color_count
            && !color_count.matches_count(subject.color_count())
        {
            return false;
        }
        true
    }

    pub fn matches_subject(&self, subject: ProtectionSubject<'_>) -> bool {
        if !self.matches_non_mana_value(subject) {
            return false;
        }
        if let Some(min) = self.minimum_mana_value
            && !subject.mana_value.is_some_and(|value| value >= min)
        {
            return false;
        }
        if let Some(max) = self.maximum_mana_value
            && !subject.mana_value.is_some_and(|value| value <= max)
        {
            return false;
        }
        true
    }

    /// Evaluate against `subject`, failing closed with `UnsupportedCapability`
    /// only when all non-mana-value checks pass and a required mana value is missing.
    pub fn eval_subject(&self, subject: ProtectionSubject<'_>) -> Result<bool, Error> {
        if !self.matches_non_mana_value(subject) {
            return Ok(false);
        }
        if self.requires_mana_value() && subject.mana_value.is_none() {
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "Protection predicate with mana value bound requires exact source mana value",
            ));
        }
        Ok(self.matches_subject(subject))
    }
}

/// Source facts evaluated against `ProtectionQuality` and `HexproofQuality`.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub struct ProtectionSubject<'a> {
    pub card_types: &'a [CardType],
    pub subtypes: &'a [String],
    pub colors: &'a [ManaColor],
    pub mana_value: Option<u32>,
    pub basic: bool,
    pub legendary: bool,
    pub ongoing: bool,
    pub snow: bool,
    pub world: bool,
    pub is_player: bool,
    pub controller: Option<np_game_types::identity::SeatId>,
}

impl<'a> ProtectionSubject<'a> {
    pub const fn for_object(
        card_types: &'a [CardType],
        colors: &'a [ManaColor],
        mana_value: Option<u32>,
    ) -> Self {
        Self {
            card_types,
            subtypes: &[],
            colors,
            mana_value,
            basic: false,
            legendary: false,
            ongoing: false,
            snow: false,
            world: false,
            is_player: false,
            controller: None,
        }
    }

    #[allow(clippy::too_many_arguments)]
    pub const fn for_object_full(
        card_types: &'a [CardType],
        subtypes: &'a [String],
        colors: &'a [ManaColor],
        mana_value: Option<u32>,
        basic: bool,
        legendary: bool,
        ongoing: bool,
        snow: bool,
        world: bool,
    ) -> Self {
        Self {
            card_types,
            subtypes,
            colors,
            mana_value,
            basic,
            legendary,
            ongoing,
            snow,
            world,
            is_player: false,
            controller: None,
        }
    }

    pub const fn for_player() -> Self {
        Self {
            card_types: &[],
            subtypes: &[],
            colors: &[],
            mana_value: None,
            basic: false,
            legendary: false,
            ongoing: false,
            snow: false,
            world: false,
            is_player: true,
            controller: None,
        }
    }

    pub fn has_type(self, card_type: CardType) -> bool {
        !self.is_player && self.card_types.contains(&card_type)
    }

    pub fn has_subtype(self, subtype: &str) -> bool {
        !self.is_player
            && self
                .subtypes
                .iter()
                .any(|existing| existing.eq_ignore_ascii_case(subtype))
    }

    pub fn has_supertype(self, supertype: ProtectionSupertype) -> bool {
        if self.is_player {
            return false;
        }
        match supertype {
            ProtectionSupertype::Basic => self.basic,
            ProtectionSupertype::Legendary => self.legendary,
            ProtectionSupertype::Ongoing => self.ongoing,
            ProtectionSupertype::Snow => self.snow,
            ProtectionSupertype::World => self.world,
        }
    }

    pub fn has_color(self, color: ManaColor) -> bool {
        !self.is_player && color != ManaColor::Colorless && self.colors.contains(&color)
    }

    pub fn color_count(self) -> usize {
        if self.is_player {
            0
        } else {
            actual_color_count(self.colors)
        }
    }
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum ProtectionQuality {
    /// Unresolved designation for a source-only static ability.
    SourceEntryColor,
    Creature,
    Multicolored,
    Monocolored,
    AllColors,
    Artifact,
    Instant,
    Sorcery,
    Enchantment,
    Land,
    Planeswalker,
    Player,
    Everything,
    Color(ManaColor),
    /// Dynamic input only, resolved to Color by the granting Aura's layer.
    AttachedSourceChosenColor,
    /// Also retains older Auras and Equipment controlled by the granting Aura's controller.
    AttachedSourceChosenColorRetainExisting,
    /// Dynamic template for a creature's same-incarnation entry designation.
    SourceEntryPlayer,
    /// Materialized player quality. These are rules facts, never authored player IDs.
    FromPlayer(np_game_types::identity::SeatId),
    /// Fixed qualities with an exception for the granting Aura's own edge.
    AttachedSourceFixedColor(ManaColor),
    AttachedSourceEnchantment,
    ManaValue(ManaValueFilter),
    Predicate(Box<ProtectionPredicate>),
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct RawProtectionQuality {
    kind: String,
    #[serde(default)]
    color: Option<ManaColor>,
    #[serde(default)]
    filter: Option<ManaValueFilter>,
    #[serde(default)]
    predicate: Option<ProtectionPredicate>,
    #[serde(default)]
    player: Option<np_game_types::identity::SeatId>,
}

impl Serialize for ProtectionQuality {
    fn serialize<S: Serializer>(&self, serializer: S) -> Result<S::Ok, S::Error> {
        let len = match self {
            Self::Color(_)
            | Self::AttachedSourceFixedColor(_)
            | Self::ManaValue(_)
            | Self::Predicate(_)
            | Self::FromPlayer(_) => 2,
            _ => 1,
        };
        let mut map = serializer.serialize_map(Some(len))?;
        let kind = match self {
            Self::SourceEntryColor => "source_entry_color",
            Self::Creature => "creature",
            Self::Multicolored => "multicolored",
            Self::Monocolored => "monocolored",
            Self::AllColors => "all_colors",
            Self::Artifact => "artifact",
            Self::Instant => "instant",
            Self::Sorcery => "sorcery",
            Self::Enchantment => "enchantment",
            Self::Land => "land",
            Self::Planeswalker => "planeswalker",
            Self::Player => "player",
            Self::SourceEntryPlayer => "source_entry_player",
            Self::FromPlayer(_) => "from_player",
            Self::Everything => "everything",
            Self::Color(_) => "color",
            Self::AttachedSourceChosenColor => "attached_source_chosen_color",
            Self::AttachedSourceChosenColorRetainExisting => {
                "attached_source_chosen_color_retain_existing"
            }
            Self::AttachedSourceFixedColor(_) => "attached_source_fixed_color",
            Self::AttachedSourceEnchantment => "attached_source_enchantment",
            Self::ManaValue(_) => "mana_value",
            Self::Predicate(_) => "predicate",
        };
        map.serialize_entry("kind", kind)?;
        match self {
            Self::Color(color) | Self::AttachedSourceFixedColor(color) => {
                map.serialize_entry("color", color)?
            }
            Self::ManaValue(filter) => map.serialize_entry("filter", filter)?,
            Self::Predicate(predicate) => map.serialize_entry("predicate", predicate)?,
            Self::FromPlayer(player) => map.serialize_entry("player", player)?,
            _ => {}
        }
        map.end()
    }
}

impl<'de> Deserialize<'de> for ProtectionQuality {
    fn deserialize<D: Deserializer<'de>>(deserializer: D) -> Result<Self, D::Error> {
        let raw = RawProtectionQuality::deserialize(deserializer)?;
        if raw.kind == "from_player" {
            return match (raw.player, raw.color, raw.filter, raw.predicate) {
                (Some(player), None, None, None) => Ok(Self::FromPlayer(player)),
                _ => Err(serde::de::Error::custom(
                    "typed player protection requires one player seat",
                )),
            };
        }
        if raw.player.is_some() {
            return Err(serde::de::Error::custom(
                "unexpected player seat for protection quality",
            ));
        }

        let unit = |quality: Self| -> Result<Self, D::Error> {
            if raw.color.is_some() || raw.filter.is_some() || raw.predicate.is_some() {
                return Err(serde::de::Error::custom(
                    "unit protection quality cannot carry color, filter, or predicate",
                ));
            }
            Ok(quality)
        };
        match raw.kind.as_str() {
            "source_entry_color" => unit(Self::SourceEntryColor),
            "creature" => unit(Self::Creature),
            "multicolored" => unit(Self::Multicolored),
            "monocolored" => unit(Self::Monocolored),
            "all_colors" => unit(Self::AllColors),
            "artifact" => unit(Self::Artifact),
            "instant" => unit(Self::Instant),
            "sorcery" => unit(Self::Sorcery),
            "enchantment" => unit(Self::Enchantment),
            "land" => unit(Self::Land),
            "planeswalker" => unit(Self::Planeswalker),
            "player" => unit(Self::Player),
            "source_entry_player" => unit(Self::SourceEntryPlayer),
            "everything" => unit(Self::Everything),
            "attached_source_chosen_color" => unit(Self::AttachedSourceChosenColor),
            "attached_source_chosen_color_retain_existing" => {
                unit(Self::AttachedSourceChosenColorRetainExisting)
            }
            "attached_source_enchantment" => unit(Self::AttachedSourceEnchantment),
            "color" | "attached_source_fixed_color" => {
                if raw.filter.is_some() || raw.predicate.is_some() {
                    return Err(serde::de::Error::custom(
                        "color protection quality cannot carry filter or predicate",
                    ));
                }
                let color = raw
                    .color
                    .ok_or_else(|| serde::de::Error::missing_field("color"))?;
                if raw.kind == "attached_source_fixed_color" {
                    Ok(Self::AttachedSourceFixedColor(color))
                } else {
                    Ok(Self::Color(color))
                }
            }
            "mana_value" => {
                if raw.color.is_some() || raw.predicate.is_some() {
                    return Err(serde::de::Error::custom(
                        "mana_value protection quality cannot carry color or predicate",
                    ));
                }
                let filter = raw
                    .filter
                    .ok_or_else(|| serde::de::Error::missing_field("filter"))?;
                Ok(Self::ManaValue(filter))
            }
            "predicate" => {
                if raw.color.is_some() || raw.filter.is_some() {
                    return Err(serde::de::Error::custom(
                        "predicate protection quality cannot carry color or filter",
                    ));
                }
                let predicate = raw
                    .predicate
                    .ok_or_else(|| serde::de::Error::missing_field("predicate"))?;
                predicate.validate().map_err(serde::de::Error::custom)?;
                Ok(Self::Predicate(Box::new(predicate)))
            }
            other => Err(serde::de::Error::unknown_variant(
                other,
                &[
                    "source_entry_color",
                    "creature",
                    "multicolored",
                    "monocolored",
                    "all_colors",
                    "artifact",
                    "instant",
                    "sorcery",
                    "enchantment",
                    "land",
                    "planeswalker",
                    "player",
                    "everything",
                    "attached_source_chosen_color",
                    "attached_source_chosen_color_retain_existing",
                    "color",
                    "mana_value",
                    "predicate",
                ],
            )),
        }
    }
}

impl ProtectionQuality {
    pub fn is_attachment_exception(&self) -> bool {
        matches!(
            self,
            Self::AttachedSourceChosenColor
                | Self::AttachedSourceChosenColorRetainExisting
                | Self::AttachedSourceFixedColor(_)
                | Self::AttachedSourceEnchantment
        )
    }

    pub fn validate(&self) -> Result<(), Error> {
        if matches!(
            self,
            Self::SourceEntryColor | Self::SourceEntryPlayer | Self::FromPlayer(_)
        ) {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "entry designation protection must be resolved on its own source",
            ));
        }
        match self {
            Self::AttachedSourceChosenColor
            | Self::AttachedSourceChosenColorRetainExisting
            | Self::AttachedSourceFixedColor(_)
            | Self::AttachedSourceEnchantment => Err(Error::new(
                ErrorCode::InvalidArtifact,
                "protection exception requires its own attached Aura",
            )),
            Self::Color(ManaColor::Colorless) => Err(Error::new(
                ErrorCode::InvalidArtifact,
                "Colorless is not an actual color for this Protection quality",
            )),
            Self::Predicate(predicate) => predicate.validate(),
            _ => Ok(()),
        }
    }

    pub const fn requires_v6(&self) -> bool {
        !matches!(self, Self::Creature | Self::Multicolored | Self::Color(_))
    }

    pub fn matches_subject(&self, subject: ProtectionSubject<'_>) -> bool {
        match self {
            Self::SourceEntryColor | Self::SourceEntryPlayer => false,
            Self::FromPlayer(player) => subject.controller == Some(*player),
            Self::Creature => subject.has_type(CardType::Creature),
            Self::Artifact => subject.has_type(CardType::Artifact),
            Self::Instant => subject.has_type(CardType::Instant),
            Self::Sorcery => subject.has_type(CardType::Sorcery),
            Self::Enchantment => subject.has_type(CardType::Enchantment),
            Self::Land => subject.has_type(CardType::Land),
            Self::Planeswalker => subject.has_type(CardType::Planeswalker),
            Self::Multicolored => subject.color_count() >= 2,
            Self::Monocolored => subject.color_count() == 1,
            Self::AllColors => subject.color_count() >= 1,
            Self::Color(color) => subject.has_color(*color),
            Self::AttachedSourceChosenColor
            | Self::AttachedSourceChosenColorRetainExisting
            | Self::AttachedSourceFixedColor(_)
            | Self::AttachedSourceEnchantment => false,
            Self::Player => subject.is_player,
            Self::Everything => true,
            Self::ManaValue(filter) => {
                !subject.is_player
                    && subject
                        .mana_value
                        .is_some_and(|value| filter.matches(value))
            }
            Self::Predicate(predicate) => predicate.matches_subject(subject),
        }
    }

    pub fn matches(&self, subject: ProtectionSubject<'_>) -> bool {
        self.matches_subject(subject)
    }

    pub fn applies_to(&self, subject: ProtectionSubject<'_>) -> bool {
        self.matches_subject(subject)
    }
}

/// Evaluate whether any granted `ProtectionQuality` matches `subject`, ignoring
/// non-colorless-irrelevant `Color(Colorless)` entries.
pub fn protected_from_subject(
    qualities: &[ProtectionQuality],
    subject: ProtectionSubject<'_>,
) -> bool {
    qualities
        .iter()
        .filter(|quality| **quality != ProtectionQuality::Color(ManaColor::Colorless))
        .any(|quality| quality.matches_subject(subject))
}

/// Fail-closed protection check matching `combat::protection::protected_from`:
/// returns `UnsupportedCapability` when a relevant quality is present and the
/// caller lacks exact source facts. `ProtectionQuality::Everything` matches
/// immediately even when `subject` is `None` (CR 702.16j).
pub fn eval_protection(
    qualities: &[ProtectionQuality],
    subject: Option<ProtectionSubject<'_>>,
) -> Result<bool, Error> {
    let relevant: Vec<&ProtectionQuality> = qualities
        .iter()
        .filter(|quality| **quality != ProtectionQuality::Color(ManaColor::Colorless))
        .collect();
    if relevant.is_empty() {
        return Ok(false);
    }
    if relevant
        .iter()
        .any(|quality| matches!(quality, ProtectionQuality::Everything))
    {
        return Ok(true);
    }
    let Some(subject) = subject else {
        return Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "Protection requires exact current or retained source facts",
        ));
    };
    for quality in relevant {
        let matched = match quality {
            ProtectionQuality::Predicate(predicate) => predicate.eval_subject(subject)?,
            ProtectionQuality::FromPlayer(_) if subject.controller.is_none() => {
                return Err(Error::new(
                    ErrorCode::UnsupportedCapability,
                    "Protection from a player requires the source controller",
                ));
            }
            _ => quality.matches_subject(subject),
        };
        if matched {
            return Ok(true);
        }
    }
    Ok(false)
}

/// Match one `HexproofQuality` (CR 702.11d) against a spell or ability source.
pub fn matches_hexproof_quality(quality: HexproofQuality, subject: ProtectionSubject<'_>) -> bool {
    if subject.is_player {
        return false;
    }
    match quality {
        HexproofQuality::Color { color } => subject.has_color(color),
        HexproofQuality::CardType { card_type } => subject.has_type(card_type),
        HexproofQuality::Multicolored => subject.color_count() >= 2,
        HexproofQuality::Monocolored => subject.color_count() == 1,
        HexproofQuality::Colorless => subject.color_count() == 0,
    }
}

/// Evaluate color- and quality-qualified hexproof from grants for an actor/source pair.
/// A controller's own spells and abilities are never blocked by hexproof from (CR 702.11d).
pub fn hexproof_from_matches_subject(
    colors_from: &[ManaColor],
    qualities_from: &[HexproofQuality],
    controller_is_actor: bool,
    subject: ProtectionSubject<'_>,
) -> bool {
    if controller_is_actor {
        return false;
    }
    colors_from
        .iter()
        .copied()
        .any(|color| subject.has_color(color))
        || qualities_from
            .iter()
            .copied()
            .any(|quality| matches_hexproof_quality(quality, subject))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn protection_quality_serde_keeps_legacy_wire_shape() {
        assert_eq!(
            serde_json::to_string(&ProtectionQuality::Creature).unwrap(),
            r#"{"kind":"creature"}"#
        );
        assert_eq!(
            serde_json::to_string(&ProtectionQuality::Color(ManaColor::White)).unwrap(),
            r#"{"kind":"color","color":"white"}"#
        );
        let mv = ProtectionQuality::ManaValue(ManaValueFilter::AtMost(3));
        let json = serde_json::to_string(&mv).unwrap();
        assert_eq!(json, r#"{"kind":"mana_value","filter":{"at_most":3}}"#);
        assert_eq!(
            serde_json::from_str::<ProtectionQuality>(&json).unwrap(),
            mv
        );

        // Key-order independent deserialization.
        let reordered: ProtectionQuality =
            serde_json::from_str(r#"{"color":"blue","kind":"color"}"#).unwrap();
        assert_eq!(reordered, ProtectionQuality::Color(ManaColor::Blue));

        // Reject malformed combinations.
        assert!(
            serde_json::from_str::<ProtectionQuality>(r#"{"kind":"creature","color":"red"}"#)
                .is_err()
        );
        assert!(serde_json::from_str::<ProtectionQuality>(r#"{"kind":"mana_value"}"#).is_err());
        assert!(
            serde_json::from_str::<ProtectionQuality>(r#"{"kind":"color","filter":{"equal":2}}"#)
                .is_err()
        );
        assert!(serde_json::from_str::<ProtectionQuality>(r#"{"kind":"unknown"}"#).is_err());
        assert!(
            ProtectionQuality::Color(ManaColor::Colorless)
                .validate()
                .is_err()
        );
    }

    #[test]
    fn protection_quality_matches_all_widened_qualities() {
        let mono_white =
            ProtectionSubject::for_object(&[CardType::Creature], &[ManaColor::White], Some(2));
        assert!(ProtectionQuality::Creature.matches_subject(mono_white));
        assert!(ProtectionQuality::Monocolored.matches_subject(mono_white));
        assert!(!ProtectionQuality::Multicolored.matches_subject(mono_white));
        assert!(ProtectionQuality::AllColors.matches_subject(mono_white));
        assert!(ProtectionQuality::Color(ManaColor::White).matches_subject(mono_white));
        assert!(!ProtectionQuality::Color(ManaColor::Black).matches_subject(mono_white));
        assert!(
            ProtectionQuality::ManaValue(ManaValueFilter::Equal(2)).matches_subject(mono_white)
        );
        assert!(
            !ProtectionQuality::ManaValue(ManaValueFilter::AtLeast(3)).matches_subject(mono_white)
        );
        assert!(!ProtectionQuality::Player.matches_subject(mono_white));

        let multi_pw = ProtectionSubject::for_object(
            &[CardType::Planeswalker],
            &[ManaColor::Blue, ManaColor::Red, ManaColor::Colorless],
            Some(5),
        );
        assert!(ProtectionQuality::Planeswalker.matches_subject(multi_pw));
        assert!(ProtectionQuality::Multicolored.matches_subject(multi_pw));
        assert!(!ProtectionQuality::Monocolored.matches_subject(multi_pw));
        assert!(ProtectionQuality::AllColors.matches_subject(multi_pw));
        assert!(
            ProtectionQuality::ManaValue(ManaValueFilter::AtLeast(4)).matches_subject(multi_pw)
        );

        let colorless_artifact = ProtectionSubject::for_object(&[CardType::Artifact], &[], Some(0));
        assert!(ProtectionQuality::Artifact.matches_subject(colorless_artifact));
        assert!(!ProtectionQuality::AllColors.matches_subject(colorless_artifact));
        assert!(!ProtectionQuality::Monocolored.matches_subject(colorless_artifact));
        assert!(
            ProtectionQuality::ManaValue(ManaValueFilter::AtMost(0))
                .matches_subject(colorless_artifact)
        );

        let instant =
            ProtectionSubject::for_object(&[CardType::Instant], &[ManaColor::Red], Some(1));
        assert!(ProtectionQuality::Instant.matches_subject(instant));
        assert!(!ProtectionQuality::Sorcery.matches_subject(instant));

        let sorcery =
            ProtectionSubject::for_object(&[CardType::Sorcery], &[ManaColor::Green], Some(3));
        assert!(ProtectionQuality::Sorcery.matches_subject(sorcery));
        assert!(!ProtectionQuality::Instant.matches_subject(sorcery));

        let player = ProtectionSubject::for_player();
        assert!(ProtectionQuality::Player.matches_subject(player));
        assert!(!ProtectionQuality::AllColors.matches_subject(player));
        assert!(!ProtectionQuality::ManaValue(ManaValueFilter::Equal(0)).matches_subject(player));
    }

    #[test]
    fn hexproof_from_matches_colors_and_qualities_for_opponents_only() {
        let colorless_artifact =
            ProtectionSubject::for_object(&[CardType::Artifact], &[ManaColor::Colorless], Some(2));
        let mono_black =
            ProtectionSubject::for_object(&[CardType::Instant], &[ManaColor::Black], Some(2));
        let azorius = ProtectionSubject::for_object(
            &[CardType::Creature],
            &[ManaColor::White, ManaColor::Blue],
            Some(3),
        );

        assert!(!hexproof_from_matches_subject(
            &[ManaColor::Black],
            &[HexproofQuality::Colorless],
            true,
            mono_black,
        ));
        assert!(hexproof_from_matches_subject(
            &[ManaColor::Black],
            &[],
            false,
            mono_black,
        ));
        assert!(hexproof_from_matches_subject(
            &[],
            &[HexproofQuality::Colorless],
            false,
            colorless_artifact,
        ));
        assert!(hexproof_from_matches_subject(
            &[],
            &[HexproofQuality::CardType {
                card_type: CardType::Artifact
            }],
            false,
            colorless_artifact,
        ));
        assert!(hexproof_from_matches_subject(
            &[],
            &[HexproofQuality::Monocolored],
            false,
            mono_black,
        ));
        assert!(hexproof_from_matches_subject(
            &[],
            &[HexproofQuality::Multicolored],
            false,
            azorius,
        ));
        assert!(!hexproof_from_matches_subject(
            &[ManaColor::Colorless],
            &[],
            false,
            colorless_artifact,
        ));
        assert!(!matches_hexproof_quality(
            HexproofQuality::Colorless,
            ProtectionSubject::for_player()
        ));
    }

    #[test]
    fn requires_v6_preserves_legacy_variants() {
        for q in [
            ProtectionQuality::Creature,
            ProtectionQuality::Multicolored,
            ProtectionQuality::Color(ManaColor::Green),
        ] {
            assert!(!q.requires_v6());
        }
        let pred = ProtectionQuality::Predicate(Box::new(ProtectionPredicate {
            subtypes_all: vec!["dragon".to_owned()],
            ..Default::default()
        }));
        for q in [
            ProtectionQuality::Monocolored,
            ProtectionQuality::AllColors,
            ProtectionQuality::Artifact,
            ProtectionQuality::Instant,
            ProtectionQuality::Sorcery,
            ProtectionQuality::Enchantment,
            ProtectionQuality::Land,
            ProtectionQuality::Planeswalker,
            ProtectionQuality::Player,
            ProtectionQuality::Everything,
            ProtectionQuality::ManaValue(ManaValueFilter::AtMost(3)),
            pred,
        ] {
            assert!(q.requires_v6());
        }
    }

    #[test]
    fn new_variants_serde_roundtrip_and_validation() {
        assert_eq!(
            serde_json::to_string(&ProtectionQuality::Enchantment).unwrap(),
            r#"{"kind":"enchantment"}"#
        );
        assert_eq!(
            serde_json::to_string(&ProtectionQuality::Land).unwrap(),
            r#"{"kind":"land"}"#
        );
        assert_eq!(
            serde_json::to_string(&ProtectionQuality::Everything).unwrap(),
            r#"{"kind":"everything"}"#
        );
        assert_eq!(
            serde_json::from_str::<ProtectionQuality>(r#"{"kind":"everything"}"#).unwrap(),
            ProtectionQuality::Everything
        );

        let pred = ProtectionQuality::Predicate(Box::new(ProtectionPredicate {
            types_all: vec![CardType::Creature],
            subtypes_all: vec!["angel".to_owned(), "demon".to_owned()],
            excluded_subtypes: vec!["spirit".to_owned()],
            supertypes_all: vec![ProtectionSupertype::Legendary, ProtectionSupertype::Snow],
            color_count: Some(ProtectionColorCount::Colored),
            maximum_mana_value: Some(3),
            ..Default::default()
        }));
        let json = serde_json::to_string(&pred).unwrap();
        assert_eq!(
            serde_json::from_str::<ProtectionQuality>(&json).unwrap(),
            pred
        );

        // Key-order independent deserialization.
        let reordered: ProtectionQuality = serde_json::from_str(
            r#"{"predicate":{"subtypes_all":["dragon"],"types_all":["creature"]},"kind":"predicate"}"#,
        )
        .unwrap();
        assert_eq!(
            reordered,
            ProtectionQuality::Predicate(Box::new(ProtectionPredicate {
                types_all: vec![CardType::Creature],
                subtypes_all: vec!["dragon".to_owned()],
                ..Default::default()
            }))
        );

        // Rejected adjacent shapes.
        assert!(serde_json::from_str::<ProtectionQuality>(r#"{"kind":"predicate"}"#).is_err());
        assert!(
            serde_json::from_str::<ProtectionQuality>(r#"{"kind":"predicate","predicate":{}}"#)
                .is_err()
        );
        assert!(
            serde_json::from_str::<ProtectionQuality>(
                r#"{"kind":"predicate","predicate":{"unknown":1}}"#
            )
            .is_err()
        );
        assert!(
            serde_json::from_str::<ProtectionQuality>(r#"{"kind":"everything","color":"red"}"#)
                .is_err()
        );
        assert!(
            serde_json::from_str::<ProtectionQuality>(
                r#"{"kind":"color","color":"red","predicate":{"subtypes_all":["dragon"]}}"#
            )
            .is_err()
        );

        // Validation rejections.
        assert!(ProtectionPredicate::default().validate().is_err());
        assert!(
            ProtectionPredicate {
                subtypes_all: vec!["spirit".to_owned()],
                excluded_subtypes: vec!["spirit".to_owned()],
                ..Default::default()
            }
            .validate()
            .is_err()
        );
        assert!(
            ProtectionPredicate {
                minimum_mana_value: Some(1),
                maximum_mana_value: Some(3),
                ..Default::default()
            }
            .validate()
            .is_err()
        );
        assert!(
            ProtectionPredicate {
                subtypes_all: vec!["Dragon".to_owned()],
                ..Default::default()
            }
            .validate()
            .is_err()
        );
        assert!(
            ProtectionPredicate {
                subtypes_all: vec!["".to_owned()],
                ..Default::default()
            }
            .validate()
            .is_err()
        );
        assert!(
            ProtectionPredicate {
                subtypes_all: vec!["goblin".to_owned(), "demon".to_owned()],
                ..Default::default()
            }
            .validate()
            .is_err()
        );
    }

    #[test]
    fn everything_and_predicate_matching_and_fail_closed_eval() {
        let elf_subtypes = vec!["elf".to_owned()];
        let spirit_subtypes = vec!["spirit".to_owned()];
        let arcane_subtypes = vec!["arcane".to_owned()];
        let dragon_upper = vec!["Dragon".to_owned()];

        let snow_land = ProtectionSubject::for_object_full(
            &[CardType::Land],
            &[],
            &[],
            Some(0),
            true,
            false,
            false,
            true,
            false,
        );
        let legend_creature = ProtectionSubject::for_object_full(
            &[CardType::Creature],
            &elf_subtypes,
            &[ManaColor::Green],
            Some(3),
            false,
            true,
            false,
            false,
            false,
        );
        let spirit_creature = ProtectionSubject::for_object_full(
            &[CardType::Creature],
            &spirit_subtypes,
            &[ManaColor::White],
            Some(2),
            false,
            false,
            false,
            false,
            false,
        );
        let arcane_instant = ProtectionSubject::for_object_full(
            &[CardType::Instant],
            &arcane_subtypes,
            &[ManaColor::Red],
            Some(1),
            false,
            false,
            false,
            false,
            false,
        );
        let dragon_no_mv = ProtectionSubject::for_object_full(
            &[CardType::Creature],
            &dragon_upper,
            &[ManaColor::Red],
            None,
            false,
            false,
            false,
            false,
            false,
        );
        let enchantment = ProtectionSubject::for_object(&[CardType::Enchantment], &[], Some(2));
        let player = ProtectionSubject::for_player();

        // Unit variants.
        assert!(ProtectionQuality::Enchantment.matches_subject(enchantment));
        assert!(!ProtectionQuality::Enchantment.matches_subject(snow_land));
        assert!(ProtectionQuality::Land.matches_subject(snow_land));
        assert!(!ProtectionQuality::Land.matches_subject(enchantment));
        assert!(ProtectionQuality::Everything.matches_subject(snow_land));
        assert!(ProtectionQuality::Everything.matches_subject(enchantment));
        assert!(ProtectionQuality::Everything.matches_subject(player));
        assert!(ProtectionQuality::Everything.matches_subject(dragon_no_mv));

        // Everything matches immediately even with None subject (CR 702.16j).
        assert_eq!(
            eval_protection(&[ProtectionQuality::Everything], None).unwrap(),
            true
        );

        // Conjunction predicates.
        let non_spirit_creature = ProtectionPredicate {
            types_all: vec![CardType::Creature],
            excluded_subtypes: vec!["spirit".to_owned()],
            ..Default::default()
        };
        assert!(non_spirit_creature.matches_subject(legend_creature));
        assert!(!non_spirit_creature.matches_subject(spirit_creature));
        assert!(!non_spirit_creature.matches_subject(arcane_instant));

        let snow_pred = ProtectionPredicate {
            supertypes_all: vec![ProtectionSupertype::Snow],
            ..Default::default()
        };
        assert!(snow_pred.matches_subject(snow_land));
        assert!(!snow_pred.matches_subject(legend_creature));

        let legend_creature_pred = ProtectionPredicate {
            types_all: vec![CardType::Creature],
            supertypes_all: vec![ProtectionSupertype::Legendary],
            ..Default::default()
        };
        assert!(legend_creature_pred.matches_subject(legend_creature));
        assert!(!legend_creature_pred.matches_subject(spirit_creature));

        let arcane_pred = ProtectionPredicate {
            subtypes_all: vec!["arcane".to_owned()],
            ..Default::default()
        };
        assert!(arcane_pred.matches_subject(arcane_instant));
        assert!(!arcane_pred.matches_subject(legend_creature));

        let dragon_pred = ProtectionPredicate {
            subtypes_all: vec!["dragon".to_owned()],
            ..Default::default()
        };
        assert!(dragon_pred.matches_subject(dragon_no_mv));
        assert!(!dragon_pred.matches_subject(legend_creature));

        let colorless_pred = ProtectionPredicate {
            color_count: Some(ProtectionColorCount::Colorless),
            ..Default::default()
        };
        assert!(colorless_pred.matches_subject(snow_land));
        assert!(!colorless_pred.matches_subject(legend_creature));

        let max_mv_3 = ProtectionPredicate {
            maximum_mana_value: Some(3),
            ..Default::default()
        };
        assert!(max_mv_3.matches_subject(snow_land));
        assert!(max_mv_3.matches_subject(legend_creature));
        assert!(!max_mv_3.matches_subject(dragon_no_mv));

        // Fail-closed MV evaluation vs short-circuit mismatch.
        let max_mv_quality = [ProtectionQuality::Predicate(Box::new(max_mv_3))];
        assert!(eval_protection(&max_mv_quality, Some(dragon_no_mv)).is_err());

        let dragon_max_mv_3 = [ProtectionQuality::Predicate(Box::new(
            ProtectionPredicate {
                subtypes_all: vec!["dragon".to_owned()],
                maximum_mana_value: Some(3),
                ..Default::default()
            },
        ))];
        // Known subtype mismatch short-circuits to Ok(false) even when mana_value is None.
        assert_eq!(
            eval_protection(
                &dragon_max_mv_3,
                Some(ProtectionSubject::for_object(
                    &[CardType::Creature],
                    &[ManaColor::Red],
                    None,
                ))
            )
            .unwrap(),
            false
        );
        assert!(eval_protection(&dragon_max_mv_3, Some(dragon_no_mv)).is_err());
    }

    #[test]
    fn eval_protection_fails_closed_without_source_facts() {
        let artifact = ProtectionSubject::for_object(&[CardType::Artifact], &[], Some(2));
        assert!(ProtectionQuality::Artifact.matches(artifact));
        assert!(ProtectionQuality::Artifact.applies_to(artifact));
        assert!(protected_from_subject(
            &[ProtectionQuality::Artifact],
            artifact
        ));
        assert!(!protected_from_subject(
            &[ProtectionQuality::Color(ManaColor::Colorless)],
            artifact
        ));
        assert_eq!(
            eval_protection(&[ProtectionQuality::Color(ManaColor::Colorless)], None).unwrap(),
            false
        );
        assert!(eval_protection(&[ProtectionQuality::Artifact], None).is_err());
        assert_eq!(
            eval_protection(&[ProtectionQuality::Artifact], Some(artifact)).unwrap(),
            true
        );
    }
}

/// Qualified hexproof target class (CR 702.11d).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum HexproofQuality {
    Color { color: ManaColor },
    CardType { card_type: CardType },
    Multicolored,
    Monocolored,
    Colorless,
}

impl HexproofQuality {
    pub fn validate(self) -> Result<(), Error> {
        match self {
            Self::Color { color } => {
                validate_actual_color(color, "color-qualified hexproof requires an actual color")
            }
            Self::CardType { .. } | Self::Multicolored | Self::Monocolored | Self::Colorless => {
                Ok(())
            }
        }
    }

    pub fn matches(self, subject: super::protection::ProtectionSubject<'_>) -> bool {
        super::protection::matches_hexproof_quality(self, subject)
    }
}

pub fn validate_actual_color(color: ManaColor, detail: &'static str) -> Result<(), Error> {
    if color == ManaColor::Colorless {
        return Err(Error::new(ErrorCode::InvalidArtifact, detail));
    }
    Ok(())
}
