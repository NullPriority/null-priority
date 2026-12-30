//! Authoritative target domains shared by announcement, placement and resolution.

use super::choice_values;
use super::payment::invalid_selection;
use crate::game::artifacts::continuous::{
    GrantedAbility, HexproofQuality, QualifiedContinuousModifier, RecipientBinding,
};
use crate::game::artifacts::protection::{
    ProtectionQuality, ProtectionSubject, eval_protection, matches_hexproof_quality,
};
use crate::game::artifacts::{
    AbilityDefinition, AbilityKind, CardType, Catalog, Keyword, ManaColor, ManaCost,
    ObjectPredicate, SeatRelation, TargetRequirement,
};
use crate::game::combat::mentor_eligible_target;
use crate::game::combat::protection::{ProtectionSource, hexproof_from_blocks};
use crate::game::events::{Trigger, TriggerContext};
use crate::game::layers::{CharacteristicFacts, CharacteristicRead, MatchContext, matches};
use crate::game::scheduler::{StackKind, stack};
use crate::game::state::{
    AttachmentTarget, Card, FaceDownForm, ObjectKind, ObjectRef, SeatId, StackId, State, Zone,
};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};
use std::collections::BTreeSet;

#[derive(Clone, Copy, Debug)]
pub struct TargetContext {
    pub actor: SeatId,
    pub source: Option<ObjectRef>,
    pub source_stack: Option<StackId>,
}

impl TargetContext {
    pub(super) fn announcing(actor: SeatId, source: ObjectRef) -> Self {
        Self {
            actor,
            source: Some(source),
            source_stack: None,
        }
    }

    fn match_context(self) -> MatchContext {
        MatchContext {
            controller: self.actor,
            source: self.source,
        }
    }
}

#[derive(Clone, Copy)]
struct TargetQuery {
    context: TargetContext,
    trigger: Option<TriggerContext>,
}

impl TargetQuery {
    fn current(context: TargetContext) -> Self {
        Self {
            context,
            trigger: None,
        }
    }

    fn for_trigger(trigger: &Trigger) -> Self {
        Self {
            context: TargetContext {
                actor: trigger.controller,
                source: trigger.source,
                source_stack: None,
            },
            trigger: Some(trigger.context),
        }
    }

    fn triggered(self, state: &State) -> Option<TriggerContext> {
        self.trigger.or_else(|| {
            let id = self.context.source_stack?;
            stack(state)
                .iter()
                .find(|entry| {
                    entry.id == id
                        && entry.object.kind == StackKind::TriggeredAbility
                        && entry.object.controller == self.context.actor
                        && entry.object.source == self.context.source
                })
                .map(|entry| entry.trigger_context)
        })
    }
}

pub fn target_is_legal(
    state: &State,
    catalog: &Catalog,
    context: TargetContext,
    requirement: &TargetRequirement,
    target: &Target,
) -> Result<bool, Error> {
    target_is_legal_in(
        &CharacteristicRead::new(state, catalog),
        TargetQuery::current(context),
        requirement,
        target,
    )
}

fn resolve_source_facts(
    state: &State,
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
) -> Result<Option<CharacteristicFacts>, Error> {
    let Some(reference) = context.source else {
        return Ok(None);
    };
    if let Some(source) = frame.current(reference)? {
        return Ok(Some(source));
    }
    Ok(crate::game::events::departure(state, reference)
        .and_then(|receipt| receipt.effective())
        .cloned())
}

fn protection_subject_from_facts(facts: &CharacteristicFacts) -> ProtectionSubject<'_> {
    ProtectionSubject::for_object_full(
        &facts.types,
        &facts.subtypes,
        &facts.colors,
        facts.mana_value,
        facts.basic,
        facts.legendary,
        false,
        facts.snow,
        facts.world,
    )
}

/// CR 702.11d: quality-qualified hexproof ("hexproof from artifacts",
/// "hexproof from multicolored", "hexproof from colorless", etc.) blocks only
/// opposing actors' spells or abilities from sources matching a granted quality.
pub(crate) fn hexproof_from_qualities_block(
    qualities: &[HexproofQuality],
    controller: SeatId,
    actor: SeatId,
    source_facts: Option<&CharacteristicFacts>,
) -> Result<bool, Error> {
    if qualities.is_empty() || actor == controller {
        return Ok(false);
    }
    let Some(source) = source_facts else {
        return Err(Error::new(
            ErrorCode::UnsupportedCapability,
            format!(
                "Hexproof from a quality requires the exact current or retained source facts (controller={controller:?}, actor={actor:?}, qualities={qualities:?})"
            ),
        ));
    };
    let subject = protection_subject_from_facts(source);
    Ok(qualities
        .iter()
        .copied()
        .any(|quality| matches_hexproof_quality(quality, subject)))
}

fn blocked_by_battlefield_abilities(
    state: &State,
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    card: &Card,
    facts: &CharacteristicFacts,
) -> Result<bool, Error> {
    if card.zone != Zone::Battlefield {
        return Ok(false);
    }
    // CR 702.21a: Ward is a triggered ability that fires after a spell or
    // ability targets this permanent; it never makes target selection illegal.
    let opposing = context.actor != card.controller;
    if facts.has_keyword(Keyword::Shroud) || (opposing && facts.has_keyword(Keyword::Hexproof)) {
        return Ok(true);
    }
    let has_relevant_protection = facts
        .protection
        .iter()
        .any(|quality| !matches!(quality, ProtectionQuality::Color(ManaColor::Colorless)));
    let needs_hexproof_from = opposing && !facts.hexproof_from.is_empty();
    let needs_hexproof_from_qualities = opposing && !facts.hexproof_from_qualities.is_empty();
    if !has_relevant_protection && !needs_hexproof_from && !needs_hexproof_from_qualities {
        return Ok(false);
    }
    let has_protection_from_everything = facts
        .protection
        .iter()
        .any(|quality| matches!(quality, ProtectionQuality::Everything));
    let source_facts = if has_protection_from_everything
        && !needs_hexproof_from
        && !needs_hexproof_from_qualities
    {
        None
    } else {
        resolve_source_facts(state, frame, context)?
    };
    let blocked_by_protection = if !has_relevant_protection {
        false
    } else if has_protection_from_everything {
        true
    } else {
        eval_protection(
            &facts.protection,
            source_facts.as_ref().map(protection_subject_from_facts),
        )?
    };
    let blocked_by_hexproof_from = needs_hexproof_from
        && hexproof_from_blocks(
            &facts.hexproof_from,
            card.controller,
            context.actor,
            source_facts.as_ref().map(ProtectionSource::from_facts),
        )?;
    let blocked_by_hexproof_from_qualities = needs_hexproof_from_qualities
        && hexproof_from_qualities_block(
            &facts.hexproof_from_qualities,
            card.controller,
            context.actor,
            source_facts.as_ref(),
        )?;
    Ok(blocked_by_protection || blocked_by_hexproof_from || blocked_by_hexproof_from_qualities)
}

fn predicate_needs_live_fields(predicate: &ObjectPredicate) -> bool {
    predicate.counter_absence.is_some()
        || predicate.commander.is_some()
        || predicate
            .owner
            .is_some_and(|relation| relation != SeatRelation::Any)
        || predicate.exclude_attached_object
        || predicate.token.is_some()
        || predicate.tapped.is_some()
        || predicate.state_predicate.is_some()
        || predicate
            .supertypes_all
            .iter()
            .any(|s| s.eq_ignore_ascii_case("basic"))
        || predicate
            .supertypes_none
            .iter()
            .any(|s| s.eq_ignore_ascii_case("basic"))
        || predicate.any_of.iter().any(predicate_needs_live_fields)
}

/// Determine whether a permanent has live Equipment / Aura attachments.
/// Mirrors `layers::predicates::attachment_flags` (private to that module).
fn attachment_flags(state: &State, catalog: &Catalog, card: &Card) -> (bool, bool) {
    let mut equipped = false;
    let mut enchanted = false;
    for &att_ref in &card.attachments {
        let Ok(att_card) = state.object(att_ref) else {
            continue;
        };
        if att_card.zone != Zone::Battlefield || att_card.phased_out || att_card.face_down {
            continue;
        }
        let Some(def) = catalog.card(&att_card.definition) else {
            continue;
        };
        if def.has_type(CardType::Artifact)
            && def
                .subtypes
                .iter()
                .any(|subtype| subtype.eq_ignore_ascii_case("equipment"))
        {
            equipped = true;
        }
        if def.has_type(CardType::Enchantment)
            && def
                .subtypes
                .iter()
                .any(|subtype| subtype.eq_ignore_ascii_case("aura"))
        {
            enchanted = true;
        }
        if equipped && enchanted {
            break;
        }
    }
    (equipped, enchanted)
}

/// Evaluate `ObjectPredicate` against completed characteristics and live
/// storage fields that `CharacteristicFacts` / `layers::matches` omit
/// (`counter_absence`, `commander`, `owner`, `exclude_attached_object`, `token`,
/// `tapped`, `state_predicate`, and the `basic` supertype).
fn matches_object_predicate(
    state: &State,
    catalog: &Catalog,
    card: &Card,
    facts: &CharacteristicFacts,
    predicate: &ObjectPredicate,
    context: MatchContext,
) -> bool {
    if !predicate_needs_live_fields(predicate) {
        return matches(facts, predicate, context);
    }
    if let Some(name) = predicate.counter_absence.as_deref()
        && card.counters.get(name).copied().unwrap_or(0) != 0
    {
        return false;
    }
    if let Some(required) = predicate.commander
        && card.commander.is_some() != required
    {
        return false;
    }
    if let Some(relation) = predicate.owner
        && relation != SeatRelation::Any
    {
        let source_owner = context
            .source
            .and_then(|source| state.object(source).ok().map(|src| src.owner));
        if !relation.matches(context.controller, source_owner, None, card.owner) {
            return false;
        }
    }
    if predicate.exclude_attached_object {
        let is_source_attached_object = context.source.and_then(|source_ref| {
            let source_card = state.object(source_ref).ok()?;
            if source_card.zone != Zone::Battlefield {
                return None;
            }
            match source_card.attached_to {
                Some(AttachmentTarget::Object(host)) => Some(card.reference() == host),
                Some(AttachmentTarget::Player(_)) | None => None,
            }
        });
        if is_source_attached_object != Some(false) {
            return false;
        }
    }
    if let Some(required) = predicate.token
        && (card.kind == ObjectKind::Token) != required
    {
        return false;
    }
    if let Some(required) = predicate.tapped
        && card.tapped != required
    {
        return false;
    }
    if let Some(state_pred) = &predicate.state_predicate {
        if let Some(required) = state_pred.goaded
            && (!card.goad_designations().is_empty()) != required
        {
            return false;
        }
        if let Some(required) = state_pred.entered_this_turn {
            let turn = state.turn_sequence();
            let entered = card.zone == Zone::Battlefield && turn > 0 && card.entered_on == turn;
            if entered != required {
                return false;
            }
        }
        if let Some(required) = state_pred.has_any_counter
            && card.counters.values().any(|&count| count > 0) != required
        {
            return false;
        }
        if let Some(name) = state_pred.counter_absence.as_deref()
            && card.counters.get(name).copied().unwrap_or(0) != 0
        {
            return false;
        }
        if let Some(min) = &state_pred.counter_minimum
            && !min.matches(Some(&card.counters))
        {
            return false;
        }
        if let Some(required) = state_pred.face_down
            && card.face_down != required
        {
            return false;
        }
        if state_pred.equipped.is_some() || state_pred.enchanted.is_some() {
            let (equipped, enchanted) = attachment_flags(state, catalog, card);
            if state_pred
                .equipped
                .is_some_and(|required| equipped != required)
                || state_pred
                    .enchanted
                    .is_some_and(|required| enchanted != required)
            {
                return false;
            }
        }
    }
    if predicate
        .supertypes_all
        .iter()
        .any(|s| s.eq_ignore_ascii_case("basic"))
        && !facts.basic
    {
        return false;
    }
    if predicate
        .supertypes_none
        .iter()
        .any(|s| s.eq_ignore_ascii_case("basic"))
        && facts.basic
    {
        return false;
    }
    if !predicate.any_of.is_empty()
        && !predicate
            .any_of
            .iter()
            .any(|branch| matches_object_predicate(state, catalog, card, facts, branch, context))
    {
        return false;
    }
    let mut normalized = predicate.clone();
    normalized.counter_absence = None;
    normalized.commander = None;
    normalized.owner = None;
    normalized.exclude_attached_object = false;
    normalized.token = None;
    normalized.tapped = None;
    normalized.state_predicate = None;
    normalized
        .supertypes_all
        .retain(|s| !s.eq_ignore_ascii_case("basic"));
    normalized
        .supertypes_none
        .retain(|s| !s.eq_ignore_ascii_case("basic"));
    normalized.any_of.clear();
    matches(facts, &normalized, context)
}

fn target_is_legal_in(
    frame: &CharacteristicRead<'_>,
    query: TargetQuery,
    requirement: &TargetRequirement,
    target: &Target,
) -> Result<bool, Error> {
    let state = frame.state();
    let context = query.context;
    match target {
        Target::Player { seat } => {
            Ok((matches!(
                requirement,
                TargetRequirement::AnyTarget
                    | TargetRequirement::PermanentOrPlayer
                    | TargetRequirement::Player
                    | TargetRequirement::PlayerOrPlaneswalker
                    | TargetRequirement::TargetController
            ) || matches!(
                requirement,
                TargetRequirement::OpponentPlayer
                    | TargetRequirement::OpponentPlayerOrPlaneswalker
            ) && *seat != context.actor)
                && state.player(*seat).is_ok_and(|player| player.in_game))
        }
        Target::Object { object } => {
            if matches!(
                requirement,
                TargetRequirement::Player
                    | TargetRequirement::OpponentPlayer
                    | TargetRequirement::TargetController
                    | TargetRequirement::StackSpell { .. }
                    | TargetRequirement::StackSpellOrAbility { .. }
            ) {
                return Ok(false);
            }
            let Ok(card) = state.object(*object) else {
                return Ok(false);
            };
            // No private zone becomes inspectable through a target offer.
            let allows_face_down = match requirement {
                TargetRequirement::PermanentOrPlayer => true,
                TargetRequirement::Object { predicate } => predicate
                    .state_predicate
                    .as_ref()
                    .and_then(|s| s.face_down)
                    == Some(true),
                TargetRequirement::ObjectAlternatives { predicates } => predicates.iter().any(|p| {
                    p.state_predicate
                        .as_ref()
                        .and_then(|s| s.face_down)
                        == Some(true)
                }),
                _ => false,
            };
            if !matches!(card.zone, Zone::Battlefield | Zone::Graveyard | Zone::Exile)
                || card.phased_out
                || card.face_down && !allows_face_down
            {
                return Ok(false);
            }
            let Some(facts) = frame.current(*object)? else {
                return Ok(false);
            };
            if blocked_by_battlefield_abilities(state, frame, context, card, &facts)? {
                return Ok(false);
            }
            if let TargetRequirement::OwnGraveyard {
                maximum_mana_value: Some(maximum),
                ..
            }
            | TargetRequirement::AnyGraveyard {
                maximum_mana_value: Some(maximum),
                ..
            } = requirement
                && facts.mana_value.is_none_or(|mv| mv > *maximum)
            {
                return Ok(false);
            }
            if matches!(requirement, TargetRequirement::MentorAttackingCreature) {
                let (
                    Some(source),
                    Some(TriggerContext::Attack {
                        declaration,
                        attacker,
                        ..
                    }),
                ) = (context.source, query.triggered(state))
                else {
                    return Ok(false);
                };
                return if source == attacker && card.zone == Zone::Battlefield {
                    mentor_eligible_target(frame.catalog(), state, declaration, source, *object)
                } else {
                    Ok(false)
                };
            }
            let match_context = context.match_context();
            Ok(match requirement {
                TargetRequirement::PermanentOrPlayer => card.zone == Zone::Battlefield,
                TargetRequirement::AnyTarget => {
                    card.zone == Zone::Battlefield
                        && [CardType::Creature, CardType::Planeswalker, CardType::Battle]
                            .into_iter()
                            .any(|kind| facts.has_type(kind))
                }
                TargetRequirement::Creature => {
                    card.zone == Zone::Battlefield && facts.has_type(CardType::Creature)
                }
                TargetRequirement::Planeswalker
                | TargetRequirement::PlayerOrPlaneswalker
                | TargetRequirement::OpponentPlayerOrPlaneswalker => {
                    card.zone == Zone::Battlefield && facts.has_type(CardType::Planeswalker)
                }
                TargetRequirement::Battle => {
                    card.zone == Zone::Battlefield && facts.has_type(CardType::Battle)
                }
                TargetRequirement::CreatureOrPlaneswalker => {
                    card.zone == Zone::Battlefield
                        && (facts.has_type(CardType::Creature)
                            || facts.has_type(CardType::Planeswalker))
                }
                TargetRequirement::OwnGraveyard { .. }
                    if card.owner != context.actor || card.zone != Zone::Graveyard =>
                {
                    false
                }
                TargetRequirement::AnyGraveyard { .. } if card.zone != Zone::Graveyard => false,
                TargetRequirement::Exile { .. } if card.zone != Zone::Exile => false,
                TargetRequirement::Object { predicate }
                | TargetRequirement::OwnGraveyard { predicate, .. }
                | TargetRequirement::AnyGraveyard { predicate, .. }
                | TargetRequirement::Exile { predicate } => matches_object_predicate(
                    state,
                    frame.catalog(),
                    card,
                    &facts,
                    predicate,
                    match_context,
                ),
                TargetRequirement::ObjectAlternatives { predicates } => {
                    predicates.iter().any(|predicate| {
                        matches_object_predicate(
                            state,
                            frame.catalog(),
                            card,
                            &facts,
                            predicate,
                            match_context,
                        )
                    })
                }
                _ => false,
            })
        }
        Target::Stack { stack: id } => {
            let (allow_ability, exclude_self, predicate) = match requirement {
                TargetRequirement::StackSpell {
                    exclude_self,
                    predicate,
                } => (false, *exclude_self, predicate.as_ref()),
                TargetRequirement::StackSpellOrAbility {
                    exclude_self,
                    predicate,
                } => (true, *exclude_self, predicate.as_ref()),
                _ => return Ok(false),
            };
            if context.source_stack == Some(*id) {
                return Ok(false);
            }
            let Some(entry) = stack(state).iter().find(|entry| entry.id == *id) else {
                return Ok(false);
            };
            let kind_ok = if allow_ability {
                matches!(
                    entry.object.kind,
                    StackKind::Spell | StackKind::ActivatedAbility | StackKind::TriggeredAbility
                )
            } else {
                entry.object.kind == StackKind::Spell
            };
            if !kind_ok
                || (exclude_self
                    && context.source.is_some()
                    && entry.object.source == context.source)
            {
                return Ok(false);
            }
            let Some(predicate) = predicate else {
                return Ok(true);
            };
            let Some(source) = entry.object.source else {
                return Ok(false);
            };
            if entry.object.kind == StackKind::Spell {
                Ok(frame
                    .current(source)?
                    .is_some_and(|facts| matches(&facts, predicate, context.match_context())))
            } else {
                // CR 112.1 / 112.2: An activated or triggered ability on the stack
                // is not a spell and carries no card types, subtypes, or colors.
                let ability_facts = CharacteristicFacts {
                    reference: source,
                    zone: Zone::Stack,
                    controller: entry.object.controller,
                    name: String::new(),
                    types: Vec::new(),
                    subtypes: Vec::new(),
                    all_creature_types: false,
                    legendary: false,
                    basic: false,
                    snow: false,
                    world: false,
                    colors: Vec::new(),
                    mana_value: None,
                    power: None,
                    toughness: None,
                    keywords: Vec::new(),
                    protection: Vec::new(),
                    hexproof_from: Vec::new(),
                    hexproof_from_qualities: Vec::new(),
                    toxic_value: 0,
                    declaration_rules: Vec::new(),
                    band_qualities: Vec::new(),
                };
                Ok(matches(&ability_facts, predicate, context.match_context()))
            }
        }
    }
}

fn target_slot_id(index: usize) -> String {
    format!("target_{index}")
}

pub(super) fn parse_canonical_usize(value: &str) -> Option<usize> {
    if value.is_empty()
        || !value.bytes().all(|byte| byte.is_ascii_digit())
        || (value.len() > 1 && value.starts_with('0'))
    {
        return None;
    }
    value.parse().ok()
}

/// Closed Ward trigger cost payload returned by `ward_trigger_candidates` for
/// scheduler/events integration (CR 702.21a).
#[allow(dead_code)]
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum WardCost {
    Mana(ManaCost),
    PayLife(u32),
    Discard(u16),
    SacrificePermanent,
}

#[allow(dead_code)]
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct WardTriggerCandidate {
    pub permanent: ObjectRef,
    pub controller: SeatId,
    pub cost: WardCost,
}

fn ward_cost_from_grant(granted: &GrantedAbility) -> Option<WardCost> {
    match granted {
        GrantedAbility::WardGeneric { mana_cost } => u16::try_from(*mana_cost).ok().map(|generic| {
            WardCost::Mana(ManaCost {
                generic,
                colored: [0; 6],
            })
        }),
        GrantedAbility::WardLife { life } => Some(WardCost::PayLife(*life)),
        GrantedAbility::WardSacrificePermanent => Some(WardCost::SacrificePermanent),
        _ => None,
    }
}

fn push_authored_ward_costs(
    modifier: &QualifiedContinuousModifier,
    permanent: ObjectRef,
    controller: SeatId,
    out: &mut Vec<WardTriggerCandidate>,
) {
    if modifier.condition.is_some()
        || !matches!(modifier.base.recipients, RecipientBinding::SourceObject { .. })
    {
        return;
    }
    for granted in &modifier.granted_abilities {
        if let Some(cost) = ward_cost_from_grant(granted) {
            out.push(WardTriggerCandidate {
                permanent,
                controller,
                cost,
            });
        }
    }
}

/// Inspect committed targets on the battlefield for opposing permanents with
/// Ward (CR 702.21a). Covers:
/// - Face-down Disguise/Cloak permanents via `FaceDownForm::grants_ward_two`
///   (never leaking printed face-up abilities on face-down permanents).
/// - Face-up permanents that currently retain `Keyword::Ward` and carry
///   authored unconditional `RecipientBinding::SourceObject` Ward grants
///   (`GrantedAbility::WardGeneric` / `WardLife` / `WardSacrificePermanent`).
/// Bare `Keyword::Ward` without an authored cost emits no trigger.
#[allow(dead_code)]
pub(crate) fn ward_trigger_candidates(
    state: &State,
    catalog: &Catalog,
    actor: SeatId,
    targets: &[Target],
) -> Vec<WardTriggerCandidate> {
    let mut seen = BTreeSet::new();
    let mut triggered = Vec::new();
    let frame = CharacteristicRead::new(state, catalog);
    for target in targets {
        let Target::Object { object } = *target else {
            continue;
        };
        if !seen.insert(object) {
            continue;
        }
        let Ok(card) = state.object(object) else {
            continue;
        };
        if card.zone != Zone::Battlefield || card.phased_out || card.controller == actor {
            continue;
        }
        if card.face_down {
            if state
                .face_down_form(object)
                .is_some_and(FaceDownForm::grants_ward_two)
            {
                triggered.push(WardTriggerCandidate {
                    permanent: object,
                    controller: card.controller,
                    cost: WardCost::Mana(ManaCost {
                        generic: 2,
                        colored: [0; 6],
                    }),
                });
            }
            continue;
        }
        let Ok(Some(facts)) = frame.current(object) else {
            continue;
        };
        if !facts.has_keyword(Keyword::Ward)
            || state.synthetic_token_form(object).is_some()
        {
            continue;
        }
        let Some(definition) = catalog.card(&card.definition) else {
            continue;
        };
        for ability in &definition.abilities {
            match &ability.kind {
                AbilityKind::QualifiedContinuous { modifier } => {
                    push_authored_ward_costs(modifier, object, card.controller, &mut triggered);
                }
                AbilityKind::QualifiedContinuousGroup { modifiers } => {
                    for modifier in modifiers {
                        push_authored_ward_costs(modifier, object, card.controller, &mut triggered);
                    }
                }
                _ => {}
            }
        }
    }
    triggered
}

/// Map an issued target slot to its index in the same visible ability.
pub fn target_index(slot_id: &str) -> Option<usize> {
    parse_canonical_usize(slot_id.strip_prefix("target_")?)
}

fn candidates<'a>(
    state: &'a State,
    requirement: &'a TargetRequirement,
    actor: SeatId,
) -> Box<dyn Iterator<Item = Target> + 'a> {
    let players = || state.live_seats().map(|seat| Target::Player { seat });
    let battlefield = || {
        state.battlefield().map(|card| Target::Object {
            object: card.reference(),
        })
    };
    match requirement {
        TargetRequirement::Player | TargetRequirement::TargetController => Box::new(players()),
        TargetRequirement::OpponentPlayer => Box::new(
            state
                .live_seats()
                .filter(move |&seat| seat != actor)
                .map(|seat| Target::Player { seat }),
        ),
        TargetRequirement::OpponentPlayerOrPlaneswalker => Box::new(
            state
                .live_seats()
                .filter(move |&seat| seat != actor)
                .map(|seat| Target::Player { seat })
                .chain(battlefield()),
        ),
        TargetRequirement::Creature
        | TargetRequirement::Planeswalker
        | TargetRequirement::Battle
        | TargetRequirement::CreatureOrPlaneswalker
        | TargetRequirement::MentorAttackingCreature => Box::new(battlefield()),
        TargetRequirement::AnyTarget
        | TargetRequirement::PermanentOrPlayer
        | TargetRequirement::PlayerOrPlaneswalker => Box::new(players().chain(battlefield())),
        TargetRequirement::Object { predicate } => Box::new(
            state
                .cards()
                .filter(|card| predicate.zones.contains(&card.zone))
                .map(|card| Target::Object {
                    object: card.reference(),
                }),
        ),
        TargetRequirement::ObjectAlternatives { predicates } => Box::new(
            state
                .cards()
                .filter(|card| {
                    predicates
                        .iter()
                        .any(|predicate| predicate.zones.contains(&card.zone))
                })
                .map(|card| Target::Object {
                    object: card.reference(),
                }),
        ),
        TargetRequirement::OwnGraveyard { .. } => Box::new(
            state
                .objects_in(actor, Zone::Graveyard)
                .iter()
                .filter_map(|id| state.card(*id))
                .map(|card| Target::Object {
                    object: card.reference(),
                }),
        ),
        TargetRequirement::AnyGraveyard { .. } => Box::new(
            state
                .cards()
                .filter(|card| card.zone == Zone::Graveyard)
                .map(|card| Target::Object {
                    object: card.reference(),
                }),
        ),
        TargetRequirement::Exile { .. } => Box::new(
            state
                .cards()
                .filter(|card| card.zone == Zone::Exile)
                .map(|card| Target::Object {
                    object: card.reference(),
                }),
        ),
        TargetRequirement::StackSpell { .. } | TargetRequirement::StackSpellOrAbility { .. } => {
            Box::new(
                stack(state)
                    .iter()
                    .map(|entry| Target::Stack { stack: entry.id }),
            )
        }
    }
}

fn legal_candidates<'a>(
    frame: &'a CharacteristicRead<'_>,
    query: TargetQuery,
    requirement: &'a TargetRequirement,
) -> impl Iterator<Item = Result<Target, Error>> + 'a {
    candidates(frame.state(), requirement, query.context.actor).filter_map(move |target| {
        match target_is_legal_in(frame, query, requirement, &target) {
            Ok(true) => Some(Ok(target)),
            Ok(false) => None,
            Err(error) => Some(Err(error)),
        }
    })
}

pub(super) fn group_candidates(
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    trigger: Option<&Trigger>,
    requirement: &TargetRequirement,
) -> Result<Vec<Target>, Error> {
    let query = trigger.map_or_else(|| TargetQuery::current(context), TargetQuery::for_trigger);
    legal_candidates(frame, query, requirement).collect()
}

/// Counts the current legal resolution domain without disclosing its members.
pub(crate) fn count_legal_targets(
    state: &State,
    catalog: &Catalog,
    context: TargetContext,
    requirement: &TargetRequirement,
) -> Result<usize, Error> {
    let frame = CharacteristicRead::new(state, catalog);
    legal_candidates(&frame, TargetQuery::current(context), requirement)
        .try_fold(0, |count, target| target.map(|_| count + 1))
}

pub(super) fn target_slots_in(
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    ability: &AbilityDefinition,
) -> Result<Option<Vec<ChoiceSlot>>, Error> {
    requirement_slots_in(frame, context, &ability.targets)
}

pub(super) fn requirement_slots_in(
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    requirements: &[TargetRequirement],
) -> Result<Option<Vec<ChoiceSlot>>, Error> {
    scoped_requirements_in(frame, context, None, requirements)
}

pub(super) fn scoped_requirements_in(
    frame: &CharacteristicRead<'_>,
    context: TargetContext,
    trigger: Option<&Trigger>,
    requirements: &[TargetRequirement],
) -> Result<Option<Vec<ChoiceSlot>>, Error> {
    let query = trigger.map_or_else(|| TargetQuery::current(context), TargetQuery::for_trigger);
    scoped_slots(frame, query, requirements)
}

pub(crate) fn trigger_target_slots(
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
    ability: &AbilityDefinition,
) -> Result<Option<Vec<ChoiceSlot>>, Error> {
    super::modal_targets::trigger_declaration_slots(state, catalog, trigger, ability)
}

fn scoped_slots(
    frame: &CharacteristicRead<'_>,
    query: TargetQuery,
    requirements: &[TargetRequirement],
) -> Result<Option<Vec<ChoiceSlot>>, Error> {
    #[cfg(feature = "native-profile")]
    let _profile = crate::game::profile::scope("actions.targets");
    let mut slots = Vec::with_capacity(requirements.len());
    for (index, requirement) in requirements.iter().enumerate() {
        let options = legal_candidates(frame, query, requirement)
            .map(|candidate| candidate.map(|target| ChoiceValue::Target { target }))
            .collect::<Result<Vec<_>, _>>()?;
        if options.is_empty() {
            return Ok(None);
        }
        slots.push(ChoiceSlot {
            id: target_slot_id(index),
            min: 1,
            max: 1,
            options,
        });
    }
    Ok(Some(slots))
}

pub(crate) fn announced_targets(
    state: &State,
    catalog: &Catalog,
    context: TargetContext,
    ability: &AbilityDefinition,
    selection: &Selection,
) -> Result<Vec<Target>, Error> {
    announced_requirements(state, catalog, context, &ability.targets, selection)
}

pub(super) fn announced_requirements(
    state: &State,
    catalog: &Catalog,
    context: TargetContext,
    requirements: &[TargetRequirement],
    selection: &Selection,
) -> Result<Vec<Target>, Error> {
    announced_scoped_requirements(state, catalog, context, None, requirements, selection)
}

pub(super) fn announced_scoped_requirements(
    state: &State,
    catalog: &Catalog,
    context: TargetContext,
    trigger: Option<&Trigger>,
    requirements: &[TargetRequirement],
    selection: &Selection,
) -> Result<Vec<Target>, Error> {
    let query = trigger.map_or_else(|| TargetQuery::current(context), TargetQuery::for_trigger);
    announced_in(state, catalog, query, requirements, selection)
}

pub(crate) fn announced_trigger_targets(
    state: &State,
    catalog: &Catalog,
    trigger: &Trigger,
    ability: &AbilityDefinition,
    selection: &Selection,
) -> Result<Vec<Target>, Error> {
    announced_in(
        state,
        catalog,
        TargetQuery::for_trigger(trigger),
        &ability.targets,
        selection,
    )
}

fn announced_in(
    state: &State,
    catalog: &Catalog,
    query: TargetQuery,
    requirements: &[TargetRequirement],
    selection: &Selection,
) -> Result<Vec<Target>, Error> {
    let frame = CharacteristicRead::new(state, catalog);
    let mut targets = Vec::with_capacity(requirements.len());
    for (index, requirement) in requirements.iter().enumerate() {
        let [ChoiceValue::Target { target }] = choice_values(selection, &target_slot_id(index))
        else {
            return Err(invalid_selection(
                "Each announced target slot requires one target",
            ));
        };
        if !target_is_legal_in(&frame, query, requirement, target)? {
            return Err(Error::new(
                ErrorCode::IllegalAction,
                "An announced target is no longer legal",
            ));
        }
        targets.push(*target);
    }
    Ok(targets)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::entry::IntrinsicCounterType;
    use crate::game::artifacts::object_predicate::ManaValueFilter;
    use crate::game::artifacts::{
        AbilityKind, CardDefinition, CardProvenance, CounterKind, EntryRule, ManaColor, ManaCost,
        TokenDefinition, activation::ActivationSpec, fixture_ability, fixture_catalog_v6,
        fixture_catalog_v6_with_tokens, instruction::Operation,
    };
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

    const CREATURE: &str = "30000000-0000-0000-0000-000000000001";
    const SHROUD: &str = "30000000-0000-0000-0000-000000000002";
    const HEXPROOF: &str = "30000000-0000-0000-0000-000000000003";

    fn fixture_creature(id: &str, name: &str, generic: u16, keywords: Vec<Keyword>) -> CardDefinition {
        let pin = "1".repeat(64);
        CardDefinition {
            id: id.into(),
            name: name.into(),
            card_types: vec![CardType::Creature],
            world: false,
            legendary: false,
            snow: false,
            basic: false,
            token: false,
            subtypes: Vec::new(),
            power: Some(2),
            toughness: Some(2),
            keywords,
            colors: vec![ManaColor::Green],
            color_identity: vec![ManaColor::Green],
            mana_cost: Some(ManaCost {
                generic,
                colored: [0, 0, 0, 0, 1, 0],
            }),
            aura_enchant: None,
            abilities: vec![fixture_ability(
                format!("{id}:spell"),
                AbilityKind::Spell,
                Vec::new(),
                Vec::new(),
            )],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
                saga_final_chapter: None,
        }
    }

    #[test]
    fn target_index_rejects_noncanonical_slots() {
        assert_eq!(target_index("target_0"), Some(0));
        assert_eq!(target_index("target_12"), Some(12));
        for bad in ["target_", "target_00", "target_01", "target_+1", "other_0"] {
            assert_eq!(target_index(bad), None, "{bad:?}");
        }
    }

    #[test]
    fn targets_enforce_counter_absence_mana_value_shroud_hexproof_and_opponent() {
        let catalog = fixture_catalog_v6(vec![
            fixture_creature(CREATURE, "Vanilla", 1, Vec::new()),
            fixture_creature(SHROUD, "Shrouded", 1, vec![Keyword::Shroud]),
            fixture_creature(HEXPROOF, "Hexproofed", 1, vec![Keyword::Hexproof]),
        ])
        .unwrap();
        let make = |def: &str, owner: SeatId, zone: Zone| FixtureCard {
            definition: def.into(),
            owner,
            controller: owner,
            zone,
            tapped: false,
            commander: false,
        };
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "targets-r39".into(),
                seed: 1,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    make(CREATURE, SeatId(0), Zone::Battlefield),
                    make(CREATURE, SeatId(0), Zone::Battlefield),
                    make(SHROUD, SeatId(0), Zone::Battlefield),
                    make(HEXPROOF, SeatId(0), Zone::Battlefield),
                    make(CREATURE, SeatId(0), Zone::Graveyard),
                ],
            },
        )
        .unwrap();
        let bf = state.objects_in(SeatId(0), Zone::Battlefield).to_vec();
        let clean = state.card(bf[0]).unwrap().reference();
        let with_fate = state.card(bf[1]).unwrap().reference();
        let shrouded = state.card(bf[2]).unwrap().reference();
        let hexproofed = state.card(bf[3]).unwrap().reference();
        let gy_id = state.objects_in(SeatId(0), Zone::Graveyard)[0];
        let gy = state.card(gy_id).unwrap().reference();
        state.add_counters(with_fate, "fate", 1).unwrap();

        let self_ctx = TargetContext {
            actor: SeatId(0),
            source: None,
            source_stack: None,
        };
        let opp_ctx = TargetContext {
            actor: SeatId(1),
            source: None,
            source_stack: None,
        };

        // OpponentPlayer excludes self, allows opponent.
        assert!(!target_is_legal(
            &state,
            &catalog,
            self_ctx,
            &TargetRequirement::OpponentPlayer,
            &Target::Player { seat: SeatId(0) },
        )
        .unwrap());
        assert!(target_is_legal(
            &state,
            &catalog,
            self_ctx,
            &TargetRequirement::OpponentPlayer,
            &Target::Player { seat: SeatId(1) },
        )
        .unwrap());

        // Shroud blocks everyone; hexproof blocks only opponents.
        assert!(!target_is_legal(
            &state,
            &catalog,
            self_ctx,
            &TargetRequirement::Creature,
            &Target::Object { object: shrouded },
        )
        .unwrap());
        assert!(target_is_legal(
            &state,
            &catalog,
            self_ctx,
            &TargetRequirement::Creature,
            &Target::Object { object: hexproofed },
        )
        .unwrap());
        assert!(!target_is_legal(
            &state,
            &catalog,
            opp_ctx,
            &TargetRequirement::Creature,
            &Target::Object { object: hexproofed },
        )
        .unwrap());

        // Counter absence evaluated directly against live card counters.
        let no_fate = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                counter_absence: Some("fate".into()),
                ..ObjectPredicate::default()
            },
        };
        assert!(target_is_legal(
            &state,
            &catalog,
            self_ctx,
            &no_fate,
            &Target::Object { object: clean },
        )
        .unwrap());
        assert!(!target_is_legal(
            &state,
            &catalog,
            self_ctx,
            &no_fate,
            &Target::Object { object: with_fate },
        )
        .unwrap());

        // Mana value checked consistently for both battlefield predicate and OwnGraveyard cap.
        let mv2 = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                mana_value: Some(ManaValueFilter::Equal(2)),
                ..ObjectPredicate::default()
            },
        };
        assert!(target_is_legal(
            &state,
            &catalog,
            self_ctx,
            &mv2,
            &Target::Object { object: clean },
        )
        .unwrap());
        assert!(target_is_legal(
            &state,
            &catalog,
            self_ctx,
            &TargetRequirement::OwnGraveyard {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    ..ObjectPredicate::default()
                },
                maximum_mana_value: Some(2),
            },
            &Target::Object { object: gy },
        )
        .unwrap());
        assert!(!target_is_legal(
            &state,
            &catalog,
            self_ctx,
            &TargetRequirement::OwnGraveyard {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    ..ObjectPredicate::default()
                },
                maximum_mana_value: Some(1),
            },
            &Target::Object { object: gy },
        )
        .unwrap());
    }

    #[test]
    fn ward_trigger_candidates_emit_once_only_for_opposing_ward_permanents() {
        use crate::game::artifacts::continuous::ContinuousModifier;
        use crate::game::layers::Modifier;

        const WARD_BARE: &str = "30000000-0000-0000-0000-000000000020";
        const WARD_AUTHORED: &str = "30000000-0000-0000-0000-000000000021";

        let mut authored = fixture_creature(WARD_AUTHORED, "AuthoredWard", 2, vec![Keyword::Ward]);
        authored.abilities.push(fixture_ability(
            format!("{WARD_AUTHORED}:ward"),
            AbilityKind::QualifiedContinuous {
                modifier: QualifiedContinuousModifier {
                    base: ContinuousModifier {
                        recipients: RecipientBinding::SourceObject {
                            predicate: ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                types_all: vec![CardType::Creature],
                                ..ObjectPredicate::default()
                            },
                        },
                        modifier: Modifier {
                            power: 0,
                            toughness: 0,
                            keywords: Vec::new(),
                        },
                    },
                    condition: None,
                    quantity: None,
                    exclude_recipient_from_quantity: false,
                    recipient_quantity: None,
                    protection: Vec::new(),
                    declaration_rules: Vec::new(),
                    form: None,
                    form_changes: Vec::new(),
                    hexproof_from: Vec::new(),
                    hexproof_from_qualities: Vec::new(),
                    granted_abilities: vec![
                        GrantedAbility::WardGeneric { mana_cost: 3 },
                        GrantedAbility::WardLife { life: 2 },
                        GrantedAbility::WardSacrificePermanent,
                    ],
                    all_creature_types: false,
                    leveler_bands: None,
                },
            },
            Vec::new(),
            Vec::new(),
        ));

        let catalog = fixture_catalog_v6(vec![
            fixture_creature(CREATURE, "Vanilla", 1, Vec::new()),
            fixture_creature(WARD_BARE, "BareWard", 1, vec![Keyword::Ward]),
            authored,
        ])
        .unwrap();
        let make = |def: &str, owner: SeatId, zone: Zone| FixtureCard {
            definition: def.into(),
            owner,
            controller: owner,
            zone,
            tapped: false,
            commander: false,
        };
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "ward-hook".into(),
                seed: 1,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    make(CREATURE, SeatId(1), Zone::Battlefield),
                    make(CREATURE, SeatId(1), Zone::Hand),
                    make(CREATURE, SeatId(1), Zone::Hand),
                    make(WARD_BARE, SeatId(1), Zone::Battlefield),
                    make(WARD_AUTHORED, SeatId(1), Zone::Battlefield),
                    make(WARD_AUTHORED, SeatId(1), Zone::Hand),
                ],
            },
        )
        .unwrap();
        let opp_bf: Vec<ObjectRef> = state
            .objects_in(SeatId(1), Zone::Battlefield)
            .iter()
            .map(|id| state.card(*id).unwrap().reference())
            .collect();
        let [vanilla, bare_ward, authored_up] = opp_bf.as_slice() else {
            panic!("expected three face-up opposing battlefield cards");
        };
        let opp_hand: Vec<ObjectRef> = state
            .objects_in(SeatId(1), Zone::Hand)
            .iter()
            .map(|id| state.card(*id).unwrap().reference())
            .collect();
        let [disguised_h, cloaked_h, morphed_authored_h] = opp_hand.as_slice() else {
            panic!("expected three cards to enter face down");
        };
        let disguised = &state
            .move_object(*disguised_h, Zone::Battlefield, Some(SeatId(1)))
            .unwrap();
        let cloaked = &state
            .move_object(*cloaked_h, Zone::Battlefield, Some(SeatId(1)))
            .unwrap();
        let morphed_authored = &state
            .move_object(*morphed_authored_h, Zone::Battlefield, Some(SeatId(1)))
            .unwrap();
        let ward_two_cost = ManaCost {
            generic: 2,
            colored: [0; 6],
        };
        state
            .install_face_down_form(&catalog, *disguised, FaceDownForm::Disguise, Some(ward_two_cost))
            .unwrap();
        state
            .install_face_down_form(&catalog, *cloaked, FaceDownForm::Cloak, None)
            .unwrap();
        state
            .install_face_down_form(
                &catalog,
                *morphed_authored,
                FaceDownForm::Morph,
                Some(ward_two_cost),
            )
            .unwrap();

        // Plain face-up creature and bare Keyword::Ward without authored cost emit no trigger.
        assert!(ward_trigger_candidates(
            &state,
            &catalog,
            SeatId(0),
            &[
                Target::Object { object: *vanilla },
                Target::Object { object: *bare_ward },
                Target::Object {
                    object: *morphed_authored,
                },
            ],
        )
        .is_empty());

        // Own Disguise/Cloak/authored permanents never trigger Ward.
        assert!(ward_trigger_candidates(
            &state,
            &catalog,
            SeatId(1),
            &[
                Target::Object { object: *disguised },
                Target::Object { object: *cloaked },
                Target::Object {
                    object: *authored_up,
                },
            ],
        )
        .is_empty());

        // Disguise and Cloak emit Ward {2} once per targeted permanent even when duplicated.
        assert_eq!(
            ward_trigger_candidates(
                &state,
                &catalog,
                SeatId(0),
                &[
                    Target::Object { object: *disguised },
                    Target::Object { object: *disguised },
                    Target::Object { object: *cloaked },
                ],
            ),
            vec![
                WardTriggerCandidate {
                    permanent: *disguised,
                    controller: SeatId(1),
                    cost: WardCost::Mana(ward_two_cost),
                },
                WardTriggerCandidate {
                    permanent: *cloaked,
                    controller: SeatId(1),
                    cost: WardCost::Mana(ward_two_cost),
                },
            ]
        );

        // Authored unconditional SourceObject Ward grants emit exact typed costs.
        assert_eq!(
            ward_trigger_candidates(
                &state,
                &catalog,
                SeatId(0),
                &[
                    Target::Object {
                        object: *authored_up,
                    },
                    Target::Object {
                        object: *authored_up,
                    },
                ],
            ),
            vec![
                WardTriggerCandidate {
                    permanent: *authored_up,
                    controller: SeatId(1),
                    cost: WardCost::Mana(ManaCost {
                        generic: 3,
                        colored: [0; 6],
                    }),
                },
                WardTriggerCandidate {
                    permanent: *authored_up,
                    controller: SeatId(1),
                    cost: WardCost::PayLife(2),
                },
                WardTriggerCandidate {
                    permanent: *authored_up,
                    controller: SeatId(1),
                    cost: WardCost::SacrificePermanent,
                },
            ]
        );
    }

    fn fixture_card_of_type(
        id: &str,
        name: &str,
        card_types: Vec<CardType>,
        generic: u16,
        colors: Vec<ManaColor>,
        keywords: Vec<Keyword>,
    ) -> CardDefinition {
        let mut def = fixture_creature(id, name, generic, keywords);
        let mut colored = [0u16; 6];
        for &color in &colors {
            colored[color.index()] = 1;
        }
        def.card_types = card_types;
        def.colors = colors.clone();
        def.color_identity = colors;
        def.mana_cost = Some(ManaCost { generic, colored });
        def.power = None;
        def.toughness = None;
        if def.card_types.contains(&CardType::Planeswalker) {
            def.abilities.push(fixture_ability(
                format!("{id}:entry:loyalty"),
                AbilityKind::Entry {
                    rule: EntryRule::IntrinsicCounter {
                        counter: CounterKind::Loyalty,
                        amount: 3,
                        required_type: Some(IntrinsicCounterType::Planeswalker),
                    },
                },
                Vec::new(),
                Vec::new(),
            ));
        } else if def.card_types.contains(&CardType::Battle) {
            def.abilities.push(fixture_ability(
                format!("{id}:entry:defense"),
                AbilityKind::Entry {
                    rule: EntryRule::IntrinsicCounter {
                        counter: CounterKind::Defense,
                        amount: 4,
                        required_type: Some(IntrinsicCounterType::Battle),
                    },
                },
                Vec::new(),
                Vec::new(),
            ));
        }
        def
    }

    #[test]
    fn expanded_target_requirements_and_protection_qualities_execute() {
        let pw_id = "30000000-0000-0000-0000-000000000010";
        let battle_id = "30000000-0000-0000-0000-000000000011";
        let artifact_id = "30000000-0000-0000-0000-000000000012";
        let ward_id = "30000000-0000-0000-0000-000000000013";
        let catalog = fixture_catalog_v6(vec![
            fixture_creature(CREATURE, "Vanilla", 1, Vec::new()),
            fixture_card_of_type(
                pw_id,
                "Walker",
                vec![CardType::Planeswalker],
                2,
                vec![ManaColor::Blue],
                Vec::new(),
            ),
            fixture_card_of_type(
                battle_id,
                "Siege",
                vec![CardType::Battle],
                3,
                vec![ManaColor::Red],
                Vec::new(),
            ),
            fixture_card_of_type(
                artifact_id,
                "Relic",
                vec![CardType::Artifact],
                1,
                Vec::new(),
                Vec::new(),
            ),
            fixture_creature(ward_id, "Warded", 1, vec![Keyword::Ward]),
        ])
        .unwrap();
        let make = |def: &str, owner: SeatId, zone: Zone| FixtureCard {
            definition: def.into(),
            owner,
            controller: owner,
            zone,
            tapped: false,
            commander: false,
        };
        let state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "targets-w32".into(),
                seed: 2,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    make(CREATURE, SeatId(0), Zone::Battlefield),
                    make(pw_id, SeatId(0), Zone::Battlefield),
                    make(battle_id, SeatId(0), Zone::Battlefield),
                    make(ward_id, SeatId(1), Zone::Battlefield),
                    make(CREATURE, SeatId(1), Zone::Graveyard),
                    make(artifact_id, SeatId(1), Zone::Exile),
                ],
            },
        )
        .unwrap();
        let a_bf = state.objects_in(SeatId(0), Zone::Battlefield);
        let creature = state.card(a_bf[0]).unwrap().reference();
        let pw = state.card(a_bf[1]).unwrap().reference();
        let battle = state.card(a_bf[2]).unwrap().reference();
        let warded = state
            .card(state.objects_in(SeatId(1), Zone::Battlefield)[0])
            .unwrap()
            .reference();
        let opp_gy = state
            .card(state.objects_in(SeatId(1), Zone::Graveyard)[0])
            .unwrap()
            .reference();
        let opp_exile = state
            .card(state.objects_in(SeatId(1), Zone::Exile)[0])
            .unwrap()
            .reference();
        let ctx = TargetContext {
            actor: SeatId(0),
            source: Some(creature),
            source_stack: None,
        };

        // TargetController accepts live seats and rejects objects.
        assert!(target_is_legal(
            &state,
            &catalog,
            ctx,
            &TargetRequirement::TargetController,
            &Target::Player { seat: SeatId(1) },
        )
        .unwrap());
        assert!(!target_is_legal(
            &state,
            &catalog,
            ctx,
            &TargetRequirement::TargetController,
            &Target::Object { object: creature },
        )
        .unwrap());

        // Planeswalker, Battle, CreatureOrPlaneswalker.
        assert!(target_is_legal(
            &state,
            &catalog,
            ctx,
            &TargetRequirement::Planeswalker,
            &Target::Object { object: pw },
        )
        .unwrap());
        assert!(!target_is_legal(
            &state,
            &catalog,
            ctx,
            &TargetRequirement::Planeswalker,
            &Target::Object { object: creature },
        )
        .unwrap());
        assert!(target_is_legal(
            &state,
            &catalog,
            ctx,
            &TargetRequirement::Battle,
            &Target::Object { object: battle },
        )
        .unwrap());
        assert!(target_is_legal(
            &state,
            &catalog,
            ctx,
            &TargetRequirement::CreatureOrPlaneswalker,
            &Target::Object { object: creature },
        )
        .unwrap());
        assert!(target_is_legal(
            &state,
            &catalog,
            ctx,
            &TargetRequirement::CreatureOrPlaneswalker,
            &Target::Object { object: pw },
        )
        .unwrap());
        assert!(!target_is_legal(
            &state,
            &catalog,
            ctx,
            &TargetRequirement::CreatureOrPlaneswalker,
            &Target::Object { object: battle },
        )
        .unwrap());

        // AnyGraveyard accepts opponent's graveyard and enforces maximum_mana_value.
        let any_gy = TargetRequirement::AnyGraveyard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                ..ObjectPredicate::default()
            },
            maximum_mana_value: Some(2),
        };
        assert!(target_is_legal(
            &state,
            &catalog,
            ctx,
            &any_gy,
            &Target::Object { object: opp_gy },
        )
        .unwrap());
        let any_gy_low = TargetRequirement::AnyGraveyard {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                ..ObjectPredicate::default()
            },
            maximum_mana_value: Some(1),
        };
        assert!(!target_is_legal(
            &state,
            &catalog,
            ctx,
            &any_gy_low,
            &Target::Object { object: opp_gy },
        )
        .unwrap());

        // Exile accepts face-up exiled objects and rejects battlefield objects.
        let exile_req = TargetRequirement::Exile {
            predicate: ObjectPredicate {
                zones: vec![Zone::Exile],
                ..ObjectPredicate::default()
            },
        };
        assert!(target_is_legal(
            &state,
            &catalog,
            ctx,
            &exile_req,
            &Target::Object { object: opp_exile },
        )
        .unwrap());
        assert!(!target_is_legal(
            &state,
            &catalog,
            ctx,
            &exile_req,
            &Target::Object { object: creature },
        )
        .unwrap());

        // StackSpellOrAbility rejects non-stack targets.
        assert!(!target_is_legal(
            &state,
            &catalog,
            ctx,
            &TargetRequirement::StackSpellOrAbility {
                exclude_self: true,
                predicate: None,
            },
            &Target::Object { object: creature },
        )
        .unwrap());

        // CR 702.21a: Ward does not prevent targeting legality.
        assert!(target_is_legal(
            &state,
            &catalog,
            ctx,
            &TargetRequirement::Creature,
            &Target::Object { object: warded },
        )
        .unwrap());

        // Hexproof from quality helper blocks matching opposing sources only.
        let frame = CharacteristicRead::new(&state, &catalog);
        let creature_facts = frame.current(creature).unwrap().unwrap();
        let artifact_facts = frame.current(opp_exile).unwrap().unwrap();
        assert!(hexproof_from_qualities_block(
            &[HexproofQuality::CardType {
                card_type: CardType::Creature
            }],
            SeatId(1),
            SeatId(0),
            Some(&creature_facts),
        )
        .unwrap());
        assert!(!hexproof_from_qualities_block(
            &[HexproofQuality::CardType {
                card_type: CardType::Creature
            }],
            SeatId(0),
            SeatId(0),
            Some(&creature_facts),
        )
        .unwrap());
        assert!(hexproof_from_qualities_block(
            &[HexproofQuality::Colorless],
            SeatId(1),
            SeatId(0),
            Some(&artifact_facts),
        )
        .unwrap());
        assert_eq!(
            hexproof_from_qualities_block(
                &[HexproofQuality::Multicolored],
                SeatId(1),
                SeatId(0),
                None,
            )
            .unwrap_err()
            .code,
            ErrorCode::UnsupportedCapability
        );
    }

    #[test]
    fn protection_legality_uses_full_source_facts_and_everything() {
        use crate::game::artifacts::continuous::ContinuousModifier;
        use crate::game::artifacts::protection::{ProtectionPredicate, ProtectionSupertype};
        use crate::game::layers::Modifier;

        const DRAGON_SRC: &str = "30000000-0000-0000-0000-000000000030";
        const PRO_DRAGON: &str = "30000000-0000-0000-0000-000000000031";
        const PRO_BASIC: &str = "30000000-0000-0000-0000-000000000032";
        const PRO_EVERYTHING: &str = "30000000-0000-0000-0000-000000000033";
        const BASIC_LAND: &str = "30000000-0000-0000-0000-000000000034";

        let with_protection = |id: &str, name: &str, protection: Vec<ProtectionQuality>| {
            let mut def = fixture_creature(id, name, 1, Vec::new());
            def.abilities.push(fixture_ability(
                format!("{id}:pro"),
                AbilityKind::QualifiedContinuous {
                    modifier: QualifiedContinuousModifier {
                        base: ContinuousModifier {
                            recipients: RecipientBinding::SourceObject {
                                predicate: ObjectPredicate {
                                    zones: vec![Zone::Battlefield],
                                    types_all: vec![CardType::Creature],
                                    ..ObjectPredicate::default()
                                },
                            },
                            modifier: Modifier {
                                power: 0,
                                toughness: 0,
                                keywords: Vec::new(),
                            },
                        },
                        condition: None,
                        quantity: None,
                        exclude_recipient_from_quantity: false,
                        recipient_quantity: None,
                        protection,
                        declaration_rules: Vec::new(),
                        form: None,
                        form_changes: Vec::new(),
                        hexproof_from: Vec::new(),
                        hexproof_from_qualities: Vec::new(),
                        granted_abilities: Vec::new(),
                        all_creature_types: false,
                        leveler_bands: None,
                    },
                },
                Vec::new(),
                Vec::new(),
            ));
            def
        };

        let mut dragon = fixture_creature(DRAGON_SRC, "Dragon", 3, Vec::new());
        dragon.subtypes = vec!["dragon".into()];
        let mut basic_land =
            fixture_card_of_type(BASIC_LAND, "Forest", vec![CardType::Land], 0, Vec::new(), Vec::new());
        basic_land.basic = true;
        basic_land.mana_cost = None;
        basic_land.color_identity = vec![ManaColor::Green];
        basic_land.abilities = vec![fixture_ability(
            format!("{BASIC_LAND}:mana"),
            AbilityKind::Activated {
                activation: ActivationSpec::from_v1(ManaColor::Green),
            },
            Vec::new(),
            Vec::new(),
        )];

        let catalog = fixture_catalog_v6(vec![
            fixture_creature(CREATURE, "Bear", 1, Vec::new()),
            dragon,
            basic_land,
            with_protection(
                PRO_DRAGON,
                "ProDragon",
                vec![ProtectionQuality::Predicate(Box::new(ProtectionPredicate {
                    subtypes_all: vec!["dragon".into()],
                    ..Default::default()
                }))],
            ),
            with_protection(
                PRO_BASIC,
                "ProBasic",
                vec![ProtectionQuality::Predicate(Box::new(ProtectionPredicate {
                    supertypes_all: vec![ProtectionSupertype::Basic],
                    ..Default::default()
                }))],
            ),
            with_protection(
                PRO_EVERYTHING,
                "ProEverything",
                vec![ProtectionQuality::Everything],
            ),
        ])
        .unwrap();
        let make = |def: &str, owner: SeatId| FixtureCard {
            definition: def.into(),
            owner,
            controller: owner,
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        };
        let state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "targets-pro-full".into(),
                seed: 3,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    make(CREATURE, SeatId(0)),
                    make(DRAGON_SRC, SeatId(0)),
                    make(BASIC_LAND, SeatId(0)),
                    make(PRO_DRAGON, SeatId(1)),
                    make(PRO_BASIC, SeatId(1)),
                    make(PRO_EVERYTHING, SeatId(1)),
                ],
            },
        )
        .unwrap();
        let a_bf: Vec<ObjectRef> = state
            .objects_in(SeatId(0), Zone::Battlefield)
            .iter()
            .map(|id| state.card(*id).unwrap().reference())
            .collect();
        let b_bf: Vec<ObjectRef> = state
            .objects_in(SeatId(1), Zone::Battlefield)
            .iter()
            .map(|id| state.card(*id).unwrap().reference())
            .collect();
        let [bear_src, dragon_src, basic_src] = a_bf.as_slice() else {
            panic!("expected three sources");
        };
        let [pro_dragon, pro_basic, pro_everything] = b_bf.as_slice() else {
            panic!("expected three targets");
        };

        let ctx = |source: Option<ObjectRef>| TargetContext {
            actor: SeatId(0),
            source,
            source_stack: None,
        };

        // Subtype protection blocks dragon source, allows non-dragon creature.
        assert!(!target_is_legal(
            &state,
            &catalog,
            ctx(Some(*dragon_src)),
            &TargetRequirement::Creature,
            &Target::Object { object: *pro_dragon },
        )
        .unwrap());
        assert!(target_is_legal(
            &state,
            &catalog,
            ctx(Some(*bear_src)),
            &TargetRequirement::Creature,
            &Target::Object { object: *pro_dragon },
        )
        .unwrap());

        // Basic supertype protection blocks basic land source, allows non-basic creature.
        assert!(!target_is_legal(
            &state,
            &catalog,
            ctx(Some(*basic_src)),
            &TargetRequirement::Creature,
            &Target::Object { object: *pro_basic },
        )
        .unwrap());
        assert!(target_is_legal(
            &state,
            &catalog,
            ctx(Some(*bear_src)),
            &TargetRequirement::Creature,
            &Target::Object { object: *pro_basic },
        )
        .unwrap());

        // Protection from everything blocks even when source facts are absent (CR 702.16j).
        assert!(!target_is_legal(
            &state,
            &catalog,
            ctx(None),
            &TargetRequirement::Creature,
            &Target::Object {
                object: *pro_everything
            },
        )
        .unwrap());
    }

    #[test]
    fn matches_object_predicate_evaluates_live_token_and_basic_supertype() {
        const TOKEN_MAKER: &str = "30000000-0000-0000-0000-000000000040";
        let token_id = format!("token:{TOKEN_MAKER}:spell:0");
        const BASIC_LAND: &str = "30000000-0000-0000-0000-000000000041";
        const NONBASIC_LAND: &str = "30000000-0000-0000-0000-000000000042";

        let bear = fixture_creature(CREATURE, "Bear", 1, Vec::new());
        let mut token_maker = fixture_card_of_type(
            TOKEN_MAKER,
            "Make Saproling",
            vec![CardType::Sorcery],
            1,
            vec![ManaColor::Green],
            Vec::new(),
        );
        token_maker.abilities = vec![fixture_ability(
            format!("{TOKEN_MAKER}:spell"),
            AbilityKind::Spell,
            Vec::new(),
            vec![Operation::CreateToken {
                token: token_id.clone(),
                count: 1,
                recipient: None,
                tapped: false,
                attacking: false,
                cleanup: None,
            }],
        )];
        let token_def = TokenDefinition {
            id: token_id.clone(),
            parent_card: TOKEN_MAKER.into(),
            parent_ability: format!("{TOKEN_MAKER}:spell"),
            instruction_path: None,
            definition_sha256: String::new(),
            name: "Saproling".into(),
            card_types: vec![CardType::Creature],
            subtypes: vec!["saproling".into()],
            colors: vec![ManaColor::Green],
            power: Some(2),
            toughness: Some(2),
            keywords: Vec::new(),
            abilities: Vec::new(),
            legendary: false,
        };
        let mut basic_land =
            fixture_card_of_type(BASIC_LAND, "Plains", vec![CardType::Land], 0, Vec::new(), Vec::new());
        basic_land.basic = true;
        basic_land.mana_cost = None;
        basic_land.color_identity = vec![ManaColor::White];
        basic_land.abilities = vec![fixture_ability(
            format!("{BASIC_LAND}:mana"),
            AbilityKind::Activated {
                activation: ActivationSpec::from_v1(ManaColor::White),
            },
            Vec::new(),
            Vec::new(),
        )];
        let mut nonbasic_land =
            fixture_card_of_type(NONBASIC_LAND, "Wastes Town", vec![CardType::Land], 0, Vec::new(), Vec::new());
        nonbasic_land.mana_cost = None;
        nonbasic_land.abilities = vec![fixture_ability(
            format!("{NONBASIC_LAND}:mana"),
            AbilityKind::Activated {
                activation: ActivationSpec::from_v1(ManaColor::Colorless),
            },
            Vec::new(),
            Vec::new(),
        )];

        let catalog = fixture_catalog_v6_with_tokens(
            vec![bear, token_maker, basic_land, nonbasic_land],
            vec![token_def],
        )
        .unwrap();
        let make = |def: &str| FixtureCard {
            definition: def.into(),
            owner: SeatId(0),
            controller: SeatId(0),
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        };
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "targets-live-predicates".into(),
                seed: 4,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![make(CREATURE), make(BASIC_LAND), make(NONBASIC_LAND)],
            },
        )
        .unwrap();
        let bf: Vec<ObjectRef> = state
            .objects_in(SeatId(0), Zone::Battlefield)
            .iter()
            .map(|id| state.card(*id).unwrap().reference())
            .collect();
        let [nontoken, basic, nonbasic] = bf.as_slice() else {
            panic!("expected three battlefield cards");
        };
        let token = state.create_token(token_id, SeatId(0)).unwrap();
        let ctx = TargetContext {
            actor: SeatId(0),
            source: None,
            source_stack: None,
        };

        let only_token = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                token: Some(true),
                ..ObjectPredicate::default()
            },
        };
        let only_nontoken = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                token: Some(false),
                ..ObjectPredicate::default()
            },
        };
        assert!(target_is_legal(&state, &catalog, ctx, &only_token, &Target::Object { object: token }).unwrap());
        assert!(!target_is_legal(&state, &catalog, ctx, &only_token, &Target::Object { object: *nontoken }).unwrap());
        assert!(target_is_legal(&state, &catalog, ctx, &only_nontoken, &Target::Object { object: *nontoken }).unwrap());
        assert!(!target_is_legal(&state, &catalog, ctx, &only_nontoken, &Target::Object { object: token }).unwrap());

        let nonbasic_req = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Land],
                supertypes_none: vec!["basic".into()],
                ..ObjectPredicate::default()
            },
        };
        let basic_req = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Land],
                supertypes_all: vec!["basic".into()],
                ..ObjectPredicate::default()
            },
        };
        assert!(target_is_legal(&state, &catalog, ctx, &nonbasic_req, &Target::Object { object: *nonbasic }).unwrap());
        assert!(!target_is_legal(&state, &catalog, ctx, &nonbasic_req, &Target::Object { object: *basic }).unwrap());
        assert!(target_is_legal(&state, &catalog, ctx, &basic_req, &Target::Object { object: *basic }).unwrap());
        assert!(!target_is_legal(&state, &catalog, ctx, &basic_req, &Target::Object { object: *nonbasic }).unwrap());

        // `any_of` branch carrying live `token` filter evaluates faithfully.
        let any_of_token = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                any_of: vec![ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    token: Some(true),
                    ..ObjectPredicate::default()
                }],
                ..ObjectPredicate::default()
            },
        };
        assert!(target_is_legal(&state, &catalog, ctx, &any_of_token, &Target::Object { object: token }).unwrap());
        assert!(!target_is_legal(&state, &catalog, ctx, &any_of_token, &Target::Object { object: *nontoken }).unwrap());
    }

    #[test]
    fn player_or_planeswalker_and_opponent_player_or_planeswalker_legality_and_candidates() {
        const PW_ID: &str = "30000000-0000-0000-0000-000000000050";
        const BATTLE_ID: &str = "30000000-0000-0000-0000-000000000051";

        let catalog = fixture_catalog_v6(vec![
            fixture_creature(CREATURE, "Bear", 1, Vec::new()),
            fixture_card_of_type(
                PW_ID,
                "Walker",
                vec![CardType::Planeswalker],
                2,
                vec![ManaColor::Blue],
                Vec::new(),
            ),
            fixture_card_of_type(
                BATTLE_ID,
                "Siege",
                vec![CardType::Battle],
                3,
                vec![ManaColor::Red],
                Vec::new(),
            ),
        ])
        .unwrap();
        let make = |def: &str, owner: SeatId| FixtureCard {
            definition: def.into(),
            owner,
            controller: owner,
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        };
        let state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "targets-player-or-pw".into(),
                seed: 5,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    make(CREATURE, SeatId(0)),
                    make(PW_ID, SeatId(0)),
                    make(BATTLE_ID, SeatId(0)),
                    make(PW_ID, SeatId(1)),
                ],
            },
        )
        .unwrap();
        let a_bf: Vec<ObjectRef> = state
            .objects_in(SeatId(0), Zone::Battlefield)
            .iter()
            .map(|id| state.card(*id).unwrap().reference())
            .collect();
        let [creature, own_pw, battle] = a_bf.as_slice() else {
            panic!("expected three seat 0 permanents");
        };
        let opp_pw = state
            .card(state.objects_in(SeatId(1), Zone::Battlefield)[0])
            .unwrap()
            .reference();
        let ctx = TargetContext {
            actor: SeatId(0),
            source: None,
            source_stack: None,
        };
        let frame = CharacteristicRead::new(&state, &catalog);

        // PlayerOrPlaneswalker accepts self, opponent, and any planeswalker; rejects creature/battle.
        let pop = TargetRequirement::PlayerOrPlaneswalker;
        assert!(target_is_legal(&state, &catalog, ctx, &pop, &Target::Player { seat: SeatId(0) }).unwrap());
        assert!(target_is_legal(&state, &catalog, ctx, &pop, &Target::Player { seat: SeatId(1) }).unwrap());
        assert!(target_is_legal(&state, &catalog, ctx, &pop, &Target::Object { object: *own_pw }).unwrap());
        assert!(target_is_legal(&state, &catalog, ctx, &pop, &Target::Object { object: opp_pw }).unwrap());
        assert!(!target_is_legal(&state, &catalog, ctx, &pop, &Target::Object { object: *creature }).unwrap());
        assert!(!target_is_legal(&state, &catalog, ctx, &pop, &Target::Object { object: *battle }).unwrap());
        let pop_candidates = group_candidates(&frame, ctx, None, &pop).unwrap();
        assert_eq!(
            pop_candidates,
            vec![
                Target::Player { seat: SeatId(0) },
                Target::Player { seat: SeatId(1) },
                Target::Object { object: *own_pw },
                Target::Object { object: opp_pw },
            ]
        );

        // OpponentPlayerOrPlaneswalker rejects self and non-planeswalkers; accepts opponent and planeswalkers.
        let opp_pop = TargetRequirement::OpponentPlayerOrPlaneswalker;
        assert!(!target_is_legal(&state, &catalog, ctx, &opp_pop, &Target::Player { seat: SeatId(0) }).unwrap());
        assert!(target_is_legal(&state, &catalog, ctx, &opp_pop, &Target::Player { seat: SeatId(1) }).unwrap());
        assert!(target_is_legal(&state, &catalog, ctx, &opp_pop, &Target::Object { object: *own_pw }).unwrap());
        assert!(target_is_legal(&state, &catalog, ctx, &opp_pop, &Target::Object { object: opp_pw }).unwrap());
        assert!(!target_is_legal(&state, &catalog, ctx, &opp_pop, &Target::Object { object: *creature }).unwrap());
        assert!(!target_is_legal(&state, &catalog, ctx, &opp_pop, &Target::Object { object: *battle }).unwrap());
        let opp_pop_candidates = group_candidates(&frame, ctx, None, &opp_pop).unwrap();
        assert_eq!(
            opp_pop_candidates,
            vec![
                Target::Player { seat: SeatId(1) },
                Target::Object { object: *own_pw },
                Target::Object { object: opp_pw },
            ]
        );
    }

    #[test]
    fn matches_object_predicate_evaluates_live_tapped_and_state_predicate_fields() {
        use crate::game::artifacts::{AuraEnchant, ObjectStatePredicate};
        use crate::game::state::AttachmentTarget;

        const EQUIP_ID: &str = "30000000-0000-0000-0000-000000000060";
        const AURA_ID: &str = "30000000-0000-0000-0000-000000000061";

        let mut equipment = fixture_card_of_type(
            EQUIP_ID,
            "Blade",
            vec![CardType::Artifact],
            1,
            Vec::new(),
            Vec::new(),
        );
        equipment.subtypes = vec!["equipment".into()];

        let enchant = AuraEnchant {
            ability: format!("{AURA_ID}:static:front:n1"),
            predicate: Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                exclude_source: true,
                ..ObjectPredicate::default()
            }),
            player: None,
        };
        let mut aura = fixture_card_of_type(
            AURA_ID,
            "Blessing",
            vec![CardType::Enchantment],
            1,
            vec![ManaColor::White],
            Vec::new(),
        );
        aura.subtypes = vec!["aura".into()];
        aura.abilities = vec![fixture_ability(
            format!("{AURA_ID}:spell"),
            AbilityKind::Spell,
            vec![enchant.target_requirement()],
            Vec::new(),
        )];
        aura.aura_enchant = Some(enchant);

        let catalog = fixture_catalog_v6(vec![
            fixture_creature(CREATURE, "Bear", 1, Vec::new()),
            equipment,
            aura,
        ])
        .unwrap();
        let make = |def: &str, tapped: bool| FixtureCard {
            definition: def.into(),
            owner: SeatId(0),
            controller: SeatId(0),
            zone: Zone::Battlefield,
            tapped,
            commander: false,
        };
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "targets-live-state-predicates".into(),
                seed: 6,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    make(CREATURE, false),
                    make(CREATURE, true),
                    make(EQUIP_ID, false),
                    make(AURA_ID, false),
                ],
            },
        )
        .unwrap();
        let bf: Vec<ObjectRef> = state
            .objects_in(SeatId(0), Zone::Battlefield)
            .iter()
            .map(|id| state.card(*id).unwrap().reference())
            .collect();
        let [clean, adorned, blade, blessing] = bf.as_slice() else {
            panic!("expected four battlefield permanents");
        };

        state.scheduler.turn.number = 2;
        state.object_mut(*adorned).unwrap().entered_on = 2;
        state.object_mut(*clean).unwrap().entered_on = 1;
        state.add_counters(*adorned, "+1/+1", 1).unwrap();
        state.object_mut(*adorned).unwrap().attachments.insert(*blade);
        state.object_mut(*adorned).unwrap().attachments.insert(*blessing);
        state.object_mut(*blade).unwrap().attached_to = Some(AttachmentTarget::Object(*adorned));
        state.object_mut(*blessing).unwrap().attached_to = Some(AttachmentTarget::Object(*adorned));

        let ctx = TargetContext {
            actor: SeatId(0),
            source: None,
            source_stack: None,
        };

        let tapped_req = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                tapped: Some(true),
                ..ObjectPredicate::default()
            },
        };
        assert!(target_is_legal(&state, &catalog, ctx, &tapped_req, &Target::Object { object: *adorned }).unwrap());
        assert!(!target_is_legal(&state, &catalog, ctx, &tapped_req, &Target::Object { object: *clean }).unwrap());

        let entered_req = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                state_predicate: Some(ObjectStatePredicate {
                    entered_this_turn: Some(true),
                    ..ObjectStatePredicate::default()
                }),
                ..ObjectPredicate::default()
            },
        };
        assert!(target_is_legal(&state, &catalog, ctx, &entered_req, &Target::Object { object: *adorned }).unwrap());
        assert!(!target_is_legal(&state, &catalog, ctx, &entered_req, &Target::Object { object: *clean }).unwrap());

        let counter_req = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                state_predicate: Some(ObjectStatePredicate {
                    has_any_counter: Some(true),
                    counter_absence: Some("stun".into()),
                    ..ObjectStatePredicate::default()
                }),
                ..ObjectPredicate::default()
            },
        };
        assert!(target_is_legal(&state, &catalog, ctx, &counter_req, &Target::Object { object: *adorned }).unwrap());
        assert!(!target_is_legal(&state, &catalog, ctx, &counter_req, &Target::Object { object: *clean }).unwrap());

        let equipped_req = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                state_predicate: Some(ObjectStatePredicate {
                    equipped: Some(true),
                    ..ObjectStatePredicate::default()
                }),
                ..ObjectPredicate::default()
            },
        };
        assert!(target_is_legal(&state, &catalog, ctx, &equipped_req, &Target::Object { object: *adorned }).unwrap());
        assert!(!target_is_legal(&state, &catalog, ctx, &equipped_req, &Target::Object { object: *clean }).unwrap());

        let enchanted_req = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                state_predicate: Some(ObjectStatePredicate {
                    enchanted: Some(true),
                    ..ObjectStatePredicate::default()
                }),
                ..ObjectPredicate::default()
            },
        };
        assert!(target_is_legal(&state, &catalog, ctx, &enchanted_req, &Target::Object { object: *adorned }).unwrap());
        assert!(!target_is_legal(&state, &catalog, ctx, &enchanted_req, &Target::Object { object: *clean }).unwrap());

        // `any_of` branch carrying live `state_predicate` evaluates faithfully.
        let any_of_equipped = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                any_of: vec![ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    state_predicate: Some(ObjectStatePredicate {
                        equipped: Some(true),
                        ..ObjectStatePredicate::default()
                    }),
                    ..ObjectPredicate::default()
                }],
                ..ObjectPredicate::default()
            },
        };
        assert!(target_is_legal(&state, &catalog, ctx, &any_of_equipped, &Target::Object { object: *adorned }).unwrap());
        assert!(!target_is_legal(&state, &catalog, ctx, &any_of_equipped, &Target::Object { object: *clean }).unwrap());

        // Phased-out Equipment stops counting toward `equipped`.
        state.object_mut(*blade).unwrap().phased_out = true;
        assert!(!target_is_legal(&state, &catalog, ctx, &equipped_req, &Target::Object { object: *adorned }).unwrap());
    }

    #[test]
    fn matches_object_predicate_evaluates_commander_owner_and_exclude_attached_object() {
        use crate::game::artifacts::AuraEnchant;

        const AURA_ID: &str = "30000000-0000-0000-0000-000000000070";
        const COMMANDER_ID: &str = "30000000-0000-0000-0000-000000000071";

        let mut commander = fixture_creature(COMMANDER_ID, "Commander Bear", 1, Vec::new());
        commander.legendary = true;

        let enchant = AuraEnchant {
            ability: format!("{AURA_ID}:static:front:n1"),
            predicate: Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                exclude_source: true,
                ..ObjectPredicate::default()
            }),
            player: None,
        };
        let mut aura = fixture_card_of_type(
            AURA_ID,
            "Pride",
            vec![CardType::Enchantment],
            2,
            vec![ManaColor::White],
            Vec::new(),
        );
        aura.subtypes = vec!["aura".into()];
        aura.abilities = vec![fixture_ability(
            format!("{AURA_ID}:spell"),
            AbilityKind::Spell,
            vec![enchant.target_requirement()],
            Vec::new(),
        )];
        aura.aura_enchant = Some(enchant);

        let catalog = fixture_catalog_v6(vec![
            fixture_creature(CREATURE, "Bear", 1, Vec::new()),
            commander,
            aura,
        ])
        .unwrap();
        let make = |def: &str, owner: SeatId, controller: SeatId, commander: bool| FixtureCard {
            definition: def.into(),
            owner,
            controller,
            zone: Zone::Battlefield,
            tapped: false,
            commander,
        };
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "targets-live-commander-owner-attach".into(),
                seed: 7,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    make(COMMANDER_ID, SeatId(0), SeatId(0), true),
                    make(CREATURE, SeatId(0), SeatId(1), false),
                    make(CREATURE, SeatId(1), SeatId(0), false),
                    make(AURA_ID, SeatId(0), SeatId(0), false),
                ],
            },
        )
        .unwrap();
        let a_bf: Vec<ObjectRef> = state
            .objects_in(SeatId(0), Zone::Battlefield)
            .iter()
            .map(|id| state.card(*id).unwrap().reference())
            .collect();
        let [own_cmd, opp_controlled_by_a, pride] = a_bf.as_slice() else {
            panic!("expected three seat 0 battlefield permanents");
        };
        let b_bf: Vec<ObjectRef> = state
            .objects_in(SeatId(1), Zone::Battlefield)
            .iter()
            .map(|id| state.card(*id).unwrap().reference())
            .collect();
        let [own_stolen] = b_bf.as_slice() else {
            panic!("expected one seat 1 battlefield permanent");
        };
        state.object_mut(*own_cmd).unwrap().attachments.insert(*pride);
        state.object_mut(*pride).unwrap().attached_to = Some(AttachmentTarget::Object(*own_cmd));

        let ctx = TargetContext {
            actor: SeatId(0),
            source: Some(*pride),
            source_stack: None,
        };

        // `commander` matches live commander designation.
        let cmd_true = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                commander: Some(true),
                ..ObjectPredicate::default()
            },
        };
        let cmd_false = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                commander: Some(false),
                ..ObjectPredicate::default()
            },
        };
        assert!(target_is_legal(&state, &catalog, ctx, &cmd_true, &Target::Object { object: *own_cmd }).unwrap());
        assert!(!target_is_legal(&state, &catalog, ctx, &cmd_true, &Target::Object { object: *own_stolen }).unwrap());
        assert!(target_is_legal(&state, &catalog, ctx, &cmd_false, &Target::Object { object: *own_stolen }).unwrap());
        assert!(!target_is_legal(&state, &catalog, ctx, &cmd_false, &Target::Object { object: *own_cmd }).unwrap());

        // `owner` evaluates live card.owner independently of controller.
        let owner_you = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                owner: Some(SeatRelation::ContextController),
                ..ObjectPredicate::default()
            },
        };
        let owner_opp = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                owner: Some(SeatRelation::Opponent),
                ..ObjectPredicate::default()
            },
        };
        assert!(target_is_legal(&state, &catalog, ctx, &owner_you, &Target::Object { object: *own_stolen }).unwrap());
        assert!(!target_is_legal(&state, &catalog, ctx, &owner_you, &Target::Object { object: *opp_controlled_by_a }).unwrap());
        assert!(target_is_legal(&state, &catalog, ctx, &owner_opp, &Target::Object { object: *opp_controlled_by_a }).unwrap());
        assert!(!target_is_legal(&state, &catalog, ctx, &owner_opp, &Target::Object { object: *own_stolen }).unwrap());

        // `exclude_attached_object` rejects source's attached host and fails closed without source.
        let not_attached = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                exclude_attached_object: true,
                ..ObjectPredicate::default()
            },
        };
        assert!(!target_is_legal(&state, &catalog, ctx, &not_attached, &Target::Object { object: *own_cmd }).unwrap());
        assert!(target_is_legal(&state, &catalog, ctx, &not_attached, &Target::Object { object: *own_stolen }).unwrap());
        let no_source_ctx = TargetContext {
            actor: SeatId(0),
            source: None,
            source_stack: None,
        };
        assert!(!target_is_legal(&state, &catalog, no_source_ctx, &not_attached, &Target::Object { object: *own_stolen }).unwrap());

        // `any_of` branch carrying live `commander` evaluates faithfully.
        let any_of_cmd = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                any_of: vec![ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    commander: Some(true),
                    ..ObjectPredicate::default()
                }],
                ..ObjectPredicate::default()
            },
        };
        assert!(target_is_legal(&state, &catalog, ctx, &any_of_cmd, &Target::Object { object: *own_cmd }).unwrap());
        assert!(!target_is_legal(&state, &catalog, ctx, &any_of_cmd, &Target::Object { object: *own_stolen }).unwrap());
    }

    #[test]
    fn matches_object_predicate_evaluates_counter_minimum_and_face_down() {
        use crate::game::artifacts::ObjectStatePredicate;
        use crate::game::artifacts::object_predicate::CounterMinimumFilter;

        let catalog = fixture_catalog_v6(vec![fixture_creature(CREATURE, "Bear", 1, Vec::new())])
            .unwrap();
        let make = |owner: SeatId, zone: Zone| FixtureCard {
            definition: CREATURE.into(),
            owner,
            controller: owner,
            zone,
            tapped: false,
            commander: false,
        };
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "targets-live-counter-min-and-face-down".into(),
                seed: 7,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    make(SeatId(0), Zone::Battlefield),
                    make(SeatId(0), Zone::Battlefield),
                    make(SeatId(1), Zone::Battlefield),
                    make(SeatId(1), Zone::Hand),
                ],
            },
        )
        .unwrap();
        let a_bf: Vec<ObjectRef> = state
            .objects_in(SeatId(0), Zone::Battlefield)
            .iter()
            .map(|id| state.card(*id).unwrap().reference())
            .collect();
        let [two_plus_one, one_plus_one] = a_bf.as_slice() else {
            panic!("expected two battlefield creatures for seat 0");
        };
        let b_bf: Vec<ObjectRef> = state
            .objects_in(SeatId(1), Zone::Battlefield)
            .iter()
            .map(|id| state.card(*id).unwrap().reference())
            .collect();
        let [other_counter] = b_bf.as_slice() else {
            panic!("expected one face-up battlefield creature for seat 1");
        };
        let b_hand: Vec<ObjectRef> = state
            .objects_in(SeatId(1), Zone::Hand)
            .iter()
            .map(|id| state.card(*id).unwrap().reference())
            .collect();
        let [fd_hand] = b_hand.as_slice() else {
            panic!("expected one card in hand for seat 1");
        };

        state
            .object_mut(*two_plus_one)
            .unwrap()
            .counters
            .insert("+1/+1".into(), 2);
        state
            .object_mut(*one_plus_one)
            .unwrap()
            .counters
            .insert("+1/+1".into(), 1);
        state
            .object_mut(*other_counter)
            .unwrap()
            .counters
            .insert("charge".into(), 3);
        let fd_creature = state
            .move_object(*fd_hand, Zone::Battlefield, Some(SeatId(1)))
            .unwrap();
        state
            .install_face_down_form(
                &catalog,
                fd_creature,
                FaceDownForm::Morph,
                Some(ManaCost {
                    generic: 2,
                    colored: [0; 6],
                }),
            )
            .unwrap();

        let ctx = TargetContext {
            actor: SeatId(0),
            source: None,
            source_stack: None,
        };

        // Mutant's Prey style: counter_minimum requires at least minimum matching counters.
        let min_two_plus_one = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                state_predicate: Some(ObjectStatePredicate {
                    counter_minimum: Some(CounterMinimumFilter {
                        counter_name: "+1/+1".into(),
                        minimum: 2,
                    }),
                    ..ObjectStatePredicate::default()
                }),
                ..ObjectPredicate::default()
            },
        };
        assert!(
            target_is_legal(
                &state,
                &catalog,
                ctx,
                &min_two_plus_one,
                &Target::Object {
                    object: *two_plus_one
                },
            )
            .unwrap()
        );
        assert!(
            !target_is_legal(
                &state,
                &catalog,
                ctx,
                &min_two_plus_one,
                &Target::Object {
                    object: *one_plus_one
                },
            )
            .unwrap()
        );
        assert!(
            !target_is_legal(
                &state,
                &catalog,
                ctx,
                &min_two_plus_one,
                &Target::Object {
                    object: *other_counter
                },
            )
            .unwrap()
        );

        // Nosy Goblin style: state_predicate.face_down == Some(true) allows targeting face-down creatures.
        let face_down_true = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                state_predicate: Some(ObjectStatePredicate {
                    face_down: Some(true),
                    ..ObjectStatePredicate::default()
                }),
                ..ObjectPredicate::default()
            },
        };
        let face_down_false = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                state_predicate: Some(ObjectStatePredicate {
                    face_down: Some(false),
                    ..ObjectStatePredicate::default()
                }),
                ..ObjectPredicate::default()
            },
        };
        let plain_creature = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
        };
        let alt_face_down = TargetRequirement::ObjectAlternatives {
            predicates: vec![ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                state_predicate: Some(ObjectStatePredicate {
                    face_down: Some(true),
                    ..ObjectStatePredicate::default()
                }),
                ..ObjectPredicate::default()
            }],
        };

        assert!(
            target_is_legal(
                &state,
                &catalog,
                ctx,
                &face_down_true,
                &Target::Object {
                    object: fd_creature
                },
            )
            .unwrap()
        );
        assert!(
            !target_is_legal(
                &state,
                &catalog,
                ctx,
                &face_down_true,
                &Target::Object {
                    object: *other_counter
                },
            )
            .unwrap()
        );
        assert!(
            !target_is_legal(
                &state,
                &catalog,
                ctx,
                &face_down_false,
                &Target::Object {
                    object: fd_creature
                },
            )
            .unwrap()
        );
        assert!(
            target_is_legal(
                &state,
                &catalog,
                ctx,
                &face_down_false,
                &Target::Object {
                    object: *other_counter
                },
            )
            .unwrap()
        );
        assert!(
            !target_is_legal(
                &state,
                &catalog,
                ctx,
                &plain_creature,
                &Target::Object {
                    object: fd_creature
                },
            )
            .unwrap()
        );
        assert!(
            target_is_legal(
                &state,
                &catalog,
                ctx,
                &alt_face_down,
                &Target::Object {
                    object: fd_creature
                },
            )
            .unwrap()
        );
    }
}
