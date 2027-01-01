//! Execute `Operation::CreateDamagePreventionShield` using the existing
//! durable damage-modifier queue in `events::damage`.

use super::{amounts, bindings, effect_error, invalid_state};
use crate::game::artifacts::instruction::{
    DamagePreventionKind, DamagePreventionMode, DamagePreventionSubject,
    DamageRedirectionDestination, DamageRedirectionScope, ShieldAftermath,
};
use crate::game::artifacts::{CardId, CardType, Catalog};
use crate::game::artifacts::prevention_scope::{
    DamagePreventionScope, ResolvedScopeRefs, ScopeObjectRef,
};
use crate::game::events::{
    self, DamageKeywords, DamageModifierEffect, DamageScope, DamageSource, DamageTarget,
    DynamicShieldFilter, NewDamageModifier, PreventionAftermath, PreventionAmount, SourceColors,
};
use crate::game::layers::Duration;
use crate::game::scheduler::{self, StackEntry};
use crate::game::state::{AttachmentTarget, ObjectRef, State, Zone};
use crate::game::wire::{Error, Target};

fn resolve_scope_ref(
    state: &State,
    entry: &StackEntry,
    reference: ScopeObjectRef,
) -> Result<Option<ObjectRef>, Error> {
    match reference {
        ScopeObjectRef::Source => Ok(bindings::live_battlefield_source(state, entry)),
        ScopeObjectRef::Target { slot } => {
            let Some(target) = bindings::current_bound_target(state, entry, usize::from(slot))?
            else {
                return Ok(None);
            };
            match target {
                Target::Object { object } => {
                    if state
                        .object(object)
                        .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
                    {
                        Ok(Some(object))
                    } else {
                        Ok(None)
                    }
                }
                Target::Player { .. } | Target::Stack { .. } => Ok(None),
            }
        }
    }
}

fn resolve_scope_refs(
    state: &State,
    entry: &StackEntry,
    scope: &DamagePreventionScope,
) -> Result<Option<ResolvedScopeRefs>, Error> {
    let source_ref = match scope.source_ref {
        None => None,
        Some(reference) => match resolve_scope_ref(state, entry, reference)? {
            Some(object) => Some(object),
            None => return Ok(None),
        },
    };
    let target_ref = match scope.target_ref {
        None => None,
        Some(reference) => match resolve_scope_ref(state, entry, reference)? {
            Some(object) => Some(object),
            None => return Ok(None),
        },
    };
    let excluded_source_ref = match scope.excluded_source_ref {
        None => None,
        Some(reference) => resolve_scope_ref(state, entry, reference)?,
    };
    let excluded_target_ref = match scope.excluded_target_ref {
        None => None,
        Some(reference) => resolve_scope_ref(state, entry, reference)?,
    };
    Ok(Some(ResolvedScopeRefs {
        source_ref,
        target_ref,
        excluded_source_ref,
        excluded_target_ref,
    }))
}

fn resolve_shield_damage_source(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<DamageSource, Error> {
    if let Some(source_obj) = entry.object.source
        && let Some(facts) =
            crate::game::layers::current_characteristics(state, catalog, source_obj)?
    {
        let commander = state.object(source_obj).ok().and_then(|c| c.commander);
        return Ok(DamageSource::from_facts_for_catalog(
            &facts, commander, catalog,
        ));
    }
    let card_def = catalog.card(&entry.object.program.card);
    let colors = card_def.map_or(SourceColors::default(), |def| {
        SourceColors::from_colors(&def.colors)
    });
    let protection_creature =
        card_def.map(|def| def.card_types.contains(&CardType::Creature));
    Ok(DamageSource {
        object: entry.object.source,
        controller: entry.object.controller,
        keywords: DamageKeywords::default(),
        colors,
        protection_creature,
    })
}

fn resolve_aftermath(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    aftermath: Option<&ShieldAftermath>,
) -> Result<Option<(PreventionAftermath, Option<CardId>)>, Error> {
    let Some(aftermath) = aftermath else {
        return Ok(None);
    };
    aftermath.validate(if matches!(aftermath, ShieldAftermath::PutCountersOnRecipient { .. }) {
        DamagePreventionSubject::Source
    } else {
        DamagePreventionSubject::Any
    })?;
    let controller = entry.object.controller;
    match aftermath {
        ShieldAftermath::GainLifeToController { per_prevented: 1 } => Ok(Some((
            PreventionAftermath::GainLife { seat: controller },
            None,
        ))),
        ShieldAftermath::GainLifeToController { .. } => Err(invalid_state(
            "damage prevention gain-life aftermath currently requires per_prevented == 1",
        )),
        ShieldAftermath::PutCountersOnRecipient {
            counter,
            per_prevented,
        } => Ok(Some((
            PreventionAftermath::PutCountersOnRecipient {
                counter: *counter,
                per_damage: *per_prevented,
            },
            None,
        ))),
        ShieldAftermath::CreateTokens {
            token,
            per_prevented,
        } => {
            if catalog.token(token).is_none() {
                return Err(invalid_state(
                    "damage prevention token aftermath references unknown token definition",
                ));
            }
            Ok(Some((
                PreventionAftermath::CreateTokens {
                    controller,
                    per_damage: *per_prevented,
                },
                Some(token.clone()),
            )))
        }
        ShieldAftermath::DealDamageToPreventedSourceCreatureOrController { per_prevented } => {
            let source = resolve_shield_damage_source(state, catalog, entry)?;
            Ok(Some((
                PreventionAftermath::ReflectToSourceCreatureOrController {
                    source,
                    per_damage: *per_prevented,
                },
                None,
            )))
        }
    }
}

/// CR 615: the chosen seat is fixed, but the sources are evaluated when
/// damage would be dealt, so new creatures and changes of control count.
pub(super) fn apply_target_players_creature_combat(
    state: &mut State,
    entry: &StackEntry,
) -> Result<bool, Error> {
    use crate::game::artifacts::ScopeControllerRelation;
    let Some(Target::Player { seat }) = bindings::current_bound_target(state, entry, 0)? else {
        return Ok(false);
    };
    let turn = scheduler::turn(state).number;
    events::register_damage_modifier(state, NewDamageModifier {
        scope: DamageScope::Any,
        effect: DamageModifierEffect::Prevent { amount: PreventionAmount::All, aftermath: None },
        label: "Prevent combat damage from the chosen opponent's creatures".into(),
        expires_after_turn: Some(turn),
        combat: Some(true),
        application_group: None,
        source: None,
        scope_filter: Some(DynamicShieldFilter {
            controller: seat,
            scope: DamagePreventionScope {
                source_controller_relation: ScopeControllerRelation::SourceController,
                source_characteristics_all: vec!["creature".into()],
                ..Default::default()
            },
            resolved_refs: ResolvedScopeRefs::default(),
        }),
        aftermath_token: None,
    }).map_err(|error| effect_error(entry, error))?;
    Ok(true)
}

pub(super) fn apply(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    subject: &DamagePreventionSubject,
    mode: &DamagePreventionMode,
    damage_kind: DamagePreventionKind,
    application_group: Option<&str>,
    scope: Option<&DamagePreventionScope>,
    aftermath: Option<&ShieldAftermath>,
) -> Result<bool, Error> {
    if catalog.schema_version() < 6 {
        return Err(invalid_state(
            "damage prevention shield requires artifact schema 6",
        ));
    }
    let source_pool = *subject == DamagePreventionSubject::Any
        && matches!(mode, DamagePreventionMode::Amount { .. })
        && scope == Some(&DamagePreventionScope::only_source());
    let scope_filter = match scope.filter(|_| !source_pool) {
        None => None,
        Some(prevention_scope) => {
            let Some(resolved_refs) = resolve_scope_refs(state, entry, prevention_scope)? else {
                return Ok(false);
            };
            Some(DynamicShieldFilter {
                controller: entry.object.controller,
                scope: prevention_scope.clone(),
                resolved_refs,
            })
        }
    };
    if matches!(*subject, DamagePreventionSubject::CurrentCreaturesAndPlayers
        | DamagePreventionSubject::TargetAndCreaturesSharingColor { .. }) {
        let DamagePreventionMode::Amount { amount: crate::game::artifacts::quantity::AmountExpr::Fixed(amount) } = mode
        else {
            return Err(invalid_state("current recipient shields require a fixed amount"));
        };
        if *amount <= 0
            || damage_kind != DamagePreventionKind::Any
            || application_group.is_some()
            || scope.is_some()
            || aftermath.is_some()
        {
            return Err(invalid_state("invalid current recipient shield"));
        }
        let anchor = if let DamagePreventionSubject::TargetAndCreaturesSharingColor { slot } = *subject {
            let Some(Target::Object { object }) = bindings::current_bound_target(state, entry, usize::from(slot))? else {
                return Ok(false);
            };
            let Some(facts) = crate::game::layers::current_characteristics(state, catalog, object)
                .map_err(|error| effect_error(entry, error))? else { return Ok(false); };
            if !facts.has_type(crate::game::artifacts::CardType::Creature) { return Ok(false); }
            Some((object, facts.colors))
        } else { None };
        let mut recipients = if anchor.is_none() { state.live_seats().map(DamageTarget::Player).collect::<Vec<_>>() }
            else { Vec::new() };
        let read = crate::game::layers::CharacteristicRead::new(state, catalog);
        for card in state.battlefield().filter(|card| !card.phased_out) {
            let reference = card.reference();
            if read.current(reference).map_err(|error| effect_error(entry, error))?
                .is_some_and(|facts| facts.has_type(crate::game::artifacts::CardType::Creature)
                    && anchor.as_ref().is_none_or(|(anchor, colors)| reference == *anchor
                        || facts.colors.iter().any(|color| colors.contains(color))))
            {
                recipients.push(DamageTarget::Object(reference));
            }
        }
        let expires_after_turn = Some(scheduler::turn(state).number);
        for target in &recipients {
            events::register_damage_modifier(state, NewDamageModifier {
                scope: DamageScope::Target(*target),
                effect: DamageModifierEffect::Prevent {
                    amount: PreventionAmount::Shield { remaining: *amount as u32 },
                    aftermath: None,
                },
                label: format!("Prevent the next {amount} damage"),
                expires_after_turn,
                combat: None,
                application_group: None,
                source: None,
                scope_filter: None,
                aftermath_token: None,
            }).map_err(|error| effect_error(entry, error))?;
        }
        return Ok(!recipients.is_empty());
    }
    let damage_scope = match subject {
        DamagePreventionSubject::Any if source_pool => {
            let source = entry.object.source
                .filter(|object| state.recognized_incarnation(*object))
                .ok_or_else(|| invalid_state("source prevention pool lost its source incarnation"))?;
            DamageScope::Source(source)
        }
        DamagePreventionSubject::Any => DamageScope::Any,
        DamagePreventionSubject::CurrentCreaturesAndPlayers | DamagePreventionSubject::TargetAndCreaturesSharingColor { .. } => unreachable!(),
        DamagePreventionSubject::EnchantedCreature => {
            verify_healing_counter_payment(state, entry)?;
            let Some(host) = super::attached_permanent::enchanted_creature_for_move(state, catalog, entry)?
                else { return Ok(false); };
            DamageScope::Target(DamageTarget::Object(host))
        }
        DamagePreventionSubject::Controller => {
            if !state
                .player(entry.object.controller)
                .is_ok_and(|player| player.in_game)
            {
                return Ok(false);
            }
            DamageScope::Target(DamageTarget::Player(entry.object.controller))
        }
        DamagePreventionSubject::Source => {
            let Some(source) = bindings::live_battlefield_source(state, entry) else {
                return Ok(false);
            };
            DamageScope::Target(DamageTarget::Object(source))
        }
        DamagePreventionSubject::Target { slot } => {
            let Some(target) = bindings::current_bound_target(state, entry, usize::from(*slot))?
            else {
                return Ok(false);
            };
            match target {
                Target::Player { seat } => {
                    if !state.player(seat).is_ok_and(|player| player.in_game) {
                        return Ok(false);
                    }
                    DamageScope::Target(DamageTarget::Player(seat))
                }
                Target::Object { object } => {
                    // Reject departed or phased-out permanent targets cleanly (CR 608.2b).
                    if !state.object(object).is_ok_and(|card| {
                        card.zone == Zone::Battlefield && !card.phased_out
                    }) {
                        return Ok(false);
                    }
                    DamageScope::Target(DamageTarget::Object(object))
                }
                Target::Stack { .. } => return Ok(false),
            }
        }
    };
    let (amount, label) = match mode {
        DamagePreventionMode::All => (PreventionAmount::All, "Prevent all damage".to_string()),
        DamagePreventionMode::NextInstance => (
            PreventionAmount::NextInstance { limit: None },
            "Prevent the next damage".to_string(),
        ),
        DamagePreventionMode::Amount { amount } => {
            let n = amounts::magnitude(state, catalog, entry, amount)?;
            if n == 0 {
                // Zero-amount prevention (e.g., X = 0) is a no-op and registers no shield.
                return Ok(false);
            }
            // A positive assignment can consume the entire one-point source pool.
            // The shared next-instance owner orders simultaneous applicable packets.
            let prevention = if source_pool && n == 1 {
                PreventionAmount::NextInstance { limit: Some(1) }
            } else {
                PreventionAmount::Shield { remaining: n }
            };
            (prevention, format!("Prevent the next {n} damage"))
        }
    };
    let combat = match damage_kind {
        DamagePreventionKind::Any => None,
        DamagePreventionKind::Combat => Some(true),
    };
    let label = if combat == Some(true) {
        format!("{label} (combat)")
    } else {
        label
    };
    let resolved_aftermath = resolve_aftermath(state, catalog, entry, aftermath)?;
    let (runtime_aftermath, aftermath_token) = match resolved_aftermath {
        Some((runtime, token)) => (Some(runtime), token),
        None => (None, None),
    };
    let resolved_application_group = match application_group {
        Some("$stack") => Some(format!("$stack:{}", entry.id.0)),
        Some(other) => Some(other.to_string()),
        None => None,
    };
    let turn = scheduler::turn(state).number;
    events::register_damage_modifier(
        state,
        NewDamageModifier {
            scope: damage_scope,
            effect: DamageModifierEffect::Prevent {
                amount,
                aftermath: runtime_aftermath,
            },
            label,
            expires_after_turn: Some(turn),
            combat,
            application_group: resolved_application_group,
            source: None,
            scope_filter,
            aftermath_token,
        },
    )
    .map_err(|error| effect_error(entry, error))?;
    Ok(true)
}

fn verify_healing_counter_payment(state: &State, entry: &StackEntry) -> Result<(), Error> {
    use crate::game::artifacts::{CounterKind, cost::CostSlotId};
    use crate::game::events::PaidCounterRemoval;
    let Some(source) = entry.object.source else { return Err(invalid_state("Aura shield lost its source")); };
    let Some(ability) = entry.object.program.ability.as_ref() else { return Err(invalid_state("Aura shield lost its ability")); };
    let paid = entry.paid_cost.as_ref().filter(|paid| paid.payer == entry.object.controller
        && paid.announced_source == source && &paid.ability == ability)
        .and_then(|paid| paid.counter)
        .filter(|paid| paid.object == source && paid.counter == CounterKind::Healing && paid.amount == 1)
        .ok_or_else(|| invalid_state("Aura shield lacks its actual healing counter payment"))?;
    events::validate_paid_counter_removal(state, paid.removal, &PaidCounterRemoval {
        payer: entry.object.controller, ability: ability.clone(), slot: CostSlotId::SOURCE,
        subject: source, counter: CounterKind::Healing, amount: 1,
    }).map_err(|error| effect_error(entry, error))
}

fn resolve_subject_target(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    subject: &DamagePreventionSubject,
) -> Result<Option<DamageTarget>, Error> {
    match subject {
        DamagePreventionSubject::Any => Ok(None),
        DamagePreventionSubject::EnchantedCreature =>
            Ok(super::attached_permanent::enchanted_creature_for_move(state, catalog, entry)?
                .map(DamageTarget::Object)),
        DamagePreventionSubject::CurrentCreaturesAndPlayers | DamagePreventionSubject::TargetAndCreaturesSharingColor { .. } => Err(invalid_state(
            "expected one bound prevention or redirection recipient",
        )),
        DamagePreventionSubject::Controller => {
            if !state
                .player(entry.object.controller)
                .is_ok_and(|player| player.in_game)
            {
                return Ok(None);
            }
            Ok(Some(DamageTarget::Player(entry.object.controller)))
        }
        DamagePreventionSubject::Source => {
            Ok(bindings::live_battlefield_source(state, entry).map(DamageTarget::Object))
        }
        DamagePreventionSubject::Target { slot } => {
            let Some(target) = bindings::current_bound_target(state, entry, usize::from(*slot))?
            else {
                return Ok(None);
            };
            match target {
                Target::Player { seat } => {
                    if !state.player(seat).is_ok_and(|player| player.in_game) {
                        return Ok(None);
                    }
                    Ok(Some(DamageTarget::Player(seat)))
                }
                Target::Object { object } => {
                    if !state.object(object).is_ok_and(|card| {
                        card.zone == Zone::Battlefield && !card.phased_out
                    }) {
                        return Ok(None);
                    }
                    Ok(Some(DamageTarget::Object(object)))
                }
                Target::Stack { .. } => Ok(None),
            }
        }
    }
}

fn expires_after_turn_for(state: &State, duration: Option<Duration>) -> Option<u64> {
    match duration {
        Some(Duration::UntilEndOfTurn) => Some(scheduler::turn(state).number),
        _ => None,
    }
}

/// Register a single-instance prevention shield scoped to a player-chosen
/// damage source, preparing `PendingInstruction::ChooseDamageSource`.
pub(super) fn apply_chosen_source_shield(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    chosen_source: ObjectRef,
    subject: &DamagePreventionSubject,
    mode: &DamagePreventionMode,
    duration: Option<Duration>,
) -> Result<bool, Error> {
    let subject_target = match subject {
        DamagePreventionSubject::Any => None,
        _ => match resolve_subject_target(state, catalog, entry, subject)? {
            Some(target) => Some(target),
            None => return Ok(false),
        },
    };
    let (limit, label) = match mode {
        DamagePreventionMode::All => (None, "Prevent all damage from chosen source".to_string()),
        DamagePreventionMode::NextInstance => {
            (None, "Prevent the next damage from chosen source".to_string())
        }
        DamagePreventionMode::Amount { amount } => {
            let n = amounts::magnitude(state, catalog, entry, amount)?;
            if n == 0 {
                return Ok(false);
            }
            (
                Some(n),
                format!("Prevent the next {n} damage from chosen source"),
            )
        }
    };
    let expires_after_turn = expires_after_turn_for(state, duration);
    events::register_chosen_source_shield(
        state,
        chosen_source,
        subject_target,
        limit,
        expires_after_turn,
        label,
    )
    .map_err(|error| effect_error(entry, error))?;
    Ok(true)
}

/// The selected dealer and the protected player are frozen at resolution.
/// The reflected recipient comes from the later prevented damage occurrence.
pub(super) fn apply_chosen_source_controller_reflection(
    state: &mut State, catalog: &Catalog, entry: &StackEntry, chosen_source: ObjectRef,
) -> Result<bool, Error> {
    if !state.recognized_incarnation(chosen_source)
        || !state.player(entry.object.controller).is_ok_and(|player| player.in_game)
    {
        return Ok(false);
    }
    let source = resolve_shield_damage_source(state, catalog, entry)?;
    events::register_damage_modifier(state, NewDamageModifier {
        scope: DamageScope::Target(DamageTarget::Player(entry.object.controller)),
        effect: DamageModifierEffect::Prevent {
            amount: PreventionAmount::NextInstance { limit: None },
            aftermath: Some(PreventionAftermath::ReflectToSourceController { source }),
        },
        label: "Prevent the next damage from the chosen source and reflect it to its controller".into(),
        expires_after_turn: Some(scheduler::turn(state).number), combat: None, application_group: None,
        source: Some(chosen_source), scope_filter: None, aftermath_token: None,
    }).map_err(|error| effect_error(entry, error))?;
    Ok(true)
}

/// Register a damage redirection modifier scoped to a player-chosen damage
/// source, preparing `PendingInstruction::ChooseDamageSource`.
pub(super) fn apply_chosen_source_redirection(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    chosen_source: ObjectRef,
    subject: &DamagePreventionSubject,
    destination: &DamagePreventionSubject,
    duration: Option<Duration>,
    chosen_source_redirection_version: Option<u32>,
) -> Result<bool, Error> {
    let subject_target = match subject {
        DamagePreventionSubject::Any => None,
        _ => match resolve_subject_target(state, catalog, entry, subject)? {
            Some(target) => Some(target),
            None => return Ok(false),
        },
    };
    let Some(destination_target) = resolve_subject_target(state, catalog, entry, destination)? else {
        return Ok(false);
    };
    let expires_after_turn = expires_after_turn_for(state, duration);
    events::register_chosen_source_redirection(
        state,
        chosen_source,
        subject_target,
        destination_target,
        chosen_source_redirection_version,
        expires_after_turn,
        "Redirect damage from chosen source".to_string(),
    )
    .map_err(|error| effect_error(entry, error))?;
    Ok(true)
}

fn resolve_redirection_destination(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    destination: DamageRedirectionDestination,
) -> Result<Option<DamageTarget>, Error> {
    match destination {
        DamageRedirectionDestination::Source => {
            Ok(bindings::live_battlefield_source(state, entry).map(DamageTarget::Object))
        }
        DamageRedirectionDestination::Controller => {
            if !state
                .player(entry.object.controller)
                .is_ok_and(|player| player.in_game)
            {
                return Ok(None);
            }
            Ok(Some(DamageTarget::Player(entry.object.controller)))
        }
        DamageRedirectionDestination::Target { slot } => {
            let Some(target) = bindings::current_bound_target(state, entry, usize::from(slot))?
            else {
                return Ok(None);
            };
            match target {
                Target::Player { seat } => {
                    if !state.player(seat).is_ok_and(|player| player.in_game) {
                        return Ok(None);
                    }
                    Ok(Some(DamageTarget::Player(seat)))
                }
                Target::Object { object } => {
                    if !state.object(object).is_ok_and(|card| {
                        card.zone == Zone::Battlefield && !card.phased_out
                    }) {
                        return Ok(None);
                    }
                    Ok(Some(DamageTarget::Object(object)))
                }
                Target::Stack { .. } => Ok(None),
            }
        }
        DamageRedirectionDestination::EnchantedCreature => {
            let Some(source) = bindings::live_battlefield_source(state, entry) else {
                return Ok(None);
            };
            let Ok(source_card) = state.object(source) else {
                return Ok(None);
            };
            let Some(AttachmentTarget::Object(host)) = source_card.attached_to else {
                return Ok(None);
            };
            if !state
                .object(host)
                .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
            {
                return Ok(None);
            }
            let read = crate::game::layers::CharacteristicRead::new(state, catalog);
            let Ok(Some(facts)) = read.current(host) else {
                return Ok(None);
            };
            if !facts.has_type(CardType::Creature) {
                return Ok(None);
            }
            Ok(Some(DamageTarget::Object(host)))
        }
    }
}

/// Execute `Operation::CreateDamageRedirection` using the existing durable
/// damage-modifier queue in `events::damage` (CR 614.9).
pub(super) fn apply_redirection(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    scope: DamageRedirectionScope,
    destination: DamageRedirectionDestination,
    maximum_damage: Option<u32>,
    consume_on_application: bool,
) -> Result<bool, Error> {
    if catalog.schema_version() < 6 {
        return Err(invalid_state(
            "damage redirection requires artifact schema 6",
        ));
    }
    let Some(target) = resolve_redirection_destination(state, catalog, entry, destination)? else {
        return Ok(false);
    };
    let damage_scope = match scope {
        DamageRedirectionScope::Subject { subject } => {
            let Some(subject_target) = resolve_subject_target(state, catalog, entry, &subject)? else {
                return Ok(false);
            };
            DamageScope::Target(subject_target)
        }
        DamageRedirectionScope::ControllerAndControlledCreatures => {
            if !state
                .player(entry.object.controller)
                .is_ok_and(|player| player.in_game)
            {
                return Ok(false);
            }
            DamageScope::ControllerAndCreatures(entry.object.controller)
        }
        DamageRedirectionScope::ControllerAndControlledPermanents => {
            if !state
                .player(entry.object.controller)
                .is_ok_and(|player| player.in_game)
            {
                return Ok(false);
            }
            DamageScope::ControlledBy(entry.object.controller)
        }
    };
    register_resolved_redirection(state, entry, damage_scope, target, maximum_damage, consume_on_application)
}

pub(super) fn redirect_controlled_damage_to(
    state: &mut State, entry: &StackEntry, permanent: crate::game::state::ObjectRef,
) -> Result<bool, Error> {
    register_resolved_redirection(state, entry, DamageScope::ControlledBy(entry.object.controller),
        DamageTarget::Object(permanent), None, false)
}

fn register_resolved_redirection(
    state: &mut State, entry: &StackEntry, damage_scope: DamageScope, target: DamageTarget,
    maximum_damage: Option<u32>, consume_on_application: bool,
) -> Result<bool, Error> {
    let (effect, label) = if consume_on_application {
        let Some(remaining) = maximum_damage.filter(|&n| n > 0) else {
            return Ok(false);
        };
        (
            DamageModifierEffect::RedirectRemaining { target, remaining },
            format!("Redirect the next {remaining} damage"),
        )
    } else {
        (
            DamageModifierEffect::Redirect { target },
            "Redirect damage".to_string(),
        )
    };
    let turn = scheduler::turn(state).number;
    events::register_damage_modifier(
        state,
        NewDamageModifier {
            scope: damage_scope,
            effect,
            label,
            expires_after_turn: Some(turn),
            combat: None,
            application_group: None,
            source: None,
            scope_filter: None,
            aftermath_token: None,
        },
    )
    .map_err(|error| effect_error(entry, error))?;
    Ok(true)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::quantity::AmountExpr;
    use crate::game::artifacts::{
        AbilityDefinition, AbilityKind, CardDefinition, CardProvenance, CardType, ManaColor,
        ManaCost, Operation, ScopeTargetKind, TargetRequirement, fixture_catalog_v6,
    };
    use crate::game::events::{
        DamageKeywords, DamageProgress, DamageProposal, DamageSource, EventId, EventKind,
        SourceColors,
    };
    use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig, SeatId, StackId};

    const CASTER: SeatId = SeatId(0);
    const OPPONENT: SeatId = SeatId(1);
    const SPELL: &str = "10000000-0000-0000-0000-0000000000f1";
    const ABILITY_SUFFIX: &str = ":spell";

    fn spell_definition(
        targets: Vec<TargetRequirement>,
        operation: Operation,
    ) -> CardDefinition {
        let pin = "1".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: SPELL.into(),
            name: "Fixture prevention spell".into(),
            card_types: vec![CardType::Instant],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: None,
            toughness: None,
            keywords: vec![],
            colors: vec![ManaColor::White],
            color_identity: vec![ManaColor::White],
            mana_cost: Some(ManaCost {
                generic: 0,
                colored: [1, 0, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{SPELL}{ABILITY_SUFFIX}"),
                kind: AbilityKind::Spell,
                targets,
                instructions: vec![operation],
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
                saga_final_chapter: None,
        }
    }

    fn setup(
        targets: Vec<TargetRequirement>,
        operation: Operation,
        bound_targets: Vec<Target>,
    ) -> (Catalog, State, StackEntry) {
        let catalog = fixture_catalog_v6(vec![spell_definition(targets, operation)]).unwrap();
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "fixture-prevention".into(),
                seed: 7,
                first_player: CASTER,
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
                cards: vec![FixtureCard {
                    definition: SPELL.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .unwrap();
        let hand_id = state.objects_in(CASTER, Zone::Hand)[0];
        let source = state.card(hand_id).unwrap().reference();
        let stack_source = state
            .move_object(source, Zone::Stack, Some(CASTER))
            .unwrap();
        let entry = StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
            object: StackObject {
                controller: CASTER,
                kind: StackKind::Spell,
                source: Some(stack_source),
                program: ProgramRef {
                    card: SPELL.into(),
                    ability: Some(format!("{SPELL}{ABILITY_SUFFIX}")),
                },
                targets: bound_targets,
            },
            instruction: 0,
            targets_checked: true,
        };
        (catalog, state, entry)
    }

    fn deal_damage(
        state: &mut State,
        catalog: &Catalog,
        target: SeatId,
        amount: u32,
        combat: bool,
    ) {
        let proposal = DamageProposal {
            source: DamageSource {
                object: None,
                controller: CASTER,
                keywords: DamageKeywords::default(),
                colors: SourceColors::default(),
                protection_creature: None,
            },
            target: DamageTarget::Player(target),
            amount,
            combat,
        };
        match events::prepare_damage_with_catalog(state, catalog, vec![proposal]).unwrap() {
            DamageProgress::Complete(draft) => {
                events::commit_damage_with_catalog(state, catalog, draft).unwrap();
            }
            DamageProgress::Awaiting(_) => panic!("expected unambiguous damage resolution"),
        }
    }

    fn prevented_events(state: &State) -> Vec<u32> {
        events::events_after(state, EventId(0))
            .iter()
            .filter_map(|event| match event.kind {
                EventKind::DamagePrevented { amount, .. } => Some(amount),
                _ => None,
            })
            .collect()
    }

    #[test]
    fn fog_combat_only_ignores_noncombat_damage() {
        let (catalog, mut state, entry) = setup(
            vec![],
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Any,
                mode: DamagePreventionMode::All,
                damage_kind: DamagePreventionKind::Combat,
                application_group: None,
                scope: None,
                aftermath: None,
            },
            vec![],
        );

        let applied = apply(
            &mut state,
            &catalog,
            &entry,
            &DamagePreventionSubject::Any,
            &DamagePreventionMode::All,
            DamagePreventionKind::Combat,
            None,
            None,
            None,
        )
        .unwrap();
        assert!(applied);

        deal_damage(&mut state, &catalog, OPPONENT, 5, true);
        assert_eq!(state.player(OPPONENT).unwrap().life, 40);
        assert_eq!(prevented_events(&state), vec![5]);

        deal_damage(&mut state, &catalog, OPPONENT, 5, false);
        assert_eq!(state.player(OPPONENT).unwrap().life, 35);
        assert_eq!(prevented_events(&state), vec![5]);
    }

    #[test]
    fn healing_salve_amount_decrements_across_hits() {
        let (catalog, mut state, entry) = setup(
            vec![TargetRequirement::Player],
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Target { slot: 0 },
                mode: DamagePreventionMode::Amount {
                    amount: AmountExpr::Fixed(3),
                },
                damage_kind: DamagePreventionKind::Any,
                application_group: None,
                scope: None,
                aftermath: None,
            },
            vec![Target::Player { seat: OPPONENT }],
        );

        let applied = apply(
            &mut state,
            &catalog,
            &entry,
            &DamagePreventionSubject::Target { slot: 0 },
            &DamagePreventionMode::Amount {
                amount: AmountExpr::Fixed(3),
            },
            DamagePreventionKind::Any,
            None,
            None,
            None,
        )
        .unwrap();
        assert!(applied);

        deal_damage(&mut state, &catalog, OPPONENT, 2, false);
        assert_eq!(state.player(OPPONENT).unwrap().life, 40);
        assert_eq!(prevented_events(&state), vec![2]);

        deal_damage(&mut state, &catalog, OPPONENT, 2, false);
        assert_eq!(state.player(OPPONENT).unwrap().life, 39);
        assert_eq!(prevented_events(&state), vec![2, 1]);

        deal_damage(&mut state, &catalog, OPPONENT, 2, false);
        assert_eq!(state.player(OPPONENT).unwrap().life, 37);
        assert_eq!(prevented_events(&state), vec![2, 1]);
    }

    #[test]
    fn zero_amount_shield_is_noop() {
        let (catalog, mut state, entry) = setup(
            vec![TargetRequirement::Player],
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Target { slot: 0 },
                mode: DamagePreventionMode::All,
                damage_kind: DamagePreventionKind::Any,
                application_group: None,
                scope: None,
                aftermath: None,
            },
            vec![Target::Player { seat: OPPONENT }],
        );

        let applied = apply(
            &mut state,
            &catalog,
            &entry,
            &DamagePreventionSubject::Target { slot: 0 },
            &DamagePreventionMode::Amount {
                amount: AmountExpr::Fixed(0),
            },
            DamagePreventionKind::Any,
            None,
            None,
            None,
        )
        .unwrap();
        assert!(!applied);

        deal_damage(&mut state, &catalog, OPPONENT, 3, false);
        assert_eq!(state.player(OPPONENT).unwrap().life, 37);
        assert!(prevented_events(&state).is_empty());
    }

    #[test]
    fn riot_control_self_shield_protects_controller_only() {
        let (catalog, mut state, entry) = setup(
            vec![],
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Controller,
                mode: DamagePreventionMode::All,
                damage_kind: DamagePreventionKind::Any,
                application_group: None,
                scope: None,
                aftermath: None,
            },
            vec![],
        );

        let applied = apply(
            &mut state,
            &catalog,
            &entry,
            &DamagePreventionSubject::Controller,
            &DamagePreventionMode::All,
            DamagePreventionKind::Any,
            None,
            None,
            None,
        )
        .unwrap();
        assert!(applied);

        deal_damage(&mut state, &catalog, CASTER, 4, true);
        assert_eq!(state.player(CASTER).unwrap().life, 40);
        deal_damage(&mut state, &catalog, CASTER, 3, false);
        assert_eq!(state.player(CASTER).unwrap().life, 40);

        deal_damage(&mut state, &catalog, OPPONENT, 4, false);
        assert_eq!(state.player(OPPONENT).unwrap().life, 36);
        assert_eq!(prevented_events(&state), vec![4, 3]);
    }

    #[test]
    fn turn_prohibition_applies_before_shields_and_expires_at_cleanup() {
        let (catalog, mut state, entry) = setup(vec![], Operation::ProhibitPreventionUntilEndOfTurn, vec![]);
        crate::game::effects::resolve_next_instruction(&mut state, &catalog, &entry).unwrap();
        apply(&mut state, &catalog, &entry, &DamagePreventionSubject::Any,
            &DamagePreventionMode::All, DamagePreventionKind::Any, None, None, None).unwrap();
        deal_damage(&mut state, &catalog, OPPONENT, 3, false);
        deal_damage(&mut state, &catalog, CASTER, 2, true);
        assert!(prevented_events(&state).is_empty());
        assert_eq!(state.player(OPPONENT).unwrap().life, 37);
        assert_eq!(state.player(CASTER).unwrap().life, 38);
        let number = scheduler::turn(&state).number;
        events::expire_damage_modifiers(&mut state, number);
        apply(&mut state, &catalog, &entry, &DamagePreventionSubject::Any,
            &DamagePreventionMode::All, DamagePreventionKind::Any, None, None, None).unwrap();
        deal_damage(&mut state, &catalog, OPPONENT, 2, false);
        assert_eq!(prevented_events(&state), vec![2]);
    }

    #[test]
    fn cleanup_turn_expiry_removes_shield_at_current_turn_end() {
        let (catalog, mut state, entry) = setup(
            vec![],
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Any,
                mode: DamagePreventionMode::All,
                damage_kind: DamagePreventionKind::Combat,
                application_group: None,
                scope: None,
                aftermath: None,
            },
            vec![],
        );

        let current_turn = scheduler::turn(&state).number;
        let applied = apply(
            &mut state,
            &catalog,
            &entry,
            &DamagePreventionSubject::Any,
            &DamagePreventionMode::All,
            DamagePreventionKind::Combat,
            None,
            None,
            None,
        )
        .unwrap();
        assert!(applied);

        if current_turn > 0 {
            events::expire_damage_modifiers(&mut state, current_turn - 1);
            deal_damage(&mut state, &catalog, OPPONENT, 2, true);
            assert_eq!(state.player(OPPONENT).unwrap().life, 40);
            assert_eq!(prevented_events(&state), vec![2]);
        }

        events::expire_damage_modifiers(&mut state, current_turn);
        deal_damage(&mut state, &catalog, OPPONENT, 2, true);
        assert_eq!(state.player(OPPONENT).unwrap().life, 38);
    }

    const CREATURE_A: &str = "10000000-0000-0000-0000-0000000000f2";
    const CREATURE_B: &str = "10000000-0000-0000-0000-0000000000f3";

    fn creature_definition(id: &str, name: &str) -> CardDefinition {
        let pin = "2".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: name.into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: Some(2),
            toughness: Some(2),
            keywords: vec![],
            colors: vec![],
            color_identity: vec![],
            mana_cost: None,
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{id}:spell"),
                kind: AbilityKind::Spell,
                targets: Vec::new(),
                instructions: Vec::new(),
                costs: None,
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    fn setup_with_creatures(
        targets: Vec<TargetRequirement>,
        operation: Operation,
    ) -> (Catalog, State, StackEntry, ObjectRef, ObjectRef) {
        let catalog = fixture_catalog_v6(vec![
            spell_definition(targets, operation),
            creature_definition(CREATURE_A, "Creature A"),
            creature_definition(CREATURE_B, "Creature B"),
        ])
        .unwrap();
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "fixture-prevention-scope".into(),
                seed: 11,
                first_player: CASTER,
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
                    FixtureCard {
                        definition: SPELL.into(),
                        owner: CASTER,
                        controller: CASTER,
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: CREATURE_A.into(),
                        owner: CASTER,
                        controller: CASTER,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: CREATURE_B.into(),
                        owner: OPPONENT,
                        controller: OPPONENT,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        let hand_id = state.objects_in(CASTER, Zone::Hand)[0];
        let spell_ref = state.card(hand_id).unwrap().reference();
        let stack_source = state
            .move_object(spell_ref, Zone::Stack, Some(CASTER))
            .unwrap();
        let creature_a = state
            .card(state.objects_in(CASTER, Zone::Battlefield)[0])
            .unwrap()
            .reference();
        let creature_b = state
            .card(state.objects_in(OPPONENT, Zone::Battlefield)[0])
            .unwrap()
            .reference();
        let entry = StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
            object: StackObject {
                controller: CASTER,
                kind: StackKind::Spell,
                source: Some(stack_source),
                program: ProgramRef {
                    card: SPELL.into(),
                    ability: Some(format!("{SPELL}{ABILITY_SUFFIX}")),
                },
                targets: vec![],
            },
            instruction: 0,
            targets_checked: true,
        };
        (catalog, state, entry, creature_a, creature_b)
    }

    #[test]
    fn current_creature_and_player_shields_are_independent_and_incarnation_bound() {
        let subject = DamagePreventionSubject::CurrentCreaturesAndPlayers;
        let mode = DamagePreventionMode::Amount { amount: AmountExpr::Fixed(1) };
        let (catalog, mut state, entry, first_creature, second_creature) = setup_with_creatures(
            vec![],
            Operation::CreateDamagePreventionShield {
                subject,
                mode: mode.clone(),
                damage_kind: DamagePreventionKind::Any,
                application_group: None,
                scope: None,
                aftermath: None,
            },
        );
        assert!(apply(&mut state, &catalog, &entry, &subject, &mode,
            DamagePreventionKind::Any, None, None, None).unwrap());

        deal_damage(&mut state, &catalog, OPPONENT, 1, false);
        deal_damage(&mut state, &catalog, OPPONENT, 1, false);
        deal_damage(&mut state, &catalog, CASTER, 1, false);
        assert_eq!(state.player(OPPONENT).unwrap().life, 39);
        assert_eq!(state.player(CASTER).unwrap().life, 40);

        let new_creature = state.create_synthetic_army_token(
            &catalog, CASTER, CASTER, entry.object.source.unwrap(), "orc".into(),
        ).unwrap();
        let departed = state.move_object(second_creature, Zone::Exile, None).unwrap();
        let returned = state.move_object(departed, Zone::Battlefield, Some(OPPONENT)).unwrap();
        assert_ne!(second_creature, returned);
        for object in [first_creature, returned, new_creature] {
            deal_damage_from(&mut state, &catalog, None, CASTER,
                DamageTarget::Object(object), 1, false);
        }
        assert_eq!(state.object(first_creature).unwrap().marked_damage, 0);
        assert_eq!(state.object(returned).unwrap().marked_damage, 1);
        assert_eq!(state.object(new_creature).unwrap().marked_damage, 1);
        assert_eq!(prevented_events(&state), vec![1, 1, 1]);
    }

    fn deal_damage_from(
        state: &mut State,
        catalog: &Catalog,
        source_object: Option<ObjectRef>,
        source_controller: SeatId,
        target: DamageTarget,
        amount: u32,
        combat: bool,
    ) {
        let proposal = DamageProposal {
            source: DamageSource {
                object: source_object,
                controller: source_controller,
                keywords: DamageKeywords::default(),
                colors: SourceColors::default(),
                protection_creature: None,
            },
            target,
            amount,
            combat,
        };
        match events::prepare_damage_with_catalog(state, catalog, vec![proposal]).unwrap() {
            DamageProgress::Complete(draft) => {
                events::commit_damage_with_catalog(state, catalog, draft).unwrap();
            }
            DamageProgress::Awaiting(_) => panic!("expected unambiguous damage resolution"),
        }
    }

    #[test]
    fn defend_the_hearth_prevents_combat_damage_to_players_only() {
        let scope = DamagePreventionScope {
            target_kinds: vec![ScopeTargetKind::Player],
            ..DamagePreventionScope::default()
        };
        let (catalog, mut state, entry, creature_a, creature_b) = setup_with_creatures(
            vec![],
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Any,
                mode: DamagePreventionMode::All,
                damage_kind: DamagePreventionKind::Combat,
                application_group: None,
                scope: Some(scope.clone()),
                aftermath: None,
            },
        );

        let applied = apply(
            &mut state,
            &catalog,
            &entry,
            &DamagePreventionSubject::Any,
            &DamagePreventionMode::All,
            DamagePreventionKind::Combat,
            None,
            Some(&scope),
            None,
        )
        .unwrap();
        assert!(applied);

        // Combat damage to player is prevented.
        deal_damage_from(
            &mut state,
            &catalog,
            Some(creature_b),
            OPPONENT,
            DamageTarget::Player(CASTER),
            3,
            true,
        );
        assert_eq!(state.player(CASTER).unwrap().life, 40);
        // Combat damage to creature is NOT prevented.
        deal_damage_from(
            &mut state,
            &catalog,
            Some(creature_b),
            OPPONENT,
            DamageTarget::Object(creature_a),
            1,
            true,
        );
        assert_eq!(state.object(creature_a).unwrap().marked_damage, 1);
        // Noncombat damage to player is NOT prevented.
        deal_damage_from(
            &mut state,
            &catalog,
            Some(creature_b),
            OPPONENT,
            DamageTarget::Player(CASTER),
            2,
            false,
        );
        assert_eq!(state.player(CASTER).unwrap().life, 38);
        assert_eq!(prevented_events(&state), vec![3]);
    }

    #[test]
    fn terrifying_presence_excludes_targeted_creature_only() {
        let scope = DamagePreventionScope {
            source_characteristics_all: vec!["creature".into()],
            excluded_source_ref: Some(ScopeObjectRef::Target { slot: 0 }),
            ..DamagePreventionScope::default()
        };
        let (catalog, mut state, mut entry, creature_a, creature_b) = setup_with_creatures(
            vec![TargetRequirement::Creature],
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Any,
                mode: DamagePreventionMode::All,
                damage_kind: DamagePreventionKind::Combat,
                application_group: None,
                scope: Some(scope.clone()),
                aftermath: None,
            },
        );
        entry.object.targets = vec![Target::Object { object: creature_a }];

        let applied = apply(
            &mut state,
            &catalog,
            &entry,
            &DamagePreventionSubject::Any,
            &DamagePreventionMode::All,
            DamagePreventionKind::Combat,
            None,
            Some(&scope),
            None,
        )
        .unwrap();
        assert!(applied);

        // Excluded target creature deals combat damage normally.
        deal_damage_from(
            &mut state,
            &catalog,
            Some(creature_a),
            CASTER,
            DamageTarget::Player(OPPONENT),
            2,
            true,
        );
        assert_eq!(state.player(OPPONENT).unwrap().life, 38);
        // Other creature's combat damage is prevented.
        deal_damage_from(
            &mut state,
            &catalog,
            Some(creature_b),
            OPPONENT,
            DamageTarget::Player(CASTER),
            3,
            true,
        );
        assert_eq!(state.player(CASTER).unwrap().life, 40);
        // Non-creature combat source is not matched by source_characteristics_all: ["creature"].
        deal_damage_from(
            &mut state,
            &catalog,
            None,
            OPPONENT,
            DamageTarget::Player(CASTER),
            1,
            true,
        );
        assert_eq!(state.player(CASTER).unwrap().life, 39);
        assert_eq!(prevented_events(&state), vec![3]);
    }

    #[test]
    fn goblin_snowman_to_and_from_shields_isolate_source() {
        let from_scope = DamagePreventionScope {
            source_ref: Some(ScopeObjectRef::Source),
            ..DamagePreventionScope::default()
        };
        let (catalog, mut state, mut entry, creature_a, creature_b) = setup_with_creatures(
            vec![],
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Any,
                mode: DamagePreventionMode::All,
                damage_kind: DamagePreventionKind::Combat,
                application_group: Some("$stack".to_string()),
                scope: Some(from_scope.clone()),
                aftermath: None,
            },
        );
        // Stack source is not on the battlefield, so the source_ref shield must fail closed.
        let skipped = apply(
            &mut state,
            &catalog,
            &entry,
            &DamagePreventionSubject::Any,
            &DamagePreventionMode::All,
            DamagePreventionKind::Combat,
            Some("$stack"),
            Some(&from_scope),
            None,
        )
        .unwrap();
        assert!(!skipped);

        entry.object.source = Some(creature_a);
        // "to" shield: prevent combat damage dealt to Goblin Snowman.
        assert!(
            apply(
                &mut state,
                &catalog,
                &entry,
                &DamagePreventionSubject::Source,
                &DamagePreventionMode::All,
                DamagePreventionKind::Combat,
                Some("$stack"),
                None,
                None,
            )
            .unwrap()
        );
        // "from" shield: prevent combat damage dealt by Goblin Snowman.
        assert!(
            apply(
                &mut state,
                &catalog,
                &entry,
                &DamagePreventionSubject::Any,
                &DamagePreventionMode::All,
                DamagePreventionKind::Combat,
                Some("$stack"),
                Some(&from_scope),
                None,
            )
            .unwrap()
        );

        deal_damage_from(
            &mut state,
            &catalog,
            Some(creature_b),
            OPPONENT,
            DamageTarget::Object(creature_a),
            2,
            true,
        );
        assert_eq!(state.object(creature_a).unwrap().marked_damage, 0);
        deal_damage_from(
            &mut state,
            &catalog,
            Some(creature_a),
            CASTER,
            DamageTarget::Player(OPPONENT),
            2,
            true,
        );
        assert_eq!(state.player(OPPONENT).unwrap().life, 40);
        // Unrelated creature combat damage is untouched.
        deal_damage_from(
            &mut state,
            &catalog,
            Some(creature_b),
            OPPONENT,
            DamageTarget::Player(CASTER),
            2,
            true,
        );
        assert_eq!(state.player(CASTER).unwrap().life, 38);
        assert_eq!(prevented_events(&state), vec![2, 2]);
    }

    #[test]
    fn scope_with_none_optional_refs_preserves_creature_filter() {
        let scope = DamagePreventionScope {
            source_characteristics_all: vec!["creature".into()],
            source_ref: None,
            target_ref: None,
            excluded_source_ref: None,
            excluded_target_ref: None,
            source_power_max: None,
            ..DamagePreventionScope::default()
        };
        let (catalog, mut state, entry, _creature_a, creature_b) = setup_with_creatures(
            vec![],
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Any,
                mode: DamagePreventionMode::All,
                damage_kind: DamagePreventionKind::Combat,
                application_group: None,
                scope: Some(scope.clone()),
                aftermath: None,
            },
        );

        assert!(
            apply(
                &mut state,
                &catalog,
                &entry,
                &DamagePreventionSubject::Any,
                &DamagePreventionMode::All,
                DamagePreventionKind::Combat,
                None,
                Some(&scope),
                None,
            )
            .unwrap()
        );

        deal_damage_from(
            &mut state,
            &catalog,
            Some(creature_b),
            OPPONENT,
            DamageTarget::Player(CASTER),
            3,
            true,
        );
        assert_eq!(state.player(CASTER).unwrap().life, 40);
        deal_damage_from(
            &mut state,
            &catalog,
            None,
            OPPONENT,
            DamageTarget::Player(CASTER),
            2,
            true,
        );
        assert_eq!(state.player(CASTER).unwrap().life, 38);
        assert_eq!(prevented_events(&state), vec![3]);
    }

    #[test]
    fn chosen_source_controller_reflection_consumes_the_first_matching_hit() {
        use crate::game::artifacts::instruction::{ChooseDamageSourceOutcome, ChooseDamageSourcePredicate};
        let (catalog, mut state, entry, other, chosen) = setup_with_creatures(vec![], Operation::ChooseDamageSource {
            prompt: "Choose a damage source".into(),
            source_predicate: ChooseDamageSourcePredicate::Object { predicate: crate::game::artifacts::ObjectPredicate {
                zones: vec![Zone::Battlefield, Zone::Command, Zone::Exile, Zone::Graveyard, Zone::Stack],
                known_to_actor: Some(true), ..Default::default()
            }},
            outcome: ChooseDamageSourceOutcome::ReflectNextToSourceController,
        });
        assert!(apply_chosen_source_controller_reflection(&mut state, &catalog, &entry, chosen).unwrap());
        deal_damage_from(&mut state, &catalog, Some(other), CASTER, DamageTarget::Player(CASTER), 1, false);
        assert_eq!(state.player(CASTER).unwrap().life, 39);
        deal_damage_from(&mut state, &catalog, Some(chosen), OPPONENT, DamageTarget::Player(CASTER), 4, false);
        assert_eq!(state.player(CASTER).unwrap().life, 39);
        assert_eq!(state.player(OPPONENT).unwrap().life, 36);
        assert!(state.object(chosen).is_ok());
        deal_damage_from(&mut state, &catalog, Some(chosen), OPPONENT, DamageTarget::Player(CASTER), 2, false);
        assert_eq!(state.player(CASTER).unwrap().life, 37);
        assert_eq!(state.player(OPPONENT).unwrap().life, 36);
    }

    #[test]
    fn chosen_source_shield_prevents_only_chosen_source_and_validates_limit() {
        let (catalog, mut state, entry, creature_a, creature_b) = setup_with_creatures(
            vec![],
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Any,
                mode: DamagePreventionMode::NextInstance,
                damage_kind: DamagePreventionKind::Any,
                application_group: None,
                scope: None,
                aftermath: None,
            },
        );
        let _turn = scheduler::turn(&state).number;

        assert!(
            !apply_chosen_source_shield(
                &mut state,
                &catalog,
                &entry,
                creature_b,
                &DamagePreventionSubject::Controller,
                &DamagePreventionMode::Amount {
                    amount: AmountExpr::Fixed(0),
                },
                Some(Duration::UntilEndOfTurn),
            )
            .unwrap()
        );
        assert!(
            events::build_chosen_source_shield_modifier(
                creature_b,
                Some(DamageTarget::Player(CASTER)),
                Some(0),
                None,
                "Invalid chosen source shield".into(),
            )
            .is_err()
        );

        let applied = apply_chosen_source_shield(
            &mut state,
            &catalog,
            &entry,
            creature_b,
            &DamagePreventionSubject::Controller,
            &DamagePreventionMode::NextInstance,
            Some(Duration::UntilEndOfTurn),
        )
        .unwrap();
        assert!(applied);

        // Damage from non-chosen source is untouched.
        deal_damage_from(
            &mut state,
            &catalog,
            Some(creature_a),
            CASTER,
            DamageTarget::Player(CASTER),
            2,
            false,
        );
        assert_eq!(state.player(CASTER).unwrap().life, 38);

        // Next damage from chosen source is prevented once.
        deal_damage_from(
            &mut state,
            &catalog,
            Some(creature_b),
            OPPONENT,
            DamageTarget::Player(CASTER),
            4,
            false,
        );
        assert_eq!(state.player(CASTER).unwrap().life, 38);
        assert_eq!(prevented_events(&state), vec![4]);

        // Subsequent damage from chosen source is no longer prevented.
        deal_damage_from(
            &mut state,
            &catalog,
            Some(creature_b),
            OPPONENT,
            DamageTarget::Player(CASTER),
            3,
            false,
        );
        assert_eq!(state.player(CASTER).unwrap().life, 35);
    }

    #[test]
    fn chosen_source_redirection_redirects_only_chosen_source_and_validates_version() {
        let (catalog, mut state, mut entry, creature_a, creature_b) = setup_with_creatures(
            vec![TargetRequirement::Player],
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Target { slot: 0 },
                mode: DamagePreventionMode::NextInstance,
                damage_kind: DamagePreventionKind::Any,
                application_group: None,
                scope: None,
                aftermath: None,
            },
        );
        entry.object.targets = vec![Target::Player { seat: OPPONENT }];
        let _turn = scheduler::turn(&state).number;

        assert!(
            apply_chosen_source_redirection(
                &mut state,
                &catalog,
                &entry,
                creature_b,
                &DamagePreventionSubject::Controller,
                &DamagePreventionSubject::Target { slot: 0 },
                Some(Duration::UntilEndOfTurn),
                Some(99),
            )
            .is_err()
        );

        let applied = apply_chosen_source_redirection(
            &mut state,
            &catalog,
            &entry,
            creature_b,
            &DamagePreventionSubject::Controller,
            &DamagePreventionSubject::Target { slot: 0 },
            Some(Duration::UntilEndOfTurn),
            Some(1),
        )
        .unwrap();
        assert!(applied);

        // Damage from non-chosen source is not redirected.
        deal_damage_from(
            &mut state,
            &catalog,
            Some(creature_a),
            CASTER,
            DamageTarget::Player(CASTER),
            2,
            false,
        );
        assert_eq!(state.player(CASTER).unwrap().life, 38);
        assert_eq!(state.player(OPPONENT).unwrap().life, 40);

        // Damage from chosen source is redirected to opponent.
        deal_damage_from(
            &mut state,
            &catalog,
            Some(creature_b),
            OPPONENT,
            DamageTarget::Player(CASTER),
            4,
            false,
        );
        assert_eq!(state.player(CASTER).unwrap().life, 38);
        assert_eq!(state.player(OPPONENT).unwrap().life, 36);
    }

    #[test]
    fn create_damage_redirection_splits_next_1_damage_and_preserves_lifelink() {
        let (catalog, mut state, entry) = setup(
            vec![TargetRequirement::AnyTarget],
            Operation::CreateDamageRedirection {
                scope: DamageRedirectionScope::Subject {
                    subject: DamagePreventionSubject::Target { slot: 0 },
                },
                destination: DamageRedirectionDestination::Controller,
                maximum_damage: Some(1),
                consume_on_application: true,
            },
            vec![Target::Player { seat: OPPONENT }],
        );
        let applied = apply_redirection(
            &mut state,
            &catalog,
            &entry,
            DamageRedirectionScope::Subject {
                subject: DamagePreventionSubject::Target { slot: 0 },
            },
            DamageRedirectionDestination::Controller,
            Some(1),
            true,
        )
        .unwrap();
        assert!(applied);
        // Deal 3 lifelink damage to OPPONENT: 1 redirects to CASTER, 2 stays on OPPONENT,
        // and source controller gains 3 life total (CR 614.9 metadata preserved).
        let source = crate::game::events::DamageSource {
            object: None,
            controller: OPPONENT,
            keywords: DamageKeywords {
                lifelink: true,
                ..DamageKeywords::default()
            },
            colors: SourceColors::default(),
            protection_creature: None,
        };
        let progress = events::prepare_damage_with_catalog(
            &state,
            &catalog,
            vec![DamageProposal {
                source,
                target: DamageTarget::Player(OPPONENT),
                amount: 3,
                combat: false,
            }],
        )
        .unwrap();
        let DamageProgress::Complete(draft) = progress else {
            panic!("expected Complete damage progress");
        };
        events::commit_damage_with_catalog(&mut state, &catalog, draft).unwrap();
        assert_eq!(state.player(CASTER).unwrap().life, 39);
        assert_eq!(state.player(OPPONENT).unwrap().life, 41);
    }

    #[test]
    fn create_damage_redirection_controller_scope_redirects_player_and_remains_active() {
        let (catalog, mut state, entry) = setup(
            vec![TargetRequirement::AnyTarget],
            Operation::CreateDamageRedirection {
                scope: DamageRedirectionScope::ControllerAndControlledPermanents,
                destination: DamageRedirectionDestination::Target { slot: 0 },
                maximum_damage: None,
                consume_on_application: false,
            },
            vec![Target::Player { seat: OPPONENT }],
        );
        let applied = apply_redirection(
            &mut state,
            &catalog,
            &entry,
            DamageRedirectionScope::ControllerAndControlledPermanents,
            DamageRedirectionDestination::Target { slot: 0 },
            None,
            false,
        )
        .unwrap();
        assert!(applied);
        deal_damage_from(&mut state, &catalog, None, OPPONENT, DamageTarget::Player(CASTER), 2, false);
        deal_damage_from(&mut state, &catalog, None, OPPONENT, DamageTarget::Player(CASTER), 3, false);
        assert_eq!(state.player(CASTER).unwrap().life, 40);
        assert_eq!(state.player(OPPONENT).unwrap().life, 35);
    }

    fn creature_definition_with_stats(
        id: &str,
        name: &str,
        power: i32,
        toughness: i32,
    ) -> CardDefinition {
        let pin = "2".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: id.into(),
            name: name.into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec!["Bear".into()],
            power: Some(power),
            toughness: Some(toughness),
            keywords: vec![],
            colors: vec![ManaColor::Green],
            color_identity: vec![ManaColor::Green],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0, 0, 0, 0, 1, 0],
            }),
            aura_enchant: None,
            abilities: vec![crate::game::artifacts::fixture_ability(
                format!("{id}:spell"),
                AbilityKind::Spell,
                vec![],
                vec![],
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
    fn put_counters_aftermath_adds_plus_one_counters_to_target_creature() {
        use crate::game::artifacts::CounterKind;
        let aftermath = ShieldAftermath::PutCountersOnRecipient {
            counter: CounterKind::PlusOnePlusOne,
            per_prevented: 1,
        };
        let bear_id = "20000000-0000-0000-0000-0000000000b1";
        let op = Operation::CreateDamagePreventionShield {
            subject: DamagePreventionSubject::Target { slot: 0 },
            mode: DamagePreventionMode::Amount {
                amount: AmountExpr::Fixed(3),
            },
            damage_kind: DamagePreventionKind::Any,
            application_group: None,
            scope: None,
            aftermath: Some(aftermath.clone()),
        };
        let catalog = fixture_catalog_v6(vec![
            spell_definition(vec![TargetRequirement::Creature], op),
            creature_definition_with_stats(bear_id, "Bear", 2, 2),
        ])
        .unwrap();
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "fixture-test-of-faith".into(),
                seed: 11,
                first_player: CASTER,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer { label: "A".into(), life: 20 },
                    FixturePlayer { label: "B".into(), life: 20 },
                ],
                cards: vec![
                    FixtureCard {
                        definition: SPELL.into(),
                        owner: CASTER,
                        controller: CASTER,
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: bear_id.into(),
                        owner: CASTER,
                        controller: CASTER,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        let hand_id = state.objects_in(CASTER, Zone::Hand)[0];
        let spell_ref = state.card(hand_id).unwrap().reference();
        let stack_source = state.move_object(spell_ref, Zone::Stack, Some(CASTER)).unwrap();
        let bear_id_obj = state.objects_in(CASTER, Zone::Battlefield)[0];
        let bear = state.card(bear_id_obj).unwrap().reference();
        let entry = StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
            object: StackObject {
                controller: CASTER,
                kind: StackKind::Spell,
                source: Some(stack_source),
                program: ProgramRef {
                    card: SPELL.into(),
                    ability: Some(format!("{SPELL}{ABILITY_SUFFIX}")),
                },
                targets: vec![Target::Object { object: bear }],
            },
            instruction: 0,
            targets_checked: true,
        };
        assert!(apply(
            &mut state,
            &catalog,
            &entry,
            &DamagePreventionSubject::Target { slot: 0 },
            &DamagePreventionMode::Amount {
                amount: AmountExpr::Fixed(3),
            },
            DamagePreventionKind::Any,
            None,
            None,
            Some(&aftermath),
        )
        .unwrap());
        let proposal = DamageProposal {
            source: DamageSource {
                object: None,
                controller: OPPONENT,
                keywords: DamageKeywords::default(),
                colors: SourceColors::default(),
                protection_creature: Some(false),
            },
            target: DamageTarget::Object(bear),
            amount: 2,
            combat: false,
        };
        let DamageProgress::Complete(draft) =
            events::prepare_damage_with_catalog(&state, &catalog, vec![proposal]).unwrap()
        else {
            panic!("expected unambiguous damage resolution");
        };
        events::commit_damage_with_catalog(&mut state, &catalog, draft).unwrap();
        assert_eq!(
            state.object(bear).unwrap().counters.get("+1/+1").copied(),
            Some(2)
        );
        assert_eq!(state.object(bear).unwrap().marked_damage, 0);
    }

    #[test]
    fn gain_life_aftermath_heals_controller_for_prevented_damage() {
        let aftermath = ShieldAftermath::GainLifeToController { per_prevented: 1 };
        let (catalog, mut state, entry) = setup(
            vec![],
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Controller,
                mode: DamagePreventionMode::Amount {
                    amount: AmountExpr::Fixed(3),
                },
                damage_kind: DamagePreventionKind::Any,
                application_group: None,
                scope: None,
                aftermath: Some(aftermath.clone()),
            },
            vec![],
        );
        assert!(apply(
            &mut state,
            &catalog,
            &entry,
            &DamagePreventionSubject::Controller,
            &DamagePreventionMode::Amount {
                amount: AmountExpr::Fixed(3),
            },
            DamagePreventionKind::Any,
            None,
            None,
            Some(&aftermath),
        )
        .unwrap());
        deal_damage(&mut state, &catalog, CASTER, 5, false);
        // 3 prevented, 2 dealt, +3 life gained => 40 - 2 + 3 = 41.
        assert_eq!(state.player(CASTER).unwrap().life, 41);
    }

    #[test]
    fn comeuppance_reflects_to_creature_or_source_controller() {
        let aftermath =
            ShieldAftermath::DealDamageToPreventedSourceCreatureOrController { per_prevented: 1 };
        let attacker_id = "20000000-0000-0000-0000-0000000000c1";
        let op = Operation::CreateDamagePreventionShield {
            subject: DamagePreventionSubject::Controller,
            mode: DamagePreventionMode::All,
            damage_kind: DamagePreventionKind::Any,
            application_group: Some("$stack".into()),
            scope: None,
            aftermath: Some(aftermath.clone()),
        };
        let catalog = fixture_catalog_v6(vec![
            spell_definition(vec![], op),
            creature_definition_with_stats(attacker_id, "Attacker", 3, 4),
        ])
        .unwrap();
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "fixture-comeuppance".into(),
                seed: 13,
                first_player: CASTER,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer { label: "A".into(), life: 40 },
                    FixturePlayer { label: "B".into(), life: 40 },
                ],
                cards: vec![
                    FixtureCard {
                        definition: SPELL.into(),
                        owner: CASTER,
                        controller: CASTER,
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: attacker_id.into(),
                        owner: OPPONENT,
                        controller: OPPONENT,
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        let hand_id = state.objects_in(CASTER, Zone::Hand)[0];
        let spell_ref = state.card(hand_id).unwrap().reference();
        let stack_source = state.move_object(spell_ref, Zone::Stack, Some(CASTER)).unwrap();
        let atk_obj_id = state.objects_in(OPPONENT, Zone::Battlefield)[0];
        let attacker = state.card(atk_obj_id).unwrap().reference();
        let entry = StackEntry {
            id: StackId(7),
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
            object: StackObject {
                controller: CASTER,
                kind: StackKind::Spell,
                source: Some(stack_source),
                program: ProgramRef {
                    card: SPELL.into(),
                    ability: Some(format!("{SPELL}{ABILITY_SUFFIX}")),
                },
                targets: vec![],
            },
            instruction: 0,
            targets_checked: true,
        };
        assert!(apply(
            &mut state,
            &catalog,
            &entry,
            &DamagePreventionSubject::Controller,
            &DamagePreventionMode::All,
            DamagePreventionKind::Any,
            Some("$stack"),
            None,
            Some(&aftermath),
        )
        .unwrap());

        // Creature source reflects 3 damage back onto the creature.
        let creature_hit = DamageProposal {
            source: DamageSource {
                object: Some(attacker),
                controller: OPPONENT,
                keywords: DamageKeywords::default(),
                colors: SourceColors::default(),
                protection_creature: Some(true),
            },
            target: DamageTarget::Player(CASTER),
            amount: 3,
            combat: true,
        };
        // Noncreature source reflects 4 damage back onto the source's controller.
        let bolt_hit = DamageProposal {
            source: DamageSource {
                object: None,
                controller: OPPONENT,
                keywords: DamageKeywords::default(),
                colors: SourceColors::default(),
                protection_creature: Some(false),
            },
            target: DamageTarget::Player(CASTER),
            amount: 4,
            combat: false,
        };
        let DamageProgress::Complete(draft) =
            events::prepare_damage_with_catalog(&state, &catalog, vec![creature_hit, bolt_hit])
                .unwrap()
        else {
            panic!("expected unambiguous comeuppance resolution");
        };
        events::commit_damage_with_catalog(&mut state, &catalog, draft).unwrap();
        assert_eq!(state.player(CASTER).unwrap().life, 40);
        assert_eq!(state.object(attacker).unwrap().marked_damage, 3);
        assert_eq!(state.player(OPPONENT).unwrap().life, 36);
    }

    #[test]
    fn inkshield_aftermath_creates_tokens_for_prevented_combat_damage() {
        use crate::game::artifacts::{Keyword, TokenDefinition, fixture_catalog_v6_with_tokens};
        let token_id = format!("token:{SPELL}{ABILITY_SUFFIX}:0");
        let aftermath = ShieldAftermath::CreateTokens {
            token: token_id.clone().into(),
            per_prevented: 1,
        };
        let token_def = TokenDefinition {
            id: token_id.into(),
            parent_card: SPELL.into(),
            parent_ability: format!("{SPELL}{ABILITY_SUFFIX}"),
            instruction_path: None,
            definition_sha256: String::new(),
            name: "Inkling Token".into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            subtypes: vec!["Inkling".into()],
            colors: vec![ManaColor::White, ManaColor::Black],
            power: Some(2),
            toughness: Some(1),
            keywords: vec![Keyword::Flying],
            abilities: vec![],
        };
        let op = Operation::CreateDamagePreventionShield {
            subject: DamagePreventionSubject::Controller,
            mode: DamagePreventionMode::All,
            damage_kind: DamagePreventionKind::Combat,
            application_group: None,
            scope: None,
            aftermath: Some(aftermath.clone()),
        };
        let catalog =
            fixture_catalog_v6_with_tokens(vec![spell_definition(vec![], op)], vec![token_def])
                .unwrap();
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "fixture-inkshield".into(),
                seed: 17,
                first_player: CASTER,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer { label: "A".into(), life: 40 },
                    FixturePlayer { label: "B".into(), life: 40 },
                ],
                cards: vec![FixtureCard {
                    definition: SPELL.into(),
                    owner: CASTER,
                    controller: CASTER,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .unwrap();
        let hand_id = state.objects_in(CASTER, Zone::Hand)[0];
        let spell_ref = state.card(hand_id).unwrap().reference();
        let stack_source = state.move_object(spell_ref, Zone::Stack, Some(CASTER)).unwrap();
        let entry = StackEntry {
            id: StackId(9),
            note: None,
            public_announcement: None,
            paid_cost: None,
            previous_effect_result: None,
            action_announcement: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
            object: StackObject {
                controller: CASTER,
                kind: StackKind::Spell,
                source: Some(stack_source),
                program: ProgramRef {
                    card: SPELL.into(),
                    ability: Some(format!("{SPELL}{ABILITY_SUFFIX}")),
                },
                targets: vec![],
            },
            instruction: 0,
            targets_checked: true,
        };
        assert!(apply(
            &mut state,
            &catalog,
            &entry,
            &DamagePreventionSubject::Controller,
            &DamagePreventionMode::All,
            DamagePreventionKind::Combat,
            None,
            None,
            Some(&aftermath),
        )
        .unwrap());
        deal_damage(&mut state, &catalog, CASTER, 3, true);
        assert_eq!(state.player(CASTER).unwrap().life, 40);
        assert_eq!(state.objects_in(CASTER, Zone::Battlefield).len(), 3);
    }
}
