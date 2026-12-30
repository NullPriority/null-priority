//! Original variant geometry and the exact supplemental registration selected at setup.

use super::ArtifactError;
use crate::game::state::{GameFormat, SeatId};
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

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct FormatSetup {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub multiplayer: Option<MultiplayerSetup>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub supplement: Option<SupplementSetup>,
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
            None if base == GameFormat::Commander => "commander",
            None => "ordinary",
        }
    }

    pub fn validate(&self, base: GameFormat, seats: &[SeatId]) -> Result<(), ArtifactError> {
        let invalid = |reason| ArtifactError::new(reason);
        if self.multiplayer.is_none() && self.supplement.is_none() {
            return Err(invalid("empty explicit format setup"));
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

fn same_seats(seats: impl IntoIterator<Item = SeatId>, expected: &[SeatId]) -> bool {
    let seats: Vec<_> = seats.into_iter().collect();
    seats.len() == expected.len()
        && seats.iter().copied().collect::<BTreeSet<_>>() == expected.iter().copied().collect()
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
            || self.teams.iter().any(|name| {
                name.is_empty() || name.trim() != name || name.contains(char::is_control)
            })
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
                    || self
                        .teams
                        .iter()
                        .enumerate()
                        .filter(|(index, team)| {
                            *team != &self.teams[(index + self.teams.len() - 1) % self.teams.len()]
                        })
                        .count()
                        != sides.len()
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
        let width = self
            .teams
            .iter()
            .filter(|team| **team == self.teams[0])
            .count();
        if width < 3
            || width % 2 == 0
            || self.teams.len() != sides.len() * width
            || sides
                .iter()
                .any(|side| self.teams.iter().filter(|team| *team == *side).count() != width)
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
