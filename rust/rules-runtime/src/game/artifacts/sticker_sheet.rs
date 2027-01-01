//! CR 123.2 supplemental objects exported by source projection.
//!
//! This metadata preserves printed slots without granting executable abilities,
//! creating game objects, or declaring a sheet eligible for match registration.

use super::ArtifactError;
use ring::digest::{SHA256, digest};
use serde::{Deserialize, Serialize};
use std::num::NonZeroU8;

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct StickerSheet {
    pub oracle_text_sha256: String,
    pub ability_slots: [PrintedAbilitySlot; 2],
    pub power_toughness_slots: [PrintedPowerToughnessSlot; 2],
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedAbilitySlot {
    pub tickets: NonZeroU8,
    pub rules_text: String,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PrintedPowerToughnessSlot {
    pub tickets: NonZeroU8,
    pub power: u16,
    pub toughness: u16,
}

impl StickerSheet {
    pub fn from_printed(text: &str, expected_sha256: &str) -> Result<Self, ArtifactError> {
        let actual_sha256: String = digest(&SHA256, text.as_bytes())
            .as_ref()
            .iter()
            .map(|byte| format!("{byte:02x}"))
            .collect();
        if expected_sha256 != actual_sha256 {
            return Err(ArtifactError::new(
                "sticker sheet printed text hash changed",
            ));
        }
        let mut lines = text.lines();
        let first_ability = ability_slot(lines.next())?;
        let second_ability = ability_slot(lines.next())?;
        let first_stats = stats_slot(lines.next())?;
        let second_stats = stats_slot(lines.next())?;
        if lines.next().is_some() {
            return Err(ArtifactError::new("unexpected fifth sticker sheet slot"));
        }
        Ok(Self {
            oracle_text_sha256: actual_sha256,
            ability_slots: [first_ability, second_ability],
            power_toughness_slots: [first_stats, second_stats],
        })
    }
}

fn ticket_slot(line: Option<&str>) -> Result<(NonZeroU8, &str), ArtifactError> {
    let (price, body) = line
        .and_then(|line| line.split_once(" — "))
        .ok_or_else(|| ArtifactError::new("missing sticker ticket slot or separator"))?;
    let mut symbols = price.as_bytes().chunks_exact(4);
    let count = symbols.len();
    if symbols.any(|symbol| symbol != b"{TK}") || !symbols.remainder().is_empty() {
        return Err(ArtifactError::new("invalid sticker ticket price"));
    }
    let tickets = u8::try_from(count)
        .ok()
        .and_then(NonZeroU8::new)
        .ok_or_else(|| ArtifactError::new("sticker ticket price is out of range"))?;
    if body.is_empty() || body.trim() != body {
        return Err(ArtifactError::new(
            "missing or noncanonical sticker slot body",
        ));
    }
    Ok((tickets, body))
}

fn stats_components(body: &str) -> Option<(&str, &str)> {
    let (power, toughness) = body.split_once('/')?;
    let values = [power, toughness];
    if values
        .iter()
        .any(|value| value.is_empty() || !value.bytes().all(|byte| byte.is_ascii_digit()))
    {
        return None;
    }
    Some((power, toughness))
}

fn ability_slot(line: Option<&str>) -> Result<PrintedAbilitySlot, ArtifactError> {
    let (tickets, body) = ticket_slot(line)?;
    if stats_components(body).is_some() {
        return Err(ArtifactError::new("expected an ability sticker slot"));
    }
    Ok(PrintedAbilitySlot {
        tickets,
        rules_text: body.into(),
    })
}

fn stats_slot(line: Option<&str>) -> Result<PrintedPowerToughnessSlot, ArtifactError> {
    let (tickets, body) = ticket_slot(line)?;
    let (power, toughness) = stats_components(body)
        .ok_or_else(|| ArtifactError::new("expected a power/toughness sticker slot"))?;
    Ok(PrintedPowerToughnessSlot {
        tickets,
        power: power
            .parse()
            .map_err(|_| ArtifactError::new("invalid sticker power"))?,
        toughness: toughness
            .parse()
            .map_err(|_| ArtifactError::new("invalid sticker toughness"))?,
    })
}
