//! Thin forwarding shim for `np_rules_combat::combat::protection`.

pub use np_rules_combat::combat::protection::{
    ProtectionSource, hexproof_from_blocks, protected_from,
};

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::artifacts::protection::{
        ProtectionColorCount, ProtectionPredicate, ProtectionQuality, ProtectionSubject,
        ProtectionSupertype,
    };
    use crate::game::artifacts::{CardType, ManaColor};
    use crate::game::events::SourceColors;
    use crate::game::state::SeatId;
    use crate::game::wire::ErrorCode;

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
