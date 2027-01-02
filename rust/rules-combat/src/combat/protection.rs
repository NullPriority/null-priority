//! Common quality matching after the caller establishes current or retained source facts.

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

use crate::game::artifacts::protection::{
    ACTUAL_COLORS, ProtectionQuality, ProtectionSubject, eval_protection,
};
use crate::game::artifacts::{CardType, ManaColor};
use crate::game::events::SourceColors;
use crate::game::layers::CharacteristicFacts;
use crate::game::state::SeatId;
use crate::game::wire::{Error, ErrorCode};

const ALL_CARD_TYPES: [CardType; 9] = [
    CardType::Land,
    CardType::Creature,
    CardType::Artifact,
    CardType::Enchantment,
    CardType::Instant,
    CardType::Sorcery,
    CardType::Planeswalker,
    CardType::Battle,
    CardType::Kindred,
];

const fn card_type_bit(card_type: CardType) -> u16 {
    match card_type {
        CardType::Land => 1 << 0,
        CardType::Creature => 1 << 1,
        CardType::Artifact => 1 << 2,
        CardType::Enchantment => 1 << 3,
        CardType::Instant => 1 << 4,
        CardType::Sorcery => 1 << 5,
        CardType::Planeswalker => 1 << 6,
        CardType::Battle => 1 << 7,
        CardType::Kindred => 1 << 8,
        CardType::Dungeon => 1 << 9,
    }
}

fn card_type_mask(card_types: &[CardType]) -> u16 {
    card_types
        .iter()
        .fold(0u16, |mask, &card_type| mask | card_type_bit(card_type))
}

const SUPERTYPE_BASIC: u8 = 1 << 0;
const SUPERTYPE_LEGENDARY: u8 = 1 << 1;
const SUPERTYPE_ONGOING: u8 = 1 << 2;
const SUPERTYPE_SNOW: u8 = 1 << 3;
const SUPERTYPE_WORLD: u8 = 1 << 4;

const fn supertype_mask(basic: bool, legendary: bool, ongoing: bool, snow: bool, world: bool) -> u8 {
    let mut mask = 0u8;
    if basic {
        mask |= SUPERTYPE_BASIC;
    }
    if legendary {
        mask |= SUPERTYPE_LEGENDARY;
    }
    if ongoing {
        mask |= SUPERTYPE_ONGOING;
    }
    if snow {
        mask |= SUPERTYPE_SNOW;
    }
    if world {
        mask |= SUPERTYPE_WORLD;
    }
    mask
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ProtectionSource {
    card_types: u16,
    subtypes: Vec<String>,
    supertypes: u8,
    player: bool,
    mana_value: Option<u32>,
    colors: SourceColors,
    controller: Option<SeatId>,
}

impl ProtectionSource {
    pub fn new(creature: bool, colors: SourceColors) -> Self {
        Self {
            card_types: if creature {
                card_type_bit(CardType::Creature)
            } else {
                0
            },
            subtypes: Vec::new(),
            supertypes: 0,
            player: false,
            mana_value: None,
            colors,
            controller: None,
        }
    }

    pub fn from_object(
        card_types: &[CardType],
        colors: SourceColors,
        mana_value: Option<u32>,
    ) -> Self {
        Self {
            card_types: card_type_mask(card_types),
            subtypes: Vec::new(),
            supertypes: 0,
            player: false,
            mana_value,
            colors,
            controller: None,
        }
    }

    pub fn from_player() -> Self {
        Self {
            card_types: 0,
            subtypes: Vec::new(),
            supertypes: 0,
            player: true,
            mana_value: None,
            colors: SourceColors::default(),
            controller: None,
        }
    }

    pub fn from_subject(subject: ProtectionSubject<'_>) -> Self {
        if subject.is_player {
            let mut source = Self::from_player();
            source.controller = subject.controller;
            source
        } else {
            Self {
                card_types: card_type_mask(subject.card_types),
                subtypes: subject
                    .subtypes
                    .iter()
                    .map(|subtype| subtype.to_ascii_lowercase())
                    .collect(),
                supertypes: supertype_mask(
                    subject.basic,
                    subject.legendary,
                    subject.ongoing,
                    subject.snow,
                    subject.world,
                ),
                player: false,
                mana_value: subject.mana_value,
                colors: SourceColors::from_colors(subject.colors),
                controller: subject.controller,
            }
        }
    }

    pub fn from_facts(facts: &CharacteristicFacts) -> Self {
        Self {
            card_types: card_type_mask(&facts.types),
            subtypes: facts
                .subtypes
                .iter()
                .map(|subtype| subtype.to_ascii_lowercase())
                .collect(),
            supertypes: supertype_mask(
                facts.basic,
                facts.legendary,
                false,
                facts.snow,
                facts.world,
            ),
            player: false,
            mana_value: facts.mana_value,
            colors: SourceColors::from_colors(&facts.colors),
            controller: Some(facts.controller),
        }
    }

    pub(crate) fn with_controller(mut self, controller: SeatId) -> Self {
        self.controller = Some(controller);
        self
    }

    pub fn matches_color(&self, color: ManaColor) -> bool {
        !self.player && self.colors.contains(color)
    }

    fn with_subject<R>(&self, f: impl FnOnce(ProtectionSubject<'_>) -> R) -> R {
        if self.player {
            return f(ProtectionSubject { controller: self.controller, ..ProtectionSubject::for_player() });
        }
        let mut card_types = [CardType::Creature; ALL_CARD_TYPES.len()];
        let mut type_len = 0;
        for card_type in ALL_CARD_TYPES {
            if self.card_types & card_type_bit(card_type) != 0 {
                card_types[type_len] = card_type;
                type_len += 1;
            }
        }
        let mut colors = [ManaColor::Colorless; 5];
        let mut color_len = 0;
        for color in ACTUAL_COLORS {
            if self.colors.contains(color) {
                colors[color_len] = color;
                color_len += 1;
            }
        }
        let mut subject = ProtectionSubject::for_object_full(
            &card_types[..type_len],
            &self.subtypes,
            &colors[..color_len],
            self.mana_value,
            self.supertypes & SUPERTYPE_BASIC != 0,
            self.supertypes & SUPERTYPE_LEGENDARY != 0,
            self.supertypes & SUPERTYPE_ONGOING != 0,
            self.supertypes & SUPERTYPE_SNOW != 0,
            self.supertypes & SUPERTYPE_WORLD != 0,
        );
        subject.controller = self.controller;
        f(subject)
    }

    pub fn matches(&self, quality: &ProtectionQuality) -> bool {
        self.with_subject(|subject| quality.matches_subject(subject))
    }

    fn eval_qualities(&self, qualities: &[ProtectionQuality]) -> Result<bool, Error> {
        if self.controller.is_none() && qualities.iter().any(|quality| matches!(quality, ProtectionQuality::FromPlayer(_))) {
            return Err(Error::new(ErrorCode::UnsupportedCapability, "Protection from a player requires the source controller"));
        }
        self.with_subject(|subject| eval_protection(qualities, Some(subject)))
    }
}

fn is_relevant_quality(quality: &ProtectionQuality) -> bool {
    !matches!(quality, ProtectionQuality::Color(ManaColor::Colorless))
}

fn format_qualities(qualities: &[&ProtectionQuality]) -> String {
    qualities
        .iter()
        .map(|quality| format!("{quality:?}"))
        .collect::<Vec<_>>()
        .join(", ")
}

fn format_colors(colors: &[ManaColor]) -> String {
    colors
        .iter()
        .map(|color| format!("{color:?}"))
        .collect::<Vec<_>>()
        .join(", ")
}

/// Applies only the typed quality. The action, attachment, combat, or
/// damage owner decides what that quality means at its current stage.
/// `ProtectionQuality::Everything` short-circuits to `Ok(true)` even when
/// `source` is `None` (CR 702.16j). Any other missing stage fact is explicit
/// when a grant could matter.
pub fn protected_from(
    grants: &[ProtectionQuality],
    source: Option<ProtectionSource>,
) -> Result<bool, Error> {
    let relevant: Vec<&ProtectionQuality> = grants
        .iter()
        .filter(|quality| is_relevant_quality(quality))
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
    let source = source.ok_or_else(|| {
        Error::new(
            ErrorCode::UnsupportedCapability,
            format!(
                "Protection requires the exact current or retained source facts (relevant qualities: {})",
                format_qualities(&relevant)
            ),
        )
    })?;
    source.eval_qualities(grants)
}

/// CR 702.11d: color-qualified hexproof blocks only opposing actors' spells
/// or abilities from sources matching at least one granted color.
/// A missing source fact is explicit when the grant could matter.
#[allow(dead_code)]
pub fn hexproof_from_blocks(
    grants: &[ManaColor],
    controller: SeatId,
    actor: SeatId,
    source: Option<ProtectionSource>,
) -> Result<bool, Error> {
    if grants.is_empty() || actor == controller {
        return Ok(false);
    }
    let relevant: Vec<ManaColor> = grants
        .iter()
        .copied()
        .filter(|&color| color != ManaColor::Colorless)
        .collect();
    if relevant.is_empty() {
        return Ok(false);
    }
    let source = source.ok_or_else(|| {
        Error::new(
            ErrorCode::UnsupportedCapability,
            format!(
                "Hexproof from a color requires the exact current or retained source facts (controller={controller:?}, actor={actor:?}, relevant colors: {})",
                format_colors(&relevant)
            ),
        )
    })?;
    Ok(relevant
        .into_iter()
        .any(|color| source.matches_color(color)))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::protection::{
        ProtectionColorCount, ProtectionPredicate, ProtectionSupertype,
    };

    #[test]
    fn quality_uses_types_and_distinct_actual_source_colors() {
        let colorless_creature = ProtectionSource::new(true, SourceColors::default());
        assert!(
            protected_from(
                &[ProtectionQuality::Creature],
                Some(colorless_creature.clone())
            )
            .unwrap()
        );
        assert!(
            !protected_from(
                &[ProtectionQuality::Multicolored],
                Some(colorless_creature)
            )
            .unwrap()
        );

        let blue_artifact = ProtectionSource::new(
            false,
            SourceColors::from_colors(&[ManaColor::Blue, ManaColor::Blue, ManaColor::Colorless]),
        );
        assert!(!blue_artifact.matches(&ProtectionQuality::Creature));
        assert!(!blue_artifact.matches(&ProtectionQuality::Multicolored));
        assert!(blue_artifact.matches(&ProtectionQuality::Color(ManaColor::Blue)));

        let two_colors = ProtectionSource::new(
            false,
            SourceColors::from_colors(&[ManaColor::White, ManaColor::Blue]),
        );
        assert!(two_colors.matches(&ProtectionQuality::Multicolored));
    }

    #[test]
    fn all_extended_protection_qualities_match_accurately() {
        use crate::game::artifacts::object_predicate::ManaValueFilter;

        let mono_white_creature = ProtectionSource::from_object(
            &[CardType::Creature],
            SourceColors::from_colors(&[ManaColor::White]),
            Some(2),
        );
        assert!(
            protected_from(
                &[ProtectionQuality::Monocolored],
                Some(mono_white_creature.clone())
            )
            .unwrap()
        );
        assert!(
            protected_from(
                &[ProtectionQuality::AllColors],
                Some(mono_white_creature.clone())
            )
            .unwrap()
        );
        assert!(
            !protected_from(
                &[ProtectionQuality::Multicolored],
                Some(mono_white_creature.clone())
            )
            .unwrap()
        );
        assert!(
            protected_from(
                &[ProtectionQuality::ManaValue(ManaValueFilter::Equal(2))],
                Some(mono_white_creature.clone())
            )
            .unwrap()
        );
        assert!(
            !protected_from(
                &[ProtectionQuality::ManaValue(ManaValueFilter::AtLeast(3))],
                Some(mono_white_creature.clone())
            )
            .unwrap()
        );
        assert!(!protected_from(&[ProtectionQuality::Player], Some(mono_white_creature)).unwrap());

        let colorless_artifact = ProtectionSource::from_object(
            &[CardType::Artifact],
            SourceColors::default(),
            Some(0),
        );
        assert!(
            protected_from(
                &[ProtectionQuality::Artifact],
                Some(colorless_artifact.clone())
            )
            .unwrap()
        );
        assert!(
            !protected_from(
                &[ProtectionQuality::AllColors],
                Some(colorless_artifact.clone())
            )
            .unwrap()
        );
        assert!(
            !protected_from(
                &[ProtectionQuality::Monocolored],
                Some(colorless_artifact.clone())
            )
            .unwrap()
        );
        assert!(
            protected_from(
                &[ProtectionQuality::ManaValue(ManaValueFilter::AtMost(0))],
                Some(colorless_artifact)
            )
            .unwrap()
        );

        let instant = ProtectionSource::from_object(
            &[CardType::Instant],
            SourceColors::from_colors(&[ManaColor::Red]),
            Some(1),
        );
        assert!(protected_from(&[ProtectionQuality::Instant], Some(instant.clone())).unwrap());
        assert!(!protected_from(&[ProtectionQuality::Sorcery], Some(instant)).unwrap());

        let sorcery = ProtectionSource::from_object(
            &[CardType::Sorcery],
            SourceColors::from_colors(&[ManaColor::Green]),
            Some(3),
        );
        assert!(protected_from(&[ProtectionQuality::Sorcery], Some(sorcery.clone())).unwrap());
        assert!(!protected_from(&[ProtectionQuality::Instant], Some(sorcery)).unwrap());

        let enchantment = ProtectionSource::from_object(
            &[CardType::Enchantment],
            SourceColors::from_colors(&[ManaColor::White]),
            Some(2),
        );
        assert!(
            protected_from(&[ProtectionQuality::Enchantment], Some(enchantment.clone())).unwrap()
        );
        assert!(!protected_from(&[ProtectionQuality::Land], Some(enchantment)).unwrap());

        let land = ProtectionSource::from_object(&[CardType::Land], SourceColors::default(), Some(0));
        assert!(protected_from(&[ProtectionQuality::Land], Some(land.clone())).unwrap());
        assert!(!protected_from(&[ProtectionQuality::Enchantment], Some(land)).unwrap());

        let pw = ProtectionSource::from_object(
            &[CardType::Planeswalker],
            SourceColors::from_colors(&[ManaColor::Blue, ManaColor::Black]),
            Some(4),
        );
        assert!(protected_from(&[ProtectionQuality::Planeswalker], Some(pw.clone())).unwrap());
        assert!(protected_from(&[ProtectionQuality::AllColors], Some(pw.clone())).unwrap());
        assert!(protected_from(&[ProtectionQuality::Multicolored], Some(pw.clone())).unwrap());
        assert!(!protected_from(&[ProtectionQuality::Monocolored], Some(pw)).unwrap());

        let player = ProtectionSource::from_player();
        assert!(protected_from(&[ProtectionQuality::Player], Some(player.clone())).unwrap());
        assert!(!protected_from(&[ProtectionQuality::AllColors], Some(player.clone())).unwrap());
        assert!(!protected_from(&[ProtectionQuality::Creature], Some(player.clone())).unwrap());
        assert!(
            !protected_from(
                &[ProtectionQuality::ManaValue(ManaValueFilter::Equal(0))],
                Some(player)
            )
            .unwrap()
        );

        let missing_mv = ProtectionSource::new(true, SourceColors::default());
        assert!(
            !protected_from(
                &[ProtectionQuality::ManaValue(ManaValueFilter::AtMost(10))],
                Some(missing_mv)
            )
            .unwrap()
        );

        let from_subj = ProtectionSource::from_subject(ProtectionSubject::for_object(
            &[CardType::Artifact, CardType::Creature],
            &[ManaColor::White, ManaColor::Green],
            Some(3),
        ));
        assert!(from_subj.matches(&ProtectionQuality::Artifact));
        assert!(from_subj.matches(&ProtectionQuality::Creature));
        assert!(from_subj.matches(&ProtectionQuality::Multicolored));
        assert!(from_subj.matches(&ProtectionQuality::AllColors));
        assert!(from_subj.matches(&ProtectionQuality::ManaValue(ManaValueFilter::Equal(3))));
    }

    #[test]
    fn everything_short_circuits_and_predicates_match_subtypes_and_supertypes() {
        assert!(protected_from(&[ProtectionQuality::Everything], None).unwrap());
        assert!(
            protected_from(
                &[ProtectionQuality::Everything],
                Some(ProtectionSource::from_player())
            )
            .unwrap()
        );

        let snow_basic_land = ProtectionSource::from_subject(ProtectionSubject::for_object_full(
            &[CardType::Land],
            &[],
            &[],
            Some(0),
            true,
            false,
            false,
            true,
            false,
        ));
        let dragon_legend = ProtectionSource::from_subject(ProtectionSubject::for_object_full(
            &[CardType::Creature],
            &["Dragon".to_owned()],
            &[ManaColor::Red],
            Some(5),
            false,
            true,
            false,
            false,
            false,
        ));
        let spirit = ProtectionSource::from_subject(ProtectionSubject::for_object_full(
            &[CardType::Creature],
            &["Spirit".to_owned()],
            &[ManaColor::White],
            Some(2),
            false,
            false,
            false,
            false,
            false,
        ));
        let dragon_missing_mv = ProtectionSource::from_subject(ProtectionSubject::for_object_full(
            &[CardType::Creature],
            &["Dragon".to_owned()],
            &[ManaColor::Red],
            None,
            false,
            false,
            false,
            false,
            false,
        ));

        let basic_snow = ProtectionQuality::Predicate(Box::new(ProtectionPredicate {
            supertypes_all: vec![ProtectionSupertype::Basic, ProtectionSupertype::Snow],
            ..Default::default()
        }));
        assert!(protected_from(&[basic_snow.clone()], Some(snow_basic_land.clone())).unwrap());
        assert!(!protected_from(&[basic_snow], Some(dragon_legend.clone())).unwrap());

        let dragon_pred = ProtectionQuality::Predicate(Box::new(ProtectionPredicate {
            subtypes_all: vec!["dragon".to_owned()],
            ..Default::default()
        }));
        assert!(protected_from(&[dragon_pred.clone()], Some(dragon_legend.clone())).unwrap());
        assert!(!protected_from(&[dragon_pred], Some(spirit.clone())).unwrap());

        let non_spirit_creature = ProtectionQuality::Predicate(Box::new(ProtectionPredicate {
            types_all: vec![CardType::Creature],
            excluded_subtypes: vec!["spirit".to_owned()],
            ..Default::default()
        }));
        assert!(protected_from(&[non_spirit_creature.clone()], Some(dragon_legend.clone())).unwrap());
        assert!(!protected_from(&[non_spirit_creature.clone()], Some(spirit.clone())).unwrap());
        assert!(!protected_from(&[non_spirit_creature], Some(snow_basic_land.clone())).unwrap());

        let colorless_pred = ProtectionQuality::Predicate(Box::new(ProtectionPredicate {
            color_count: Some(ProtectionColorCount::Colorless),
            ..Default::default()
        }));
        assert!(protected_from(&[colorless_pred.clone()], Some(snow_basic_land)).unwrap());
        assert!(!protected_from(&[colorless_pred], Some(dragon_legend)).unwrap());

        let dragon_max_mv_3 = ProtectionQuality::Predicate(Box::new(ProtectionPredicate {
            subtypes_all: vec!["dragon".to_owned()],
            maximum_mana_value: Some(3),
            ..Default::default()
        }));
        // Non-matching subtype short-circuits even without checking mana value.
        assert!(!protected_from(&[dragon_max_mv_3.clone()], Some(spirit)).unwrap());
        // Matching subtype with missing mana value fails closed.
        let err = protected_from(&[dragon_max_mv_3], Some(dragon_missing_mv)).unwrap_err();
        assert_eq!(err.code, ErrorCode::UnsupportedCapability);
    }

    #[test]
    fn relevant_missing_source_is_an_explicit_failure() {
        assert!(!protected_from(&[], None).unwrap());
        assert!(!protected_from(&[ProtectionQuality::Color(ManaColor::Colorless)], None).unwrap());
        let err = protected_from(&[ProtectionQuality::Creature], None).unwrap_err();
        assert_eq!(err.code, ErrorCode::UnsupportedCapability);
        assert!(err.detail.contains("Creature"));
    }

    #[test]
    fn hexproof_from_blocks_only_matching_opposing_sources() {
        let (owner, opponent) = (SeatId(0), SeatId(1));
        let black = ProtectionSource::new(false, SourceColors::from_colors(&[ManaColor::Black]));
        let green_black = ProtectionSource::new(
            true,
            SourceColors::from_colors(&[ManaColor::Green, ManaColor::Black]),
        );
        let green = ProtectionSource::new(true, SourceColors::from_colors(&[ManaColor::Green]));
        let colorless = ProtectionSource::new(false, SourceColors::default());

        assert!(!hexproof_from_blocks(&[ManaColor::Black], owner, owner, None).unwrap());
        assert!(hexproof_from_blocks(&[ManaColor::Black], owner, opponent, Some(black)).unwrap());
        assert!(
            hexproof_from_blocks(&[ManaColor::Black], owner, opponent, Some(green_black)).unwrap()
        );
        assert!(!hexproof_from_blocks(&[ManaColor::Black], owner, opponent, Some(green)).unwrap());
        assert!(
            !hexproof_from_blocks(&[ManaColor::Colorless], owner, opponent, Some(colorless))
                .unwrap()
        );
        assert!(!hexproof_from_blocks(&[ManaColor::Colorless], owner, opponent, None).unwrap());
        assert!(!hexproof_from_blocks(&[], owner, opponent, None).unwrap());
        let err = hexproof_from_blocks(&[ManaColor::Black], owner, opponent, None).unwrap_err();
        assert_eq!(err.code, ErrorCode::UnsupportedCapability);
        assert!(err.detail.contains("Black"));
    }
}
