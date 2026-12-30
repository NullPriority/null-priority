use std::collections::BTreeSet;

use serde::{Deserialize, Serialize};

use super::definition;
use super::predicates::{MatchContext, PredicateFacts};
use super::quantities::{base_values, public_condition_holds, quantity_stat_deltas};
use crate::game::artifacts::continuous::{QualifiedContinuousModifier, RecipientBinding};
use crate::game::artifacts::protection::ProtectionQuality;
use crate::game::artifacts::{
    AbilityKind, CardDefinition, CardType, Catalog, ContinuousModifier, Keyword,
};
use crate::game::attachments::current_object_attachment;
use crate::game::combat::declaration_rules::DeclarationRestriction;
use crate::game::state::{Card, ObjectRef, State, Zone};
use crate::game::wire::{Error, ErrorCode};
use crate::stat_operations::{self, Stats};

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
    pub fn is_valid(&self) -> bool {
        !self.is_empty()
            && self
                .keywords
                .iter()
                .enumerate()
                .all(|(index, keyword)| !self.keywords[..index].contains(keyword))
    }

    pub(crate) fn is_empty(&self) -> bool {
        !self.changes_stats() && self.keywords.is_empty()
    }

    pub(crate) fn requires_v4(&self) -> bool {
        self.keywords.contains(&Keyword::Shroud)
    }

    fn changes_stats(&self) -> bool {
        self.power != 0 || self.toughness != 0
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Duration {
    UntilEndOfTurn,
}

/// A resolution-created modifier retains its exact recipient (CR 611.2c).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TimedModifier {
    pub(super) target: ObjectRef,
    pub(super) duration: Duration,
    pub(super) applied_turn: u64,
    pub(super) modifier: Modifier,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(super) declaration_rule: Option<DeclarationRestriction>,
}

#[derive(Clone, Copy)]
enum StaticEffect<'a> {
    Fixed(&'a ContinuousModifier),
    Qualified(&'a QualifiedContinuousModifier),
}

impl<'a> StaticEffect<'a> {
    fn base(self) -> &'a ContinuousModifier {
        match self {
            Self::Fixed(value) => value,
            Self::Qualified(value) => &value.base,
        }
    }
}

pub(super) struct StaticSources<'a> {
    catalog: &'a Catalog,
    sources: Vec<(&'a Card, StaticEffect<'a>)>,
}

impl<'a> StaticSources<'a> {
    pub(super) fn collect(state: &'a State, catalog: &'a Catalog) -> Result<Self, Error> {
        let mut sources = Vec::new();
        for source in state
            .battlefield()
            .filter(|source| !source.phased_out && !source.face_down)
        {
            sources.extend(
                definition(catalog, source)?
                    .abilities
                    .iter()
                    .filter_map(|ability| {
                        let effect = match &ability.kind {
                            AbilityKind::Continuous { modifier } => StaticEffect::Fixed(modifier),
                            AbilityKind::QualifiedContinuous { modifier } => {
                                StaticEffect::Qualified(modifier)
                            }
                            _ => return None,
                        };
                        Some((source, effect))
                    }),
            );
        }
        Ok(Self { catalog, sources })
    }
}

pub(super) struct ResultValues {
    pub(super) power: Option<i32>,
    pub(super) toughness: Option<i32>,
    pub(super) keywords: Vec<Keyword>,
    pub(super) protection: Vec<ProtectionQuality>,
    pub(super) declaration_rules: Vec<DeclarationRestriction>,
}

impl ResultValues {
    pub(super) fn printed(printed: &CardDefinition) -> Self {
        Self {
            power: printed.power,
            toughness: printed.toughness,
            keywords: printed.keywords.clone(),
            protection: Vec::new(),
            declaration_rules: Vec::new(),
        }
    }
}

struct AdditiveValues {
    stats: Stats,
    keywords: Vec<Keyword>,
    protection: Vec<ProtectionQuality>,
    declaration_rules: Vec<DeclarationRestriction>,
}

impl AdditiveValues {
    fn adjust_stats(&mut self, opcode: u8, power: i64, toughness: i64) -> Result<(), Error> {
        self.stats = stat_operations::apply([(opcode, power, toughness)], self.stats, true, None)
            .ok_or_else(stat_range_error)?;
        Ok(())
    }

    fn apply(&mut self, modifier: &Modifier, opcode: u8) -> Result<(), Error> {
        self.adjust_stats(
            opcode,
            i64::from(modifier.power),
            i64::from(modifier.toughness),
        )?;
        for keyword in &modifier.keywords {
            if !self.keywords.contains(keyword) {
                self.keywords.push(*keyword);
            }
        }
        Ok(())
    }

    fn apply_protection(&mut self, qualities: &[ProtectionQuality]) {
        for &quality in qualities {
            if !self.protection.contains(&quality) {
                self.protection.push(quality);
            }
        }
    }

    fn apply_declaration_rule(&mut self, rule: &DeclarationRestriction) {
        if !self.declaration_rules.contains(rule) {
            self.declaration_rules.push(rule.clone());
        }
    }

    fn finish(self) -> Result<ResultValues, Error> {
        let narrow = |value: Option<i64>| {
            value
                .map(i32::try_from)
                .transpose()
                .map_err(|_| stat_range_error())
        };
        Ok(ResultValues {
            power: narrow(self.stats.0)?,
            toughness: narrow(self.stats.1)?,
            keywords: self.keywords,
            protection: self.protection,
            declaration_rules: self.declaration_rules,
        })
    }
}

fn stat_range_error() -> Error {
    Error::new(
        ErrorCode::InvalidState,
        "effective creature stats exceed supported range",
    )
}

fn turn_duration_error() -> Error {
    Error::new(
        ErrorCode::InvalidState,
        "turn-limited characteristic modifier survived cleanup",
    )
}

fn binding_matches(
    state: &State,
    source: &Card,
    recipient: &Card,
    binding: &RecipientBinding,
) -> Result<bool, Error> {
    Ok(match binding {
        RecipientBinding::Battlefield { .. }
        | RecipientBinding::BattlefieldOfChosenColor { .. } => true,
        RecipientBinding::AttachedObject { .. } => {
            current_object_attachment(state, source.reference())?
                .is_some_and(|link| link.recipient == recipient.reference())
        }
        RecipientBinding::SourceObject { .. } => source.reference() == recipient.reference(),
    })
}

/// Earlier facts establish membership, and layer 7a precedes additive stats.
pub(super) fn current_values(
    state: &State,
    card: &Card,
    printed: &CardDefinition,
    sources: &StaticSources<'_>,
) -> Result<ResultValues, Error> {
    let base = base_values(state, sources.catalog, card, printed, card.controller)?;
    let opcode = stat_operations::operation_code("modify_power_toughness")
        .ok_or_else(|| Error::new(ErrorCode::InvalidState, "missing layer-seven operation"))?;
    let mut values = AdditiveValues {
        stats: (base.power.map(i64::from), base.toughness.map(i64::from)),
        keywords: base.keywords,
        protection: base.protection,
        declaration_rules: base.declaration_rules,
    };
    let counter_delta = i64::from(*card.counters.get("+1/+1").unwrap_or(&0))
        - i64::from(*card.counters.get("-1/-1").unwrap_or(&0));
    if counter_delta != 0 {
        values.adjust_stats(opcode, counter_delta, counter_delta)?;
    }
    let earlier = PredicateFacts::before_modifiers(card, printed);
    for &(source, active) in &sources.sources {
        let effect = active.base();
        if !binding_matches(state, source, card, &effect.recipients)? {
            continue;
        }
        let predicate = effect.recipients.predicate();
        if predicate.needs_completed_facts() {
            return Err(Error::new(
                ErrorCode::UnsupportedCapability,
                "static modifier requires unavailable completed characteristic dependencies",
            ));
        }
        let context = MatchContext {
            controller: source.controller,
            source: Some(source.reference()),
        };
        if !earlier.matches(predicate, context) {
            continue;
        }
        if matches!(
            effect.recipients,
            RecipientBinding::BattlefieldOfChosenColor { .. }
        ) {
            let color = state.chosen_color(source.reference()).ok_or_else(|| {
                Error::new(
                    ErrorCode::InvalidState,
                    "live chosen-color modifier requires its entry designation",
                )
            })?;
            if !earlier.has_color(color) {
                continue;
            }
        }
        if let StaticEffect::Qualified(qualified) = active {
            if let Some(condition) = &qualified.condition
                && !public_condition_holds(
                    state,
                    sources.catalog,
                    condition,
                    context,
                    Some(card.reference()),
                )?
            {
                continue;
            }
            if let Some(quantity) = &qualified.quantity
                && let Some((power, toughness)) =
                    quantity_stat_deltas(state, sources.catalog, quantity, context)?
            {
                values.adjust_stats(opcode, i64::from(power), i64::from(toughness))?;
            }
            values.apply_protection(&qualified.protection);
            for rule in &qualified.declaration_rules {
                values.apply_declaration_rule(rule);
            }
        }
        values.apply(&effect.modifier, opcode)?;
    }
    for effect in &state.continuous_effects {
        if effect.target == card.reference() {
            if effect.applied_turn != state.turn_sequence() {
                return Err(turn_duration_error());
            }
            values.apply(&effect.modifier, opcode)?;
            if let Some(rule) = &effect.declaration_rule {
                values.apply_declaration_rule(rule);
            }
        }
    }
    values.finish()
}

pub fn add_until_end_of_turn(
    state: &mut State,
    catalog: &Catalog,
    target: ObjectRef,
    modifier: Modifier,
) -> Result<(), Error> {
    add_until_end_of_turn_set(state, catalog, &[target], modifier)
}

pub fn add_declaration_restriction_until_end_of_turn(
    state: &mut State,
    catalog: &Catalog,
    target: ObjectRef,
    rule: DeclarationRestriction,
) -> Result<(), Error> {
    rule.validate(catalog.schema_version())?;
    let recipient = temporary_recipient(state, target)?;
    if !definition(catalog, recipient)?.has_type(CardType::Creature) {
        return Err(Error::new(
            ErrorCode::IllegalAction,
            "temporary declaration restriction requires a creature",
        ));
    }
    let applied_turn = state.turn_sequence();
    state.continuous_effects.push(TimedModifier {
        target,
        duration: Duration::UntilEndOfTurn,
        applied_turn,
        modifier: Modifier {
            power: 0,
            toughness: 0,
            keywords: Vec::new(),
        },
        declaration_rule: Some(rule),
    });
    Ok(())
}

fn temporary_recipient(state: &State, target: ObjectRef) -> Result<&Card, Error> {
    state
        .card(target.id)
        .filter(|card| {
            card.reference() == target
                && card.zone == Zone::Battlefield
                && !card.phased_out
                && !card.face_down
        })
        .ok_or_else(|| {
            Error::new(
                ErrorCode::IllegalAction,
                "temporary modifier needs a current battlefield incarnation",
            )
        })
}

/// Install a checked, already-selected group as one journal change.
pub fn add_until_end_of_turn_set(
    state: &mut State,
    catalog: &Catalog,
    recipients: &[ObjectRef],
    modifier: Modifier,
) -> Result<(), Error> {
    #[cfg(feature = "native-profile")]
    let _profile = crate::game::profile::scope("layers.apply_temporary_set");
    if !modifier.is_valid() {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "invalid temporary characteristic modifier",
        ));
    }
    {
        let sources = StaticSources::collect(state, catalog)?;
        let mut seen = BTreeSet::new();
        for target in recipients {
            if !seen.insert(*target) {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "temporary modifier recipient repeated",
                ));
            }
            let card = temporary_recipient(state, *target)?;
            let printed = definition(catalog, card)?;
            if modifier.changes_stats() {
                if !printed.has_type(CardType::Creature) {
                    return Err(Error::new(
                        ErrorCode::IllegalAction,
                        "temporary P/T modifier requires a creature",
                    ));
                }
                let current = current_values(state, card, printed, &sources)?;
                current
                    .power
                    .and_then(|power| power.checked_add(modifier.power))
                    .ok_or_else(stat_range_error)?;
                current
                    .toughness
                    .and_then(|toughness| toughness.checked_add(modifier.toughness))
                    .ok_or_else(stat_range_error)?;
            }
        }
    }
    let applied_turn = state.turn_sequence();
    state
        .continuous_effects
        .extend(recipients.iter().map(|&target| TimedModifier {
            target,
            duration: Duration::UntilEndOfTurn,
            applied_turn,
            modifier: modifier.clone(),
            declaration_rule: None,
        }));
    Ok(())
}

/// Remove locked entries whose incarnation left play after its LKI was captured.
pub fn prune_stale_modifiers(state: &mut State) -> usize {
    let mut journal = std::mem::take(&mut state.continuous_effects);
    let initial = journal.len();
    journal.retain(|effect| {
        state
            .card(effect.target.id)
            .is_some_and(|card| card.reference() == effect.target && card.zone == Zone::Battlefield)
    });
    let pruned = initial - journal.len();
    state.continuous_effects = journal;
    pruned
}

/// Invoke at the scheduler's CR 514.2 cleanup mutation boundary.
pub fn expire_end_of_turn(state: &mut State) {
    state
        .continuous_effects
        .retain(|effect| !matches!(effect.duration, Duration::UntilEndOfTurn));
}

pub fn validate_journal(state: &State, catalog: &Catalog) -> Result<(), Error> {
    for effect in &state.continuous_effects {
        if effect.applied_turn != state.turn_sequence() {
            return Err(turn_duration_error());
        }
        let valid = match &effect.declaration_rule {
            Some(rule) => {
                effect.modifier.is_empty() && rule.validate(catalog.schema_version()).is_ok()
            }
            None => effect.modifier.is_valid(),
        };
        if !valid || !state.recognized_incarnation(effect.target) {
            return Err(Error::new(
                ErrorCode::InvalidState,
                "malformed continuous modifier or unknown object incarnation",
            ));
        }
    }
    Ok(())
}
