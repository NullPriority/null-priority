//! Original variant geometry and the exact supplemental registration selected at setup.

use np_program_targets::source_identity::is_trimmed_no_control;
use super::{ArtifactError, CommanderPairingKind};
use crate::vocabulary::GameFormat;
use np_game_types::identity::SeatId;
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum MultiplayerVariant {
    FreeForAll,
    GrandMelee,
    TeamVsTeam,
    Emperor,
    AlternatingTeams,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AttackDirection {
    Left,
    Right,
    Multiple,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct MultiplayerSetup {
    pub variant: MultiplayerVariant,
    pub seats: Vec<SeatId>,
    pub teams: Vec<String>,
    pub attack: AttackDirection,
    pub radius: Option<u32>,
    pub deploy: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub radii: Option<Vec<u32>>,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ArchenemyMode {
    Traditional,
    Commander,
    SupervillainRumble,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum SupplementSetup {
    TwoHeadedGiant {
        order: [[SeatId; 2]; 2],
    },
    Vanguard {
        registration_id: String,
    },
    Archenemy {
        mode: ArchenemyMode,
        archenemy: Option<SeatId>,
        registration_id: String,
    },
    Planechase {
        registration_id: String,
    },
}

/// Primary constructed/singleton deck variant selected at setup.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum DeckVariant {
    Traditional,
    #[default]
    Commander,
    Partner,
    Oathbreaker,
    Brawl,
}

impl DeckVariant {
    pub const fn wire_name(self) -> &'static str {
        match self {
            Self::Traditional => "traditional",
            Self::Commander => "commander",
            Self::Partner => "partner",
            Self::Oathbreaker => "oathbreaker",
            Self::Brawl => "brawl",
        }
    }

    pub const fn requires_singleton(self) -> bool {
        !matches!(self, Self::Traditional)
    }

    pub const fn expected_starting_life(self, seat_count: usize) -> i32 {
        match self {
            Self::Traditional | Self::Oathbreaker => 20,
            Self::Commander | Self::Partner => 40,
            Self::Brawl if seat_count <= 2 => 25,
            Self::Brawl => 30,
        }
    }
}

/// Optional Companion designation kept outside the main deck (CR 702.139).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CompanionSetup {
    pub card_id: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub registration_id: Option<String>,
}

impl CompanionSetup {
    fn validate(&self, reserved_ids: &BTreeSet<&str>) -> Result<(), ArtifactError> {
        require_non_empty_id(&self.card_id, "companion card_id")?;
        if let Some(reg_id) = &self.registration_id {
            require_non_empty_id(reg_id, "companion registration_id")?;
        }
        if reserved_ids.contains(self.card_id.as_str()) {
            return Err(ArtifactError::new(
                "companion cannot duplicate a commander or signature spell",
            ));
        }
        Ok(())
    }
}

/// Authored deck/variant ruleset metadata attached to `FormatSetup`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DeckVariantSetup {
    pub variant: DeckVariant,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub commanders: Vec<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub pairing: Option<CommanderPairingKind>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub signature_spell: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub companion: Option<CompanionSetup>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub main_deck_size: Option<usize>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub starting_life: Option<i32>,
}

impl DeckVariantSetup {
    pub fn validate(&self, base: GameFormat, seats: &[SeatId]) -> Result<(), ArtifactError> {
        let invalid = |reason: &'static str| ArtifactError::new(reason);
        let mut reserved = validate_unique_nonempty_ids(&self.commanders, "commander")?;
        if let Some(spell) = &self.signature_spell {
            require_non_empty_id(spell, "signature_spell")?;
            if !reserved.insert(spell.as_str()) {
                return Err(invalid("signature spell cannot duplicate a commander"));
            }
        }
        if let Some(companion) = &self.companion {
            companion.validate(&reserved)?;
        }

        let expected_life = self.variant.expected_starting_life(seats.len());
        if self
            .starting_life
            .is_some_and(|life| life != expected_life)
        {
            return Err(invalid("starting life disagrees with selected deck variant"));
        }

        let valid = match self.variant {
            DeckVariant::Traditional => {
                base != GameFormat::Commander
                    && self.commanders.is_empty()
                    && self.pairing.is_none()
                    && self.signature_spell.is_none()
                    && self.main_deck_size.is_none_or(|size| size >= 60)
            }
            DeckVariant::Commander => {
                base == GameFormat::Commander
                    && self.commanders.len() == 1
                    && self.pairing.is_none()
                    && self.signature_spell.is_none()
                    && self.main_deck_size.is_none_or(|size| size == 99)
            }
            DeckVariant::Partner => {
                base == GameFormat::Commander
                    && self.commanders.len() == 2
                    && self.pairing.is_some()
                    && self.signature_spell.is_none()
                    && self.main_deck_size.is_none_or(|size| size == 98)
            }
            DeckVariant::Oathbreaker => {
                base == GameFormat::Commander
                    && self.commanders.len() == 1
                    && self.pairing.is_none()
                    && self.signature_spell.is_some()
                    && self.main_deck_size.is_none_or(|size| size == 58)
            }
            DeckVariant::Brawl => {
                base == GameFormat::Commander
                    && self.commanders.len() == 1
                    && self.pairing.is_none()
                    && self.signature_spell.is_none()
                    && self.main_deck_size.is_none_or(|size| size == 59 || size == 99)
            }
        };
        if !valid {
            return Err(invalid(
                "deck variant commanders, pairing, signature spell, or size disagree with format",
            ));
        }
        Ok(())
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct FormatSetup {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub multiplayer: Option<MultiplayerSetup>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub supplement: Option<SupplementSetup>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub deck_variant: Option<DeckVariantSetup>,
}

impl FormatSetup {
    pub fn format_name(&self, base: GameFormat) -> &'static str {
        match &self.supplement {
            Some(SupplementSetup::TwoHeadedGiant { .. }) => "two_headed_giant",
            Some(SupplementSetup::Vanguard { .. }) => "vanguard",
            Some(SupplementSetup::Archenemy {
                mode: ArchenemyMode::Traditional,
                ..
            }) => "archenemy",
            Some(SupplementSetup::Archenemy {
                mode: ArchenemyMode::Commander,
                ..
            }) => "archenemy_commander",
            Some(SupplementSetup::Archenemy {
                mode: ArchenemyMode::SupervillainRumble,
                ..
            }) => "supervillain_rumble",
            Some(SupplementSetup::Planechase { .. }) => "planechase",
            None => self.deck_variant.as_ref().map_or_else(
                || {
                    if base == GameFormat::Commander {
                        "commander"
                    } else {
                        "ordinary"
                    }
                },
                |setup| setup.variant.wire_name(),
            ),
        }
    }

    pub fn validate(&self, base: GameFormat, seats: &[SeatId]) -> Result<(), ArtifactError> {
        let invalid = |reason: &str| ArtifactError::new(reason);
        if self.multiplayer.is_none() && self.supplement.is_none() && self.deck_variant.is_none() {
            return Err(invalid("empty explicit format setup"));
        }
        if let Some(deck_variant) = &self.deck_variant {
            deck_variant.validate(base, seats)?;
        }
        if let Some(multiplayer) = &self.multiplayer {
            multiplayer.validate(seats)?;
            if !matches!(
                self.supplement,
                None | Some(SupplementSetup::Planechase { .. })
            ) {
                return Err(invalid(
                    "ordered multiplayer options cannot replace a supplemental format's seats",
                ));
            }
        }
        match &self.supplement {
            Some(SupplementSetup::TwoHeadedGiant { order }) => {
                if base == GameFormat::Commander
                    || !same_seats(order.iter().flatten().copied(), seats)
                {
                    return Err(invalid(
                        "Giant requires exactly two ordered pairs of distinct ordinary seats",
                    ));
                }
            }
            Some(SupplementSetup::Archenemy {
                mode,
                archenemy,
                registration_id,
            }) => {
                let commander = *mode == ArchenemyMode::Commander;
                if commander != (base == GameFormat::Commander)
                    || registration_id.is_empty()
                    || match mode {
                        ArchenemyMode::SupervillainRumble => archenemy.is_some(),
                        _ => archenemy.is_none_or(|seat| !seats.contains(&seat)),
                    }
                {
                    return Err(invalid(
                        "Archenemy role, registration and base format disagree",
                    ));
                }
            }
            Some(
                SupplementSetup::Vanguard { registration_id }
                | SupplementSetup::Planechase { registration_id },
            ) => {
                if base == GameFormat::Commander || registration_id.is_empty() {
                    return Err(invalid(
                        "supplement requires its ordinary base and exact registration",
                    ));
                }
            }
            None => {}
        }
        Ok(())
    }
}

fn require_non_empty_id(value: &str, label: &str) -> Result<(), ArtifactError> {
    if !is_trimmed_no_control(value) {
        return Err(ArtifactError::new(format!("invalid {label} identifier")));
    }
    Ok(())
}

fn validate_unique_nonempty_ids<'a>(
    ids: &'a [String],
    label: &str,
) -> Result<BTreeSet<&'a str>, ArtifactError> {
    let mut seen = BTreeSet::new();
    for id in ids {
        require_non_empty_id(id, label)?;
        if !seen.insert(id.as_str()) {
            return Err(ArtifactError::new(format!("duplicate {label} identifier")));
        }
    }
    Ok(seen)
}

fn same_seats(seats: impl IntoIterator<Item = SeatId>, expected: &[SeatId]) -> bool {
    let seats: Vec<_> = seats.into_iter().collect();
    seats.len() == expected.len()
        && seats.iter().copied().collect::<BTreeSet<_>>() == expected.iter().copied().collect()
}

fn count_team_members(teams: &[String], target: &str) -> usize {
    teams.iter().filter(|team| team.as_str() == target).count()
}

fn count_team_transitions(teams: &[String]) -> usize {
    teams
        .iter()
        .enumerate()
        .filter(|(index, team)| *team != &teams[(index + teams.len() - 1) % teams.len()])
        .count()
}

impl MultiplayerSetup {
    pub fn team(&self, seat: SeatId) -> Option<&str> {
        let index = self.seats.iter().position(|candidate| *candidate == seat)?;
        self.teams.get(index).map(String::as_str)
    }

    pub fn range(&self, seat: SeatId) -> Option<u32> {
        let index = self.seats.iter().position(|candidate| *candidate == seat)?;
        self.radii
            .as_ref()
            .map(|radii| radii[index])
            .or(self.radius)
    }

    fn validate(&self, expected: &[SeatId]) -> Result<(), ArtifactError> {
        let invalid = || {
            ArtifactError::new(
                "multiplayer geometry differs from its registered roster or option constraints",
            )
        };
        let minimum = if self.variant == MultiplayerVariant::TeamVsTeam {
            2
        } else {
            3
        };
        if self.seats.len() < minimum
            || !same_seats(self.seats.iter().copied(), expected)
            || self
                .radii
                .as_ref()
                .is_some_and(|radii| radii.len() != self.seats.len())
            || self.teams.iter().any(|name| !is_trimmed_no_control(name))
        {
            return Err(invalid());
        }
        let sides = self.teams.iter().collect::<BTreeSet<_>>();
        if match self.variant {
            MultiplayerVariant::FreeForAll => !self.teams.is_empty() || self.deploy,
            MultiplayerVariant::GrandMelee => {
                !self.teams.is_empty()
                    || self.deploy
                    || self.radii.is_some()
                    || self.radius != Some(1)
                    || self.attack != AttackDirection::Left
            }
            MultiplayerVariant::AlternatingTeams => {
                sides.len() < 2
                    || self.teams.len() != expected.len()
                    || self.teams.len() % sides.len() != 0
                    || self
                        .teams
                        .iter()
                        .enumerate()
                        .any(|(index, team)| team != &self.teams[index % sides.len()])
                    || self.teams[..sides.len()]
                        .iter()
                        .collect::<BTreeSet<_>>()
                        .len()
                        != sides.len()
            }
            MultiplayerVariant::TeamVsTeam | MultiplayerVariant::Emperor => {
                sides.len() < 2
                    || self.teams.len() != expected.len()
                    || count_team_transitions(&self.teams) != sides.len()
                    || (self.variant == MultiplayerVariant::Emperor
                        && !self.is_exact_emperor(&sides))
            }
        } {
            return Err(invalid());
        }
        Ok(())
    }

    fn is_exact_emperor(&self, sides: &BTreeSet<&String>) -> bool {
        if self.attack != AttackDirection::Multiple || !self.deploy || self.radius.is_some() {
            return false;
        }
        let width = count_team_members(&self.teams, &self.teams[0]);
        if width < 3
            || width % 2 == 0
            || self.teams.len() != sides.len() * width
            || sides
                .iter()
                .any(|side| count_team_members(&self.teams, side) != width)
        {
            return false;
        }
        let count = self.teams.len();
        let centers: BTreeSet<_> = (0..count)
            .filter(|index| self.teams[*index] != self.teams[(index + count - 1) % count])
            .map(|start| (start + width / 2) % count)
            .collect();
        let distance = |left: usize, right: usize| {
            let gap = left.abs_diff(right);
            gap.min(count - gap) as u32
        };
        let Some(radii) = &self.radii else {
            return false;
        };
        radii.iter().enumerate().all(|(seat, radius)| {
            let mut generals = (0..count)
                .filter(|other| self.teams[*other] != self.teams[seat] && !centers.contains(other))
                .map(|other| distance(seat, other))
                .collect::<Vec<_>>();
            generals.sort_unstable();
            if centers.contains(&seat) {
                generals.get(1) == Some(radius)
                    && centers
                        .iter()
                        .all(|other| *other == seat || distance(seat, *other) > *radius)
            } else {
                generals.first() == Some(radius)
            }
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn seats(count: u16) -> Vec<SeatId> {
        (0..count).map(SeatId).collect()
    }

    fn setup_with_variant(variant: DeckVariantSetup) -> FormatSetup {
        FormatSetup {
            multiplayer: None,
            supplement: None,
            deck_variant: Some(variant),
        }
    }

    #[test]
    fn deck_variants_validate_traditional_commander_partner_oathbreaker_brawl_and_companion() {
        let traditional = setup_with_variant(DeckVariantSetup {
            variant: DeckVariant::Traditional,
            commanders: Vec::new(),
            pairing: None,
            signature_spell: None,
            companion: Some(CompanionSetup {
                card_id: "comp:lurrus".into(),
                registration_id: Some("reg:1".into()),
            }),
            main_deck_size: Some(60),
            starting_life: Some(20),
        });
        assert!(traditional.validate(GameFormat::Traditional, &seats(2)).is_ok());
        assert_eq!(traditional.format_name(GameFormat::Traditional), "traditional");
        assert!(traditional.validate(GameFormat::Commander, &seats(2)).is_err());

        let commander = setup_with_variant(DeckVariantSetup {
            variant: DeckVariant::Commander,
            commanders: vec!["cmd:a".into()],
            pairing: None,
            signature_spell: None,
            companion: None,
            main_deck_size: Some(99),
            starting_life: Some(40),
        });
        assert!(commander.validate(GameFormat::Commander, &seats(4)).is_ok());
        assert_eq!(commander.format_name(GameFormat::Commander), "commander");

        let partner = setup_with_variant(DeckVariantSetup {
            variant: DeckVariant::Partner,
            commanders: vec!["cmd:a".into(), "cmd:b".into()],
            pairing: Some(CommanderPairingKind::Partner),
            signature_spell: None,
            companion: None,
            main_deck_size: Some(98),
            starting_life: Some(40),
        });
        assert!(partner.validate(GameFormat::Commander, &seats(4)).is_ok());
        assert_eq!(partner.format_name(GameFormat::Commander), "partner");

        let missing_pairing = setup_with_variant(DeckVariantSetup {
            variant: DeckVariant::Partner,
            commanders: vec!["cmd:a".into(), "cmd:b".into()],
            pairing: None,
            signature_spell: None,
            companion: None,
            main_deck_size: Some(98),
            starting_life: Some(40),
        });
        assert!(missing_pairing.validate(GameFormat::Commander, &seats(4)).is_err());

        let oathbreaker = setup_with_variant(DeckVariantSetup {
            variant: DeckVariant::Oathbreaker,
            commanders: vec!["pw:a".into()],
            pairing: None,
            signature_spell: Some("spell:sig".into()),
            companion: Some(CompanionSetup {
                card_id: "comp:a".into(),
                registration_id: None,
            }),
            main_deck_size: Some(58),
            starting_life: Some(20),
        });
        assert!(oathbreaker.validate(GameFormat::Commander, &seats(4)).is_ok());
        assert_eq!(oathbreaker.format_name(GameFormat::Commander), "oathbreaker");

        // Companion duplicating signature spell is rejected.
        let bad_companion = setup_with_variant(DeckVariantSetup {
            variant: DeckVariant::Oathbreaker,
            commanders: vec!["pw:a".into()],
            pairing: None,
            signature_spell: Some("spell:sig".into()),
            companion: Some(CompanionSetup {
                card_id: "spell:sig".into(),
                registration_id: None,
            }),
            main_deck_size: Some(58),
            starting_life: Some(20),
        });
        assert!(bad_companion.validate(GameFormat::Commander, &seats(4)).is_err());

        let brawl_duel = setup_with_variant(DeckVariantSetup {
            variant: DeckVariant::Brawl,
            commanders: vec!["cmd:a".into()],
            pairing: None,
            signature_spell: None,
            companion: None,
            main_deck_size: Some(59),
            starting_life: Some(25),
        });
        assert!(brawl_duel.validate(GameFormat::Commander, &seats(2)).is_ok());
        assert!(brawl_duel.validate(GameFormat::Commander, &seats(4)).is_err());

        let brawl_multi = setup_with_variant(DeckVariantSetup {
            variant: DeckVariant::Brawl,
            commanders: vec!["cmd:a".into()],
            pairing: None,
            signature_spell: None,
            companion: None,
            main_deck_size: Some(99),
            starting_life: Some(30),
        });
        assert!(brawl_multi.validate(GameFormat::Commander, &seats(4)).is_ok());
    }

    #[test]
    fn format_setup_serde_remains_backwards_compatible() {
        let legacy: FormatSetup = serde_json::from_str(
            r#"{"supplement":{"kind":"two_headed_giant","order":[[0,1],[2,3]]}}"#,
        )
        .unwrap();
        assert!(legacy.deck_variant.is_none());
        assert!(legacy.validate(GameFormat::Traditional, &seats(4)).is_ok());
        assert_eq!(legacy.format_name(GameFormat::Traditional), "two_headed_giant");
        assert!(
            FormatSetup {
                multiplayer: None,
                supplement: None,
                deck_variant: None,
            }
            .validate(GameFormat::Commander, &seats(4))
            .is_err()
        );
    }

    #[test]
    fn emperor_multiplayer_geometry_validates_exact_radii() {
        let setup = MultiplayerSetup {
            variant: MultiplayerVariant::Emperor,
            seats: seats(6),
            teams: vec![
                "A".into(),
                "A".into(),
                "A".into(),
                "B".into(),
                "B".into(),
                "B".into(),
            ],
            attack: AttackDirection::Multiple,
            radius: None,
            deploy: true,
            radii: Some(vec![1, 2, 1, 1, 2, 1]),
        };
        assert!(setup.validate(&seats(6)).is_ok());
        assert_eq!(setup.team(SeatId(1)), Some("A"));
        assert_eq!(setup.range(SeatId(1)), Some(2));
    }
}
