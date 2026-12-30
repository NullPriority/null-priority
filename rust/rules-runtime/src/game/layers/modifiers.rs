use std::collections::BTreeSet;

use serde::{Deserialize, Serialize};

use super::definition;
use super::facts::CharacteristicRead;
use super::soulbond::live_soulbond_partner;
use super::forms::{EarlyFacts, early_facts};
use super::keyword_order::{KeywordEdit, StampedKeywordEdit, apply_keyword_edits, grant_keywords};
use super::predicates::{MatchContext, PredicateFacts};
use super::quantities::{base_values, public_condition_holds, quantity_stat_deltas};
use crate::game::artifacts::continuous::{EquipGrant, QualifiedContinuousModifier, RecipientBinding};
use crate::game::artifacts::protection::ProtectionQuality;
use crate::game::artifacts::{
    AbilityKind, CardDefinition, CardType, Catalog, ContinuousModifier, CounterKind, Keyword, ManaColor,
};
use crate::game::attachments::current_object_attachment;
use crate::game::combat::{BandQuality, declaration_rules::DeclarationRestriction};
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

    pub(crate) fn requires_v6(&self) -> bool {
        self.keywords.iter().copied().any(Keyword::requires_v6)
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
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub(super) keyword_timestamp: Option<u64>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub(super) keyword_loss: Vec<Keyword>,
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
    band_grants: Vec<(&'a Card, &'a RecipientBinding, &'a BandQuality)>,
    pub(super) equipment_grants: Vec<(&'a Card, &'a CardDefinition, &'a EquipGrant)>,
}

impl<'a> StaticSources<'a> {
    pub(super) fn collect(state: &'a State, catalog: &'a Catalog) -> Result<Self, Error> {
        let mut sources = Vec::new();
        let mut equipment_grants = Vec::new();
        let mut band_grants = Vec::new();
        for source in state
            .battlefield()
            .filter(|source| !source.phased_out && !source.face_down)
        {
            if catalog.schema_version() >= 6
                && !source.attachments.is_empty()
                && early_facts(state, catalog, source)?
                    .ability_loss_at
                    .is_some()
            {
                continue;
            }
            let owner = definition(catalog, source)?;
            for ability in &owner.abilities {
                match &ability.kind {
                    AbilityKind::Continuous { modifier } => {
                        sources.push((source, StaticEffect::Fixed(modifier)));
                    }
                    AbilityKind::QualifiedContinuous { modifier } => {
                        sources.push((source, StaticEffect::Qualified(modifier)));
                    }
                    AbilityKind::QualifiedContinuousGroup { modifiers } => {
                        sources.extend(
                            modifiers
                                .iter()
                                .map(|modifier| (source, StaticEffect::Qualified(modifier))),
                        );
                    }
                    AbilityKind::EquipGrant { grant } => equipment_grants.push((source, owner, grant)),
                    AbilityKind::BandsWithOther { recipients, quality } => {
                        band_grants.push((source, recipients, quality));
                    }
                    _ => {}
                }
            }
        }
        Ok(Self { catalog, sources, equipment_grants, band_grants })
    }
}

pub(super) struct ResultValues {
    pub(super) power: Option<i32>,
    pub(super) toughness: Option<i32>,
    pub(super) keywords: Vec<Keyword>,
    pub(super) protection: Vec<ProtectionQuality>,
    pub(super) hexproof_from: Vec<ManaColor>,
    pub(super) declaration_rules: Vec<DeclarationRestriction>,
    pub(super) band_qualities: Vec<BandQuality>,
}

impl ResultValues {
    pub(super) fn printed(printed: Option<&CardDefinition>) -> Self {
        Self {
            power: printed.and_then(|printed| printed.power),
            toughness: printed.and_then(|printed| printed.toughness),
            keywords: printed.map_or_else(Vec::new, |printed| printed.keywords.clone()),
            protection: Vec::new(),
            hexproof_from: Vec::new(),
            declaration_rules: Vec::new(),
            band_qualities: Vec::new(),
        }
    }
}

struct AdditiveValues {
    stats: Stats,
    keywords: Vec<Keyword>,
    protection: Vec<ProtectionQuality>,
    hexproof_from: Vec<ManaColor>,
    declaration_rules: Vec<DeclarationRestriction>,
    band_qualities: Vec<BandQuality>,
}

impl AdditiveValues {
    fn adjust_stats(&mut self, opcode: u8, power: i64, toughness: i64) -> Result<(), Error> {
        if self.stats == (None, None) {
            return Ok(());
        }
        self.stats = stat_operations::apply([(opcode, power, toughness)], self.stats, true, None)
            .ok_or_else(stat_range_error)?;
        Ok(())
    }

    fn apply_stats(&mut self, modifier: &Modifier, opcode: u8) -> Result<(), Error> {
        self.adjust_stats(
            opcode,
            i64::from(modifier.power),
            i64::from(modifier.toughness),
        )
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
            hexproof_from: self.hexproof_from,
            declaration_rules: self.declaration_rules,
            band_qualities: self.band_qualities,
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
    catalog: &Catalog,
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
        RecipientBinding::SoulbondPair { .. } => {
            let read = CharacteristicRead::new(state, catalog);
            live_soulbond_partner(&read, source.reference())?.is_some_and(|partner| {
                recipient.reference() == source.reference() || recipient.reference() == partner
            })
        }
    })
}

/// Earlier facts establish membership, and layer 7a precedes additive stats.
pub(super) fn current_values(
    state: &State,
    card: &Card,
    early: &EarlyFacts<'_>,
    sources: &StaticSources<'_>,
) -> Result<ResultValues, Error> {
    let base = base_values(state, sources.catalog, card, early, card.controller)?;
    let opcode = stat_operations::operation_code("modify_power_toughness")
        .ok_or_else(|| Error::new(ErrorCode::InvalidState, "missing layer-seven operation"))?;
    let mut values = AdditiveValues {
        stats: (base.power.map(i64::from), base.toughness.map(i64::from)),
        keywords: base.keywords,
        protection: base.protection,
        hexproof_from: base.hexproof_from,
        declaration_rules: base.declaration_rules,
        band_qualities: base.band_qualities,
    };
    let counter_delta = i64::from(*card.counters.get("+1/+1").unwrap_or(&0))
        - i64::from(*card.counters.get("-1/-1").unwrap_or(&0));
    if counter_delta != 0 {
        values.adjust_stats(opcode, counter_delta, counter_delta)?;
    }
    let earlier = PredicateFacts::before_modifiers(card, early);
    let timed = || {
        state
            .continuous_effects
            .iter()
            .filter(|effect| effect.target == card.reference())
    };
    let mut keyword_edits = (early.ability_loss_at.is_some()
        || timed().any(|effect| !effect.keyword_loss.is_empty()))
    .then(Vec::new);
    for (name, &amount) in &card.counters {
        if amount == 0 {
            continue;
        }
        let Some(kind @ CounterKind::Keyword(keyword)) = CounterKind::for_name(name) else {
            continue;
        };
        // Old counter records derive their ordering from the occurrence's
        // timestamp. New placements carry their own authenticated stamp.
        let timestamp = state.counter_timestamp(card.reference(), kind)?.unwrap_or(card.timestamp);
        keyword_edits.get_or_insert_with(Vec::new).push(StampedKeywordEdit {
            timestamp,
            edit: KeywordEdit::GrantOne(keyword.keyword()),
        });
    }
    let last_hexproof_loss = timed()
        .filter(|effect| effect.keyword_loss.contains(&Keyword::Hexproof))
        .filter_map(|effect| effect.keyword_timestamp)
        .max();
    if let (Some(edits), Some(timestamp)) = (&mut keyword_edits, early.ability_loss_at) {
        edits.push(StampedKeywordEdit {
            timestamp,
            edit: KeywordEdit::RemoveAll,
        });
    }
    for &(source, active) in &sources.sources {
        let effect = active.base();
        if !binding_matches(state, sources.catalog, source, card, &effect.recipients)? {
            continue;
        }
        let timestamp = if matches!(effect.recipients, RecipientBinding::AttachedObject { .. }) {
            source.attachment_timestamp.unwrap_or(source.timestamp)
        } else {
            source.timestamp
        };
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
            if early.ability_loss_at.is_none_or(|loss| timestamp >= loss) {
                values.apply_protection(&qualified.protection);
                if last_hexproof_loss.is_none_or(|loss| timestamp > loss) {
                    for &color in &qualified.hexproof_from {
                        if !values.hexproof_from.contains(&color) {
                            values.hexproof_from.push(color);
                        }
                    }
                }
            }
            for rule in &qualified.declaration_rules {
                values.apply_declaration_rule(rule);
            }
        }
        values.apply_stats(&effect.modifier, opcode)?;
        if let Some(edits) = &mut keyword_edits {
            if !effect.modifier.keywords.is_empty() {
                edits.push(StampedKeywordEdit {
                    timestamp,
                    edit: KeywordEdit::Grant(&effect.modifier.keywords),
                });
            }
        } else {
            grant_keywords(&mut values.keywords, &effect.modifier.keywords);
        }
    }
    for &(source, recipients, quality) in &sources.band_grants {
        let context = MatchContext {
            controller: source.controller,
            source: Some(source.reference()),
        };
        if early.ability_loss_at.is_none_or(|loss| source.timestamp >= loss)
            && earlier.matches(recipients.predicate(), context)
            && binding_matches(state, sources.catalog, source, card, recipients)?
            && !values.band_qualities.contains(quality)
        {
            values.band_qualities.push(quality.clone());
        }
    }
    for effect in timed() {
        if effect.applied_turn != state.turn_sequence() {
            return Err(turn_duration_error());
        }
        values.apply_stats(&effect.modifier, opcode)?;
        if let Some(edits) = &mut keyword_edits {
            if !effect.modifier.keywords.is_empty() || !effect.keyword_loss.is_empty() {
                let timestamp = effect
                    .keyword_timestamp
                    .ok_or_else(invalid_keyword_journal)?;
                let edit = if effect.keyword_loss.is_empty() {
                    KeywordEdit::Grant(&effect.modifier.keywords)
                } else {
                    KeywordEdit::Remove(&effect.keyword_loss)
                };
                edits.push(StampedKeywordEdit { timestamp, edit });
            }
        } else {
            grant_keywords(&mut values.keywords, &effect.modifier.keywords);
        }
        if let Some(rule) = &effect.declaration_rule {
            values.apply_declaration_rule(rule);
        }
    }
    if let Some(edits) = &mut keyword_edits {
        apply_keyword_edits(&mut values.keywords, edits);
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
    if !early_facts(state, catalog, recipient)?.has_type(CardType::Creature) {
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
        keyword_timestamp: None,
        keyword_loss: Vec::new(),
    });
    Ok(())
}

fn temporary_recipient(state: &State, target: ObjectRef) -> Result<&Card, Error> {
    state
        .card(target.id)
        .filter(|card| {
            card.reference() == target && card.zone == Zone::Battlefield && !card.phased_out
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
    if !modifier.is_valid() || (catalog.schema_version() < 6 && modifier.requires_v6()) {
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
            let early = early_facts(state, catalog, card)?;
            if modifier.changes_stats() {
                if !early.has_type(CardType::Creature) {
                    return Err(Error::new(
                        ErrorCode::IllegalAction,
                        "temporary P/T modifier requires a creature",
                    ));
                }
                let current = current_values(state, card, &early, &sources)?;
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
    let keyword_timestamp =
        if catalog.schema_version() >= 6 && !modifier.keywords.is_empty() && !recipients.is_empty()
        {
            Some(state.next_timestamp()?)
        } else {
            None
        };
    state
        .continuous_effects
        .extend(recipients.iter().map(|&target| TimedModifier {
            target,
            duration: Duration::UntilEndOfTurn,
            applied_turn,
            modifier: modifier.clone(),
            declaration_rule: None,
            keyword_timestamp,
            keyword_loss: Vec::new(),
        }));
    Ok(())
}

/// The resolving operation supplies one checked, untargeted receiver set.
pub fn remove_keywords_until_end_of_turn_set(
    state: &mut State,
    catalog: &Catalog,
    recipients: &[ObjectRef],
    keywords: Vec<Keyword>,
) -> Result<(), Error> {
    if catalog.schema_version() < 6 || !valid_keyword_loss(&keywords) {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "unsupported timed keyword removal",
        ));
    }
    let mut seen = BTreeSet::new();
    for &recipient in recipients {
        if !seen.insert(recipient) {
            return Err(Error::new(
                ErrorCode::InvalidSelection,
                "temporary modifier recipient repeated",
            ));
        }
        early_facts(state, catalog, temporary_recipient(state, recipient)?)?;
    }
    if recipients.is_empty() {
        return Ok(());
    }
    let applied_turn = state.turn_sequence();
    let keyword_timestamp = Some(state.next_timestamp()?);
    state
        .continuous_effects
        .extend(recipients.iter().map(|&target| TimedModifier {
            target,
            duration: Duration::UntilEndOfTurn,
            applied_turn,
            modifier: Modifier {
                power: 0,
                toughness: 0,
                keywords: Vec::new(),
            },
            declaration_rule: None,
            keyword_timestamp,
            keyword_loss: keywords.clone(),
        }));
    Ok(())
}

fn valid_keyword_loss(keywords: &[Keyword]) -> bool {
    !keywords.is_empty()
        && keywords
            .iter()
            .enumerate()
            .all(|(index, keyword)| !keywords[..index].contains(keyword))
}

fn invalid_keyword_journal() -> Error {
    Error::new(ErrorCode::InvalidState, "malformed timed keyword ordering")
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
        let ordered = !effect.keyword_loss.is_empty() || !effect.modifier.keywords.is_empty();
        if (catalog.schema_version() >= 6 && ordered) != effect.keyword_timestamp.is_some()
            || catalog.schema_version() < 6 && (!effect.keyword_loss.is_empty() || effect.modifier.requires_v6())
            || effect
                .keyword_timestamp
                .is_some_and(|time| time == 0 || time > state.timestamp())
        {
            return Err(invalid_keyword_journal());
        }
        let valid = match &effect.declaration_rule {
            Some(rule) => {
                effect.keyword_loss.is_empty()
                    && effect.modifier.is_empty()
                    && rule.validate(catalog.schema_version()).is_ok()
            }
            None if !effect.keyword_loss.is_empty() => {
                effect.modifier.is_empty() && valid_keyword_loss(&effect.keyword_loss)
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
