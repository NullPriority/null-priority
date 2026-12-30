use std::cell::OnceCell;

use serde::{Deserialize, Serialize};

use super::modifiers;
use super::quantities::base_values;
use super::{EffectiveCreature, definition};
use crate::game::artifacts::protection::ProtectionQuality;
use crate::game::artifacts::{CardDefinition, CardType, Catalog, Keyword, ManaColor};
use crate::game::combat::declaration_rules::DeclarationRestriction;
use crate::game::state::{Card, ObjectRef, SeatId, State, Zone};
use crate::game::wire::{Error, ErrorCode};

/// Trusted projected card facts. Event owners freeze this value at occurrence.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CharacteristicFacts {
    pub reference: ObjectRef,
    pub zone: Zone,
    pub controller: SeatId,
    pub name: String,
    pub types: Vec<CardType>,
    pub subtypes: Vec<String>,
    pub legendary: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub snow: bool,
    pub colors: Vec<ManaColor>,
    pub power: Option<i32>,
    pub toughness: Option<i32>,
    pub keywords: Vec<Keyword>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub protection: Vec<ProtectionQuality>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub declaration_rules: Vec<DeclarationRestriction>,
}

impl CharacteristicFacts {
    pub fn has_type(&self, card_type: CardType) -> bool {
        self.types.contains(&card_type)
    }

    pub fn has_keyword(&self, keyword: Keyword) -> bool {
        self.keywords.contains(&keyword)
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct CastingSubject {
    pub source: ObjectRef,
    pub actor: SeatId,
    pub origin: Zone,
}

pub(super) fn available_card(state: &State, reference: ObjectRef) -> Result<Option<&Card>, Error> {
    let card = state.card(reference.id).filter(|card| {
        card.reference() == reference && card.zone != Zone::Outside && !card.phased_out
    });
    if card.is_some_and(|card| card.face_down) {
        return Err(Error::new(
            ErrorCode::UnsupportedCapability,
            "face-down characteristics are outside the admitted layer model",
        ));
    }
    Ok(card)
}

fn assemble_characteristics(
    card: &Card,
    printed: &CardDefinition,
    zone: Zone,
    controller: SeatId,
    values: modifiers::ResultValues,
) -> CharacteristicFacts {
    CharacteristicFacts {
        reference: card.reference(),
        zone,
        controller,
        name: printed.name.clone(),
        types: printed.card_types.clone(),
        subtypes: printed.subtypes.clone(),
        legendary: printed.legendary,
        snow: printed.snow,
        colors: printed.colors.clone(),
        power: values.power,
        toughness: values.toughness,
        keywords: values.keywords,
        protection: values.protection,
        declaration_rules: values.declaration_rules,
    }
}

/// Printed mana symbols, with X equal to zero for this printed-card read.
pub fn printed_mana_value(definition: &CardDefinition) -> u32 {
    definition.mana_cost.map_or(0, |cost| {
        u32::from(cost.generic) + cost.colored.into_iter().map(u32::from).sum::<u32>()
    })
}

/// Reuse the static sources discovered during one immutable batch of rules reads.
pub(crate) struct CharacteristicRead<'a> {
    state: &'a State,
    catalog: &'a Catalog,
    sources: OnceCell<Result<modifiers::StaticSources<'a>, Error>>,
}

impl<'a> CharacteristicRead<'a> {
    pub(crate) fn new(state: &'a State, catalog: &'a Catalog) -> Self {
        Self {
            state,
            catalog,
            sources: OnceCell::new(),
        }
    }

    pub(crate) fn state(&self) -> &'a State {
        self.state
    }

    pub(crate) fn catalog(&self) -> &'a Catalog {
        self.catalog
    }

    /// Derive rules facts. The caller establishes scope before exposing them.
    pub(crate) fn current(&self, target: ObjectRef) -> Result<Option<CharacteristicFacts>, Error> {
        #[cfg(feature = "native-profile")]
        let _profile = crate::game::profile::scope("layers.current_characteristics");
        let Some(card) = available_card(self.state, target)? else {
            return Ok(None);
        };
        let printed = definition(self.catalog, card)?;
        let values = if card.zone == Zone::Battlefield {
            let sources = self.sources.get_or_init(|| {
                #[cfg(feature = "native-profile")]
                let _profile = crate::game::profile::scope("layers.static_sources");
                modifiers::StaticSources::collect(self.state, self.catalog)
            });
            modifiers::current_values(
                self.state,
                card,
                printed,
                sources.as_ref().map_err(Clone::clone)?,
            )?
        } else {
            let controller = if card.zone == Zone::Stack {
                card.controller
            } else {
                card.owner
            };
            base_values(self.state, self.catalog, card, printed, controller)?
        };
        Ok(Some(assemble_characteristics(
            card,
            printed,
            card.zone,
            card.controller,
            values,
        )))
    }
}

/// Derive a single authorized rules read without retaining a batch.
pub fn current_characteristics(
    state: &State,
    catalog: &Catalog,
    target: ObjectRef,
) -> Result<Option<CharacteristicFacts>, Error> {
    CharacteristicRead::new(state, catalog).current(target)
}

/// The admitted single-face spell placed prospectively on the stack for pricing.
/// The reference is still the exact original object for validating that proposal.
pub fn casting_characteristics(
    state: &State,
    catalog: &Catalog,
    subject: CastingSubject,
) -> Result<CharacteristicFacts, Error> {
    let invalid_cast = || {
        Error::new(
            ErrorCode::IllegalAction,
            "prospective spell has a stale source or actor",
        )
    };
    let card = available_card(state, subject.source)?
        .filter(|card| card.zone == subject.origin)
        .ok_or_else(invalid_cast)?;
    if matches!(
        subject.origin,
        Zone::Battlefield | Zone::Stack | Zone::Outside
    ) || !state
        .player(subject.actor)
        .is_ok_and(|player| player.in_game)
    {
        return Err(invalid_cast());
    }
    let printed = definition(catalog, card)?;
    if printed.has_type(CardType::Land) {
        return Err(Error::new(
            ErrorCode::IllegalAction,
            "a land is not a prospective spell",
        ));
    }
    Ok(assemble_characteristics(
        card,
        printed,
        Zone::Stack,
        subject.actor,
        base_values(state, catalog, card, printed, subject.actor)?,
    ))
}

/// Existing consumer fast path uses the same evaluation without cloning name or types.
pub fn effective_creature(
    state: &State,
    catalog: &Catalog,
    target: ObjectRef,
) -> Result<Option<EffectiveCreature>, Error> {
    let Some(card) = available_card(state, target)?.filter(|card| card.zone == Zone::Battlefield)
    else {
        return Ok(None);
    };
    let printed = definition(catalog, card)?;
    if !printed.has_type(CardType::Creature) {
        return Ok(None);
    }
    let sources = modifiers::StaticSources::collect(state, catalog)?;
    let values = modifiers::current_values(state, card, printed, &sources)?;
    let (Some(power), Some(toughness)) = (values.power, values.toughness) else {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "admitted creature needs fixed power and toughness",
        ));
    };
    Ok(Some(EffectiveCreature {
        power,
        toughness,
        keywords: values.keywords,
    }))
}
