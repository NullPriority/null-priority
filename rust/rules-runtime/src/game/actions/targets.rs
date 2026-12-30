//! Authoritative target domains shared by announcement, placement and resolution.

use super::choice_values;
use super::payment::invalid_selection;
use crate::game::artifacts::{
    AbilityDefinition, CardType, Catalog, Keyword, ObjectPredicate, TargetRequirement,
};
use crate::game::combat::mentor_eligible_target;
use crate::game::combat::protection::{ProtectionSource, hexproof_from_blocks, protected_from};
use crate::game::events::{Trigger, TriggerContext};
use crate::game::layers::{CharacteristicFacts, CharacteristicRead, MatchContext, matches};
use crate::game::scheduler::{StackKind, stack};
use crate::game::state::{Card, ObjectRef, SeatId, StackId, State, Zone};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};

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
    let opposing = context.actor != card.controller;
    if facts.has_keyword(Keyword::Shroud) || (opposing && facts.has_keyword(Keyword::Hexproof)) {
        return Ok(true);
    }
    let needs_hexproof_from = opposing && !facts.hexproof_from.is_empty();
    if facts.protection.is_empty() && !needs_hexproof_from {
        return Ok(false);
    }
    let source = match context.source {
        Some(reference) => match frame.current(reference)? {
            Some(source) => Some(ProtectionSource::from_facts(&source)),
            None => crate::game::events::departure(state, reference)
                .and_then(|receipt| receipt.effective())
                .map(ProtectionSource::from_facts),
        },
        None => None,
    };
    Ok((!facts.protection.is_empty() && protected_from(&facts.protection, source)?)
        || (needs_hexproof_from
            && hexproof_from_blocks(&facts.hexproof_from, card.controller, context.actor, source)?))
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
            ) || matches!(requirement, TargetRequirement::OpponentPlayer)
                && *seat != context.actor)
                && state.player(*seat).is_ok_and(|player| player.in_game))
        }
        Target::Object { object } => {
            if matches!(
                requirement,
                TargetRequirement::Player
                    | TargetRequirement::OpponentPlayer
                    | TargetRequirement::StackSpell { .. }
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
                TargetRequirement::OwnGraveyard { .. }
                    if card.owner != context.actor || card.zone != Zone::Graveyard =>
                {
                    false
                }
                TargetRequirement::Object { predicate }
                | TargetRequirement::OwnGraveyard { predicate, .. } => {
                    matches_object_predicate(card, &facts, predicate, match_context)
                }
                TargetRequirement::ObjectAlternatives { predicates } => predicates
                    .iter()
                    .any(|predicate| matches_object_predicate(card, &facts, predicate, match_context)),
                _ => false,
            })
        }
        Target::Stack { stack: id } => {
            let TargetRequirement::StackSpell {
                exclude_self,
                predicate,
            } = requirement
            else {
                return Ok(false);
            };
            if context.source_stack == Some(*id) {
                return Ok(false);
            }
            let Some(entry) = stack(state).iter().find(|entry| entry.id == *id) else {
                return Ok(false);
            };
            if entry.object.kind != StackKind::Spell
                || (*exclude_self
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
            Ok(frame
                .current(source)?
                .is_some_and(|facts| matches(&facts, predicate, context.match_context())))
        }
    }
}

fn target_slot_id(index: usize) -> String {
    format!("target_{index}")
}

fn parse_canonical_usize(value: &str) -> Option<usize> {
    if value.is_empty()
        || !value.bytes().all(|byte| byte.is_ascii_digit())
        || (value.len() > 1 && value.starts_with('0'))
    {
        return None;
    }
    value.parse().ok()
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
        TargetRequirement::Player => Box::new(players()),
        TargetRequirement::OpponentPlayer => Box::new(
            state
                .live_seats()
                .filter(move |&seat| seat != actor)
                .map(|seat| Target::Player { seat }),
        ),
        TargetRequirement::Creature | TargetRequirement::MentorAttackingCreature => {
            Box::new(battlefield())
        }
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
        TargetRequirement::StackSpell { .. } => Box::new(
            stack(state)
                .iter()
                .map(|entry| Target::Stack { stack: entry.id }),
        ),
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
    use crate::game::artifacts::object_predicate::ManaValueFilter;
    use crate::game::artifacts::{
        AbilityKind, CardDefinition, CardProvenance, ManaColor, ManaCost, fixture_ability,
        fixture_catalog_v6,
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
}
