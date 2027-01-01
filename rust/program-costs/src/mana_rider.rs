//! Immutable, closed mana producers observing a committed paid tap.

use super::{CardType, ManaBundle, ManaColor, ObjectPredicate};
use np_game_types::error::{Error, ErrorCode};
use serde::{Deserialize, Serialize};

const MAX_MANA_AMOUNT: u32 = i32::MAX as u32;

fn is_zero_u32(value: &u32) -> bool {
    *value == 0
}

#[derive(
    Clone, Copy, Debug, Default, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize,
)]
#[serde(rename_all = "snake_case")]
pub enum ManaRiderSubject {
    #[default]
    Land,
    Plains,
    Island,
    Swamp,
    Mountain,
    Forest,
    SnowLand,
}

impl ManaRiderSubject {
    pub const ALL: [Self; 7] = [
        Self::Land,
        Self::Plains,
        Self::Island,
        Self::Swamp,
        Self::Mountain,
        Self::Forest,
        Self::SnowLand,
    ];

    pub const fn is_land(&self) -> bool {
        matches!(self, Self::Land)
    }

    pub const fn basic_land_subtype(self) -> Option<&'static str> {
        match self {
            Self::Plains => Some("plains"),
            Self::Island => Some("island"),
            Self::Swamp => Some("swamp"),
            Self::Mountain => Some("mountain"),
            Self::Forest => Some("forest"),
            Self::Land | Self::SnowLand => None,
        }
    }

    pub const fn is_basic_land_type(self) -> bool {
        self.basic_land_subtype().is_some()
    }

    pub const fn requires_snow(self) -> bool {
        matches!(self, Self::SnowLand)
    }

    pub const fn requires_v6(self) -> bool {
        !matches!(self, Self::Land)
    }

    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Land => "land",
            Self::Plains => "plains",
            Self::Island => "island",
            Self::Swamp => "swamp",
            Self::Mountain => "mountain",
            Self::Forest => "forest",
            Self::SnowLand => "snow_land",
        }
    }

    pub fn matches_permanent(
        self,
        types: &[CardType],
        subtypes: &[String],
        snow: bool,
        basic: bool,
        basic_only: bool,
    ) -> bool {
        if !types.contains(&CardType::Land) {
            return false;
        }
        if basic_only && !basic {
            return false;
        }
        match self {
            Self::Land => true,
            Self::SnowLand => snow,
            Self::Plains | Self::Island | Self::Swamp | Self::Mountain | Self::Forest => self
                .basic_land_subtype()
                .is_some_and(|target| subtypes.iter().any(|s| s.eq_ignore_ascii_case(target))),
        }
    }

    pub fn matches_subject_predicate(self, predicate: &ObjectPredicate) -> bool {
        predicate.types_all == [CardType::Land]
            && match self {
                Self::Land => predicate.subtypes_any.is_empty(),
                Self::Plains | Self::Island | Self::Swamp | Self::Mountain | Self::Forest => self
                    .basic_land_subtype()
                    .is_some_and(|subtype| predicate.subtypes_any.as_slice() == [subtype]),
                Self::SnowLand => {
                    predicate.subtypes_any.is_empty()
                        && predicate.supertypes_all.iter().any(|s| s == "snow")
                }
            }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ManaRiderScope {
    Attached,
    Controller,
    Any,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, Hash, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum TriggeredManaOutput {
    AnyColor { amount: u32 },
    ProducedType { amount: u32 },
    ChosenColor { amount: u32 },
    FixedBundle { bundle: ManaBundle },
}

impl TriggeredManaOutput {
    pub const fn amount(self) -> u32 {
        match self {
            Self::AnyColor { amount }
            | Self::ProducedType { amount }
            | Self::ChosenColor { amount } => amount,
            Self::FixedBundle { bundle } => bundle[0]
                .saturating_add(bundle[1])
                .saturating_add(bundle[2])
                .saturating_add(bundle[3])
                .saturating_add(bundle[4])
                .saturating_add(bundle[5]),
        }
    }
}

/// Qualifier on a permanent tapped by the rider's controller for mana.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum ControllerTapManaFilter {
    Creature,
    LandCreature,
    PermanentProducingColor { color: ManaColor },
}

impl ControllerTapManaFilter {
    fn matches_types(self, types: &[CardType]) -> bool {
        match self {
            Self::Creature => types.contains(&CardType::Creature),
            Self::LandCreature => {
                types.contains(&CardType::Land) && types.contains(&CardType::Creature)
            }
            Self::PermanentProducingColor { .. } => !types.is_empty(),
        }
    }

    pub fn matches_output(self, produced: &ManaBundle) -> bool {
        match self {
            Self::Creature | Self::LandCreature => produced.iter().any(|&amount| amount > 0),
            Self::PermanentProducingColor { color } => produced[color.index()] > 0,
        }
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum ImmediateManaRider {
    AttachedLand {
        fixed_bundle: ManaBundle,
        #[serde(default, skip_serializing_if = "is_zero_u32")]
        snow_amount: u32,
        #[serde(default, skip_serializing_if = "ManaRiderSubject::is_land")]
        subject: ManaRiderSubject,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        basic_only: bool,
    },
    AttachedChosenColor {
        subject: ManaRiderSubject,
        amount: u32,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        include_colorless: bool,
        #[serde(default, skip_serializing_if = "is_zero_u32")]
        snow_amount: u32,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        basic_only: bool,
    },
    TriggeredManaChoice {
        scope: ManaRiderScope,
        output: TriggeredManaOutput,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        subtypes_any: Vec<String>,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        basic_only: bool,
    },
    ControllerTapFixedMana {
        filter: ControllerTapManaFilter,
        bundle: ManaBundle,
    },
}

impl ImmediateManaRider {
    pub const fn attached_land(fixed_bundle: ManaBundle) -> Self {
        Self::AttachedLand {
            fixed_bundle,
            snow_amount: 0,
            subject: ManaRiderSubject::Land,
            basic_only: false,
        }
    }

    pub const fn attached_chosen_color(subject: ManaRiderSubject, amount: u32) -> Self {
        Self::AttachedChosenColor {
            subject,
            amount,
            include_colorless: false,
            snow_amount: 0,
            basic_only: false,
        }
    }

    pub const fn subject(&self) -> ManaRiderSubject {
        match self {
            Self::AttachedLand { subject, .. } | Self::AttachedChosenColor { subject, .. } => {
                *subject
            }
            Self::TriggeredManaChoice { .. } | Self::ControllerTapFixedMana { .. } => {
                ManaRiderSubject::Land
            }
        }
    }

    pub const fn snow_amount(&self) -> u32 {
        match self {
            Self::AttachedLand { snow_amount, .. }
            | Self::AttachedChosenColor { snow_amount, .. } => *snow_amount,
            Self::TriggeredManaChoice { .. } | Self::ControllerTapFixedMana { .. } => 0,
        }
    }

    pub const fn basic_only(&self) -> bool {
        match self {
            Self::AttachedLand { basic_only, .. }
            | Self::AttachedChosenColor { basic_only, .. }
            | Self::TriggeredManaChoice { basic_only, .. } => *basic_only,
            Self::ControllerTapFixedMana { .. } => false,
        }
    }

    pub const fn produces_colorless(&self) -> bool {
        match self {
            Self::AttachedLand { fixed_bundle, .. } => {
                fixed_bundle[ManaColor::Colorless.index()] > 0
            }
            Self::AttachedChosenColor {
                include_colorless, ..
            } => *include_colorless,
            Self::TriggeredManaChoice {
                output: TriggeredManaOutput::FixedBundle { bundle },
                ..
            }
            | Self::ControllerTapFixedMana { bundle, .. } => {
                bundle[ManaColor::Colorless.index()] > 0
            }
            Self::TriggeredManaChoice { .. } => false,
        }
    }

    pub const fn produces_snow(&self) -> bool {
        self.snow_amount() > 0
    }

    pub const fn snow_bundle(&self) -> Option<ManaBundle> {
        let snow = self.snow_amount();
        if snow > 0 {
            Some([0, 0, 0, 0, 0, snow])
        } else {
            None
        }
    }

    pub fn resolve_base_bundle(&self, chosen_color: Option<ManaColor>) -> Option<ManaBundle> {
        match self {
            Self::AttachedLand { fixed_bundle, .. } => fixed_bundle
                .iter()
                .any(|&amt| amt > 0)
                .then_some(*fixed_bundle),
            Self::AttachedChosenColor {
                amount,
                include_colorless,
                ..
            } => {
                let color = chosen_color?;
                if *amount == 0 || (color == ManaColor::Colorless && !*include_colorless) {
                    return None;
                }
                let mut bundle = [0u32; 6];
                bundle[color.index()] = *amount;
                Some(bundle)
            }
            Self::TriggeredManaChoice { .. } | Self::ControllerTapFixedMana { .. } => None,
        }
    }

    /// Split emitted output into `(bundle, snow)` lots for `events/mana_production.rs`.
    pub fn split_output_lots(
        &self,
        chosen_color: Option<ManaColor>,
        provider_snow: bool,
    ) -> Vec<(ManaBundle, bool)> {
        let mut lots = Vec::with_capacity(2);
        if let Some(base) = self.resolve_base_bundle(chosen_color) {
            lots.push((base, provider_snow));
        }
        if let Some(snow) = self.snow_bundle() {
            lots.push((snow, true));
        }
        lots
    }

    pub fn matches_subject(
        &self,
        types: &[CardType],
        subtypes: &[String],
        snow: bool,
        basic: bool,
    ) -> bool {
        match self {
            Self::ControllerTapFixedMana { filter, .. } => filter.matches_types(types),
            Self::TriggeredManaChoice {
                subtypes_any,
                basic_only,
                ..
            } => {
                if !types.contains(&CardType::Land) || (*basic_only && !basic) {
                    return false;
                }
                subtypes_any.is_empty()
                    || subtypes_any
                        .iter()
                        .any(|target| subtypes.iter().any(|s| s.eq_ignore_ascii_case(target)))
            }
            _ => self
                .subject()
                .matches_permanent(types, subtypes, snow, basic, self.basic_only()),
        }
    }

    pub const fn requires_v6(&self) -> bool {
        match self {
            Self::AttachedLand {
                snow_amount,
                subject,
                basic_only,
                ..
            } => *snow_amount > 0 || *basic_only || subject.requires_v6(),
            Self::AttachedChosenColor { .. }
            | Self::TriggeredManaChoice { .. }
            | Self::ControllerTapFixedMana { .. } => true,
        }
    }

    /// Checked total mana units emitted by this rider (including snow mana).
    pub fn total_output(&self) -> Result<u32, Error> {
        let total = match self {
            Self::AttachedLand {
                fixed_bundle,
                snow_amount,
                ..
            } => {
                let mut sum = 0u32;
                for &amount in fixed_bundle {
                    sum = sum.checked_add(amount).ok_or_else(|| {
                        Error::new(
                            ErrorCode::InvalidArtifact,
                            "immediate mana rider output overflow",
                        )
                    })?;
                }
                sum.checked_add(*snow_amount).ok_or_else(|| {
                    Error::new(
                        ErrorCode::InvalidArtifact,
                        "immediate mana rider output overflow",
                    )
                })?
            }
            Self::AttachedChosenColor {
                amount,
                snow_amount,
                ..
            } => amount.checked_add(*snow_amount).ok_or_else(|| {
                Error::new(
                    ErrorCode::InvalidArtifact,
                    "immediate mana rider output overflow",
                )
            })?,
            Self::TriggeredManaChoice {
                output: TriggeredManaOutput::FixedBundle { bundle },
                ..
            }
            | Self::ControllerTapFixedMana { bundle, .. } => {
                let mut sum = 0u32;
                for &amount in bundle {
                    sum = sum.checked_add(amount).ok_or_else(|| {
                        Error::new(
                            ErrorCode::InvalidArtifact,
                            "immediate mana rider output overflow",
                        )
                    })?;
                }
                sum
            }
            Self::TriggeredManaChoice { output, .. } => output.amount(),
        };
        if total > MAX_MANA_AMOUNT {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "immediate mana rider output exceeds i32 range",
            ));
        }
        Ok(total)
    }

    pub fn is_multi_mana(&self) -> bool {
        self.total_output().is_ok_and(|total| total >= 2)
    }

    pub fn validate(&self) -> Result<(), Error> {
        let total = self.total_output()?;
        match self {
            Self::AttachedLand { .. } | Self::ControllerTapFixedMana { .. } if total > 0 => Ok(()),
            Self::AttachedChosenColor { amount, .. } if *amount > 0 => Ok(()),
            Self::TriggeredManaChoice {
                output,
                subtypes_any,
                ..
            } if output.amount() > 0 => {
                for subtype in subtypes_any {
                    if !matches!(
                        subtype.as_str(),
                        "plains" | "island" | "swamp" | "mountain" | "forest"
                    ) {
                        return Err(Error::new(
                            ErrorCode::InvalidArtifact,
                            "triggered mana choice subtype must be a lowercase basic land type",
                        ));
                    }
                }
                Ok(())
            }
            _ => Err(Error::new(
                ErrorCode::InvalidArtifact,
                "immediate mana rider requires positive output",
            )),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn chosen_color_rider_requires_positive_amount() {
        assert!(
            ImmediateManaRider::attached_chosen_color(ManaRiderSubject::Forest, 1)
                .validate()
                .is_ok()
        );
        assert!(
            ImmediateManaRider::attached_chosen_color(ManaRiderSubject::Forest, 0)
                .validate()
                .is_err()
        );
    }

    #[test]
    fn widened_subjects_snow_colorless_and_multi_mana_validate() {
        for subject in [
            ManaRiderSubject::Plains,
            ManaRiderSubject::Island,
            ManaRiderSubject::Swamp,
            ManaRiderSubject::Mountain,
            ManaRiderSubject::Forest,
        ] {
            assert!(subject.is_basic_land_type());
            assert!(subject.requires_v6());
            let rider = ImmediateManaRider::AttachedChosenColor {
                subject,
                amount: 1,
                include_colorless: true,
                snow_amount: 1,
                basic_only: true,
            };
            assert!(rider.validate().is_ok());
            assert!(rider.produces_colorless());
            assert!(rider.produces_snow());
            assert!(rider.basic_only());
            assert!(rider.is_multi_mana());
            assert_eq!(rider.total_output().unwrap(), 2);

            let encoded = serde_json::to_string(&rider).expect("serialize rider");
            let decoded: ImmediateManaRider =
                serde_json::from_str(&encoded).expect("deserialize rider");
            assert_eq!(decoded, rider);
        }

        let snow_only = ImmediateManaRider::AttachedLand {
            fixed_bundle: [0; 6],
            snow_amount: 2,
            subject: ManaRiderSubject::SnowLand,
            basic_only: false,
        };
        assert!(snow_only.validate().is_ok());
        assert!(snow_only.requires_v6());
        assert!(snow_only.subject().requires_snow());
        assert!(snow_only.is_multi_mana());

        let colorless_multi = ImmediateManaRider::attached_land([1, 0, 0, 0, 0, 2]);
        assert!(colorless_multi.validate().is_ok());
        assert!(colorless_multi.produces_colorless());
        assert!(colorless_multi.is_multi_mana());
        assert!(!colorless_multi.requires_v6());

        let overflow = ImmediateManaRider::AttachedLand {
            fixed_bundle: [u32::MAX, 0, 0, 0, 0, 0],
            snow_amount: 1,
            subject: ManaRiderSubject::Land,
            basic_only: false,
        };
        assert!(overflow.validate().is_err());

        // Legacy JSON missing new defaulted fields deserializes seamlessly.
        let legacy: ImmediateManaRider =
            serde_json::from_str(r#"{"kind":"attached_land","fixed_bundle":[0,0,0,0,1,0]}"#)
                .expect("legacy attached_land deserialize");
        assert_eq!(
            legacy,
            ImmediateManaRider::attached_land([0, 0, 0, 0, 1, 0])
        );
    }

    #[test]
    fn subject_matching_and_snow_lot_splitting_enforce_basic_only_and_snow() {
        let land = [CardType::Land];
        let forest = vec!["Forest".to_string()];
        let plains = vec!["Plains".to_string()];

        assert!(ManaRiderSubject::Land.matches_permanent(&land, &plains, false, false, false));
        assert!(!ManaRiderSubject::Land.matches_permanent(&land, &plains, false, false, true));
        assert!(ManaRiderSubject::Land.matches_permanent(&land, &plains, false, true, true));
        assert!(ManaRiderSubject::Forest.matches_permanent(&land, &forest, false, true, true));
        assert!(!ManaRiderSubject::Forest.matches_permanent(&land, &plains, false, true, false));
        assert!(!ManaRiderSubject::SnowLand.matches_permanent(&land, &forest, false, true, false));
        assert!(ManaRiderSubject::SnowLand.matches_permanent(&land, &forest, true, true, true));
        assert!(!ManaRiderSubject::Land.matches_permanent(
            &[CardType::Artifact],
            &forest,
            true,
            true,
            false
        ));

        let rider = ImmediateManaRider::AttachedChosenColor {
            subject: ManaRiderSubject::Forest,
            amount: 1,
            include_colorless: false,
            snow_amount: 1,
            basic_only: true,
        };
        assert!(rider.matches_subject(&land, &forest, false, true));
        assert!(!rider.matches_subject(&land, &forest, false, false));
        assert_eq!(
            rider.split_output_lots(Some(ManaColor::Green), false),
            vec![([0, 0, 0, 0, 1, 0], false), ([0, 0, 0, 0, 0, 1], true)]
        );
        assert_eq!(
            rider.split_output_lots(Some(ManaColor::Colorless), false),
            vec![([0, 0, 0, 0, 0, 1], true)]
        );

        let snow_only = ImmediateManaRider::AttachedLand {
            fixed_bundle: [0; 6],
            snow_amount: 2,
            subject: ManaRiderSubject::SnowLand,
            basic_only: false,
        };
        assert_eq!(
            snow_only.split_output_lots(None, false),
            vec![([0, 0, 0, 0, 0, 2], true)]
        );

        let bad_chosen_zero = ImmediateManaRider::AttachedChosenColor {
            subject: ManaRiderSubject::Land,
            amount: 0,
            include_colorless: false,
            snow_amount: 1,
            basic_only: false,
        };
        assert!(bad_chosen_zero.validate().is_err());
    }

    #[test]
    fn triggered_mana_choice_serde_validation_and_matching() {
        let rider = ImmediateManaRider::TriggeredManaChoice {
            scope: ManaRiderScope::Any,
            output: TriggeredManaOutput::ProducedType { amount: 1 },
            subtypes_any: vec![
                "forest".to_string(),
                "mountain".to_string(),
                "plains".to_string(),
            ],
            basic_only: true,
        };
        assert!(rider.validate().is_ok());
        assert!(rider.requires_v6());
        assert_eq!(rider.total_output().unwrap(), 1);
        assert!(rider.matches_subject(&[CardType::Land], &["Forest".to_string()], false, true));
        assert!(!rider.matches_subject(&[CardType::Land], &["Forest".to_string()], false, false));
        assert!(!rider.matches_subject(&[CardType::Land], &["Island".to_string()], false, true));

        let encoded = serde_json::to_string(&rider).expect("serialize triggered mana choice");
        let decoded: ImmediateManaRider =
            serde_json::from_str(&encoded).expect("deserialize triggered mana choice");
        assert_eq!(decoded, rider);

        let any_color = ImmediateManaRider::TriggeredManaChoice {
            scope: ManaRiderScope::Attached,
            output: TriggeredManaOutput::AnyColor { amount: 2 },
            subtypes_any: Vec::new(),
            basic_only: false,
        };
        assert!(any_color.validate().is_ok());
        assert!(any_color.is_multi_mana());
        assert!(any_color.matches_subject(
            &[CardType::Land],
            &["Island".to_string()],
            false,
            false
        ));

        let zero_amount = ImmediateManaRider::TriggeredManaChoice {
            scope: ManaRiderScope::Controller,
            output: TriggeredManaOutput::ProducedType { amount: 0 },
            subtypes_any: Vec::new(),
            basic_only: false,
        };
        assert!(zero_amount.validate().is_err());

        let bad_subtype = ImmediateManaRider::TriggeredManaChoice {
            scope: ManaRiderScope::Any,
            output: TriggeredManaOutput::ProducedType { amount: 1 },
            subtypes_any: vec!["urzas".to_string()],
            basic_only: false,
        };
        assert!(bad_subtype.validate().is_err());
    }

    #[test]
    fn triggered_mana_output_fixed_bundle_serde_validation_and_totals() {
        let crypt_ghast = ImmediateManaRider::TriggeredManaChoice {
            scope: ManaRiderScope::Controller,
            output: TriggeredManaOutput::FixedBundle {
                bundle: [0, 0, 1, 0, 0, 0],
            },
            subtypes_any: vec!["swamp".to_string()],
            basic_only: false,
        };
        assert!(crypt_ghast.validate().is_ok());
        assert!(crypt_ghast.requires_v6());
        assert!(!crypt_ghast.produces_colorless());
        assert!(!crypt_ghast.is_multi_mana());
        assert_eq!(crypt_ghast.total_output().unwrap(), 1);
        assert!(crypt_ghast.matches_subject(
            &[CardType::Land],
            &["Swamp".to_string()],
            false,
            false
        ));
        assert!(!crypt_ghast.matches_subject(
            &[CardType::Land],
            &["Forest".to_string()],
            false,
            true
        ));

        let encoded = serde_json::to_string(&crypt_ghast).expect("serialize fixed bundle choice");
        let decoded: ImmediateManaRider =
            serde_json::from_str(&encoded).expect("deserialize fixed bundle choice");
        assert_eq!(decoded, crypt_ghast);

        let colorless_multi = ImmediateManaRider::TriggeredManaChoice {
            scope: ManaRiderScope::Any,
            output: TriggeredManaOutput::FixedBundle {
                bundle: [0, 0, 0, 0, 1, 1],
            },
            subtypes_any: Vec::new(),
            basic_only: true,
        };
        assert!(colorless_multi.validate().is_ok());
        assert!(colorless_multi.produces_colorless());
        assert!(colorless_multi.is_multi_mana());
        assert_eq!(colorless_multi.total_output().unwrap(), 2);

        let zero_bundle = ImmediateManaRider::TriggeredManaChoice {
            scope: ManaRiderScope::Controller,
            output: TriggeredManaOutput::FixedBundle { bundle: [0; 6] },
            subtypes_any: Vec::new(),
            basic_only: false,
        };
        assert!(zero_bundle.validate().is_err());

        let overflow_bundle = ImmediateManaRider::TriggeredManaChoice {
            scope: ManaRiderScope::Controller,
            output: TriggeredManaOutput::FixedBundle {
                bundle: [u32::MAX, 1, 0, 0, 0, 0],
            },
            subtypes_any: Vec::new(),
            basic_only: false,
        };
        assert!(overflow_bundle.validate().is_err());
    }

    #[test]
    fn triggered_mana_output_chosen_color_serde_and_validation() {
        let caged_sun = ImmediateManaRider::TriggeredManaChoice {
            scope: ManaRiderScope::Controller,
            output: TriggeredManaOutput::ChosenColor { amount: 1 },
            subtypes_any: Vec::new(),
            basic_only: false,
        };
        assert!(caged_sun.validate().is_ok());
        assert!(caged_sun.requires_v6());
        assert!(!caged_sun.produces_colorless());
        assert!(!caged_sun.is_multi_mana());
        assert_eq!(caged_sun.total_output().unwrap(), 1);
        assert!(caged_sun.matches_subject(
            &[CardType::Land],
            &["Island".to_string()],
            false,
            false
        ));

        let encoded = serde_json::to_string(&caged_sun).expect("serialize chosen color choice");
        let decoded: ImmediateManaRider =
            serde_json::from_str(&encoded).expect("deserialize chosen color choice");
        assert_eq!(decoded, caged_sun);

        let gauntlet_of_power = ImmediateManaRider::TriggeredManaChoice {
            scope: ManaRiderScope::Any,
            output: TriggeredManaOutput::ChosenColor { amount: 1 },
            subtypes_any: Vec::new(),
            basic_only: true,
        };
        assert!(gauntlet_of_power.validate().is_ok());
        assert!(gauntlet_of_power.matches_subject(
            &[CardType::Land],
            &["Mountain".to_string()],
            false,
            true
        ));
        assert!(!gauntlet_of_power.matches_subject(
            &[CardType::Land],
            &["Mountain".to_string()],
            false,
            false
        ));

        let zero_chosen = ImmediateManaRider::TriggeredManaChoice {
            scope: ManaRiderScope::Controller,
            output: TriggeredManaOutput::ChosenColor { amount: 0 },
            subtypes_any: Vec::new(),
            basic_only: false,
        };
        assert!(zero_chosen.validate().is_err());
    }
}
