//! Current creature characteristics for admitted additive continuous effects.

use serde::{Deserialize, Serialize};

use super::artifacts::{CardDefinition, CardType, Catalog, Keyword};
use super::state::{Card, ObjectRef, State, Zone};
use super::wire::{Error, ErrorCode};
use crate::stat_operations::{self, Stats};

#[cfg(test)]
mod tests;

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum RecipientSelector {
    ControlledCreatures,
    OtherControlledCreatures,
    AllCreatures,
}

impl RecipientSelector {
    fn applies(self, source: &Card, recipient: &Card) -> bool {
        match self {
            Self::ControlledCreatures => source.controller == recipient.controller,
            Self::OtherControlledCreatures => {
                source.controller == recipient.controller
                    && source.reference() != recipient.reference()
            }
            Self::AllCreatures => true,
        }
    }
}

/// Layer 6 keyword grants and layer 7c stat modifiers with fixed operands.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Modifier {
    pub power: i32,
    pub toughness: i32,
    #[serde(default)]
    pub keywords: Vec<Keyword>,
}

impl Modifier {
    /// The supported keyword list denotes a set within one grant.
    pub fn is_valid(&self) -> bool {
        (self.power != 0 || self.toughness != 0 || !self.keywords.is_empty())
            && self
                .keywords
                .iter()
                .enumerate()
                .all(|(index, keyword)| !self.keywords[..index].contains(keyword))
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct StaticModifier {
    pub selector: RecipientSelector,
    pub modifier: Modifier,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Duration {
    UntilEndOfTurn,
}

/// The target is fixed during resolution (CR 611.2c).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TimedModifier {
    target: ObjectRef,
    duration: Duration,
    applied_turn: u64,
    modifier: Modifier,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct EffectiveCreature {
    pub power: i32,
    pub toughness: i32,
    pub keywords: Vec<Keyword>,
}

impl EffectiveCreature {
    pub fn has_keyword(&self, keyword: Keyword) -> bool {
        self.keywords.contains(&keyword)
    }
}

struct CreatureEvaluation {
    stats: Stats,
    keywords: Vec<Keyword>,
    delta_opcode: u8,
}

impl CreatureEvaluation {
    fn new(definition: &CardDefinition) -> Result<Self, Error> {
        let (Some(power), Some(toughness)) = (definition.power, definition.toughness) else {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "admitted creature needs fixed power and toughness",
            ));
        };
        let delta_opcode = stat_operations::operation_code("modify_power_toughness")
            .ok_or_else(|| Error::new(ErrorCode::InvalidState, "missing layer-seven operation"))?;
        Ok(Self {
            stats: (Some(i64::from(power)), Some(i64::from(toughness))),
            keywords: definition.keywords.clone(),
            delta_opcode,
        })
    }

    fn adjust_stats(&mut self, power: i64, toughness: i64) -> Result<(), Error> {
        self.stats = stat_operations::apply(
            [(self.delta_opcode, power, toughness)],
            self.stats,
            true,
            None,
        )
        .ok_or_else(stat_range_error)?;
        Ok(())
    }

    fn apply(&mut self, modifier: &Modifier) -> Result<(), Error> {
        self.adjust_stats(i64::from(modifier.power), i64::from(modifier.toughness))?;
        for keyword in &modifier.keywords {
            if !self.keywords.contains(keyword) {
                self.keywords.push(*keyword);
            }
        }
        Ok(())
    }

    fn finish(self) -> Result<EffectiveCreature, Error> {
        let into_i32 = |value: Option<i64>| {
            value
                .and_then(|value| i32::try_from(value).ok())
                .ok_or_else(stat_range_error)
        };
        Ok(EffectiveCreature {
            power: into_i32(self.stats.0)?,
            toughness: into_i32(self.stats.1)?,
            keywords: self.keywords,
        })
    }
}

fn stat_range_error() -> Error {
    Error::new(
        ErrorCode::InvalidState,
        "effective creature stats exceed supported range",
    )
}

fn definition<'a>(catalog: &'a Catalog, card: &Card) -> Result<&'a CardDefinition, Error> {
    catalog.card(&card.definition).ok_or_else(|| {
        Error::new(
            ErrorCode::InvalidState,
            format!(
                "live object has an unknown card definition: {}",
                card.definition
            ),
        )
    })
}

pub fn effective_creature(
    state: &State,
    catalog: &Catalog,
    target: ObjectRef,
) -> Result<Option<EffectiveCreature>, Error> {
    let Some(card) = state.card(target.id).filter(|card| {
        card.reference() == target && card.zone == Zone::Battlefield && !card.phased_out
    }) else {
        return Ok(None);
    };
    if card.face_down {
        return Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "face-down characteristics are outside the admitted layer model",
        ));
    }
    let printed = definition(catalog, card)?;
    if !printed.has_type(CardType::Creature) {
        return Ok(None);
    }
    let mut result = CreatureEvaluation::new(printed)?;
    let counter_delta = i64::from(*card.counters.get("+1/+1").unwrap_or(&0))
        - i64::from(*card.counters.get("-1/-1").unwrap_or(&0));
    result.adjust_stats(counter_delta, counter_delta)?;

    // Additive grants commute. Traversal still has stable order for keywords.
    for source in state
        .battlefield()
        .filter(|source| !source.phased_out && !source.face_down)
    {
        for effect in &definition(catalog, source)?.static_modifiers {
            if effect.selector.applies(source, card) {
                result.apply(&effect.modifier)?;
            }
        }
    }
    for effect in &state.continuous_effects {
        if effect.target == target {
            if effect.applied_turn != state.turn_sequence() {
                return Err(Error::new(
                    ErrorCode::InvalidState,
                    "turn-limited characteristic modifier survived cleanup",
                ));
            }
            result.apply(&effect.modifier)?;
        }
    }
    result.finish().map(Some)
}

/// Apply only after the spell/ability owner has revalidated targeting.
pub fn add_until_end_of_turn(
    state: &mut State,
    catalog: &Catalog,
    target: ObjectRef,
    modifier: Modifier,
) -> Result<(), Error> {
    if !modifier.is_valid() {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "invalid targeted characteristic modifier",
        ));
    }
    let current = effective_creature(state, catalog, target)?.ok_or_else(|| {
        Error::new(
            ErrorCode::IllegalAction,
            "temporary modifier needs the current battlefield creature incarnation",
        )
    })?;
    current
        .power
        .checked_add(modifier.power)
        .ok_or_else(stat_range_error)?;
    current
        .toughness
        .checked_add(modifier.toughness)
        .ok_or_else(stat_range_error)?;
    let applied_turn = state.turn_sequence();
    state.continuous_effects.push(TimedModifier {
        target,
        duration: Duration::UntilEndOfTurn,
        applied_turn,
        modifier,
    });
    Ok(())
}

/// Invoke at the scheduler's CR 514.2 cleanup mutation boundary.
pub fn expire_end_of_turn(state: &mut State) {
    state
        .continuous_effects
        .retain(|effect| !matches!(effect.duration, Duration::UntilEndOfTurn));
}

/// Reject malformed journal data during checked state admission and restore.
pub fn validate_journal(state: &State) -> Result<(), Error> {
    for effect in &state.continuous_effects {
        if effect.applied_turn != state.turn_sequence() {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "turn-limited characteristic modifier survived cleanup",
            ));
        }
        if !effect.modifier.is_valid() {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "malformed continuous modifier in the state journal",
            ));
        }
        // Closed snapshots retain tombstones. Old targets can legitimately
        // outlive the recipient's incarnation, but cannot name a future one.
        if state
            .card(effect.target.id)
            .is_none_or(|card| effect.target.incarnation > card.incarnation)
        {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "continuous modifier references an unknown object incarnation",
            ));
        }
    }
    Ok(())
}
