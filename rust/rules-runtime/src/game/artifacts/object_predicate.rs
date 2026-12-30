//! One closed predicate over typed object facts, with no gameplay reads in the wire model.

use super::{CardType, Keyword, ManaColor, unique};
use crate::game::state::Zone;
use crate::game::wire::{Error, ErrorCode};
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ControllerRelation {
    #[default]
    Any,
    ContextController,
    Opponent,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum PowerBound {
    AtLeast(i32),
    AtMost(i32),
}

#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(default, deny_unknown_fields)]
pub struct ObjectPredicate {
    pub zones: Vec<Zone>,
    pub controller: ControllerRelation,
    pub types_all: Vec<CardType>,
    pub types_any: Vec<CardType>,
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub types_none: Vec<CardType>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub token: Option<bool>,
    pub subtypes_any: Vec<String>,
    pub colors_all: Vec<ManaColor>,
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub keywords_all: Vec<Keyword>,
    pub legendary: Option<bool>,
    pub power: Option<PowerBound>,
    pub exclude_source: bool,
}

impl ObjectPredicate {
    pub fn validate(&self) -> Result<(), Error> {
        let repeated_zone = self
            .zones
            .iter()
            .enumerate()
            .any(|(index, zone)| self.zones[..index].contains(zone));
        if self.zones.is_empty()
            || repeated_zone
            || !unique(&self.types_all)
            || !unique(&self.types_any)
            || !unique(&self.types_none)
            || self
                .types_none
                .iter()
                .any(|kind| self.types_all.contains(kind))
            || !unique(&self.subtypes_any)
            || !unique(&self.colors_all)
            || !unique(&self.keywords_all)
            || self.colors_all.contains(&ManaColor::Colorless)
            || self
                .subtypes_any
                .iter()
                .any(|name| name.is_empty() || name.trim() != name || name.to_lowercase() != *name)
        {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "Invalid zones, type, subtype or color in object predicate",
            ));
        }
        Ok(())
    }

    pub fn requires_v4(&self) -> bool {
        !self.types_none.is_empty()
    }

    pub fn requires_v5(&self) -> bool {
        self.token.is_some() || !self.keywords_all.is_empty()
    }

    pub fn needs_completed_facts(&self) -> bool {
        self.power.is_some() || !self.keywords_all.is_empty()
    }
}
