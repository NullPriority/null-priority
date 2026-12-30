//! Authoritative target domains shared by announcement, placement and resolution.

use super::choice_values;
use super::payment::invalid_selection;
use crate::game::artifacts::continuous::HexproofQuality;
use crate::game::artifacts::protection::{
    ProtectionQuality, ProtectionSubject, matches_hexproof_quality,
};
use crate::game::artifacts::{
    AbilityDefinition, CardType, Catalog, Keyword, ManaColor, ManaCost, ObjectPredicate,
    TargetRequirement,
};
use crate::game::combat::mentor_eligible_target;
use crate::game::combat::protection::{ProtectionSource, hexproof_from_blocks, protected_from};
use crate::game::events::{Trigger, TriggerContext};
use crate::game::layers::{CharacteristicFacts, CharacteristicRead, MatchContext, matches};
use crate::game::scheduler::{StackKind, stack};
use crate::game::state::{Card, FaceDownForm, ObjectRef, SeatId, StackId, State, Zone};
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
    let subject = ProtectionSubject::for_object(&source.types, &source.colors, source.mana_value);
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
    let relevant_protection: Vec<ProtectionQuality> = facts
        .protection
        .iter()
        .copied()
        .filter(|&quality| !matches!(quality, ProtectionQuality::Color(ManaColor::Colorless)))
        .collect();
    let needs_hexproof_from = opposing && !facts.hexproof_from.is_empty();
    let needs_hexproof_from_qualities = opposing && !facts.hexproof_from_qualities.is_empty();
    if relevant_protection.is_empty() && !needs_hexproof_from && !needs_hexproof_from_qualities {
        return Ok(false);
    }
    let source_facts = resolve_source_facts(state, frame, context)?;
    let blocked_by_protection = if relevant_protection.is_empty() {
        false
    } else if let Some(ref source) = source_facts {
        let subject =
            ProtectionSubject::for_object(&source.types, &source.colors, source.mana_value);
        relevant_protection
            .iter()
            .copied()
            .any(|quality| quality.matches_subject(subject))
    } else {
        // Delegate missing-source fail-closed error to shared protection helper.
        protected_from(&facts.protection, None)?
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

/// Evaluate `ObjectPredicate` against completed characteristics and live
/// counter storage (since `CharacteristicFacts` omits counters and
/// `layers::matches` fails closed when `counter_absence` is set).
fn matches_object_predicate(
    card: &Card,
    facts: &CharacteristicFacts,
    predicate: &ObjectPredicate,
    context: MatchContext,
) -> bool {
    let Some(name) = predicate.counter_absence.as_deref() else {
        return matches(facts, predicate, context);
    };
    if card.counters.get(name).copied().unwrap_or(0) != 0 {
        return false;
    }
    let mut without_counter = predicate.clone();
    without_counter.counter_absence = None;
    matches(facts, &without_counter, context)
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
                    | TargetRequirement::TargetController
            ) || matches!(requirement, TargetRequirement::OpponentPlayer)
                && *seat != context.actor)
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
            if !matches!(card.zone, Zone::Battlefield | Zone::Graveyard | Zone::Exile)
                || card.phased_out
                || card.face_down && !matches!(requirement, TargetRequirement::PermanentOrPlayer)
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
                TargetRequirement::Planeswalker => {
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
                | TargetRequirement::Exile { predicate } => {
                    matches_object_predicate(card, &facts, predicate, match_context)
                }
                TargetRequirement::ObjectAlternatives { predicates } => predicates.iter().any(
                    |predicate| matches_object_predicate(card, &facts, predicate, match_context),
                ),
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
                    legendary: false,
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
}

#[allow(dead_code)]
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct WardTriggerCandidate {
    pub permanent: ObjectRef,
    pub controller: SeatId,
    pub cost: WardCost,
}

/// Inspect committed targets on the battlefield for opposing permanents with
/// Ward (CR 702.21a). Currently covers Disguise/Cloak Ward `{2}` via
/// `FaceDownForm::grants_ward_two`; add authored Ward ability matching here once
/// Ward metadata lands on `AbilityKind` / `CharacteristicFacts`.
#[allow(dead_code)]
pub(crate) fn ward_trigger_candidates(
    state: &State,
    _catalog: &Catalog,
    actor: SeatId,
    targets: &[Target],
) -> Vec<WardTriggerCandidate> {
    let mut seen = BTreeSet::new();
    let mut triggered = Vec::new();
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
        TargetRequirement::Creature
        | TargetRequirement::Planeswalker
        | TargetRequirement::Battle
        | TargetRequirement::CreatureOrPlaneswalker
        | TargetRequirement::MentorAttackingCreature => Box::new(battlefield()),
        TargetRequirement::AnyTarget | TargetRequirement::PermanentOrPlayer => {
            Box::new(players().chain(battlefield()))
        }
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
        fixture_ability, fixture_catalog_v6,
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
        let catalog = fixture_catalog_v6(vec![fixture_creature(
            CREATURE,
            "Vanilla",
            1,
            Vec::new(),
        )])
        .unwrap();
        let make = |owner: SeatId, zone: Zone| FixtureCard {
            definition: CREATURE.into(),
            owner,
            controller: owner,
            zone,
            tapped: false,
            commander: false,
        };
        let state = State::from_fixture(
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
                cards: vec![make(SeatId(1), Zone::Battlefield)],
            },
        )
        .unwrap();
        let opp_id = state.objects_in(SeatId(1), Zone::Battlefield)[0];
        let opp_ref = state.card(opp_id).unwrap().reference();
        // Plain face-up creature without authored Ward produces no trigger.
        assert!(ward_trigger_candidates(
            &state,
            &catalog,
            SeatId(0),
            &[Target::Object { object: opp_ref }],
        )
        .is_empty());
        // Own creature never triggers Ward.
        assert!(ward_trigger_candidates(
            &state,
            &catalog,
            SeatId(1),
            &[Target::Object { object: opp_ref }],
        )
        .is_empty());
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
}
