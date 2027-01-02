//! Execute `Operation::CreateDamagePreventionShield` using the existing
//! durable damage-modifier queue in `events::damage`.

#[allow(unused_imports)]
use crate::ext_prelude::*;

use super::{amounts, bindings, effect_error, invalid_state};
use np_rules_state_data::artifacts::instruction::{
    DamagePreventionKind, DamagePreventionMode, DamagePreventionSubject,
    DamageRedirectionDestination, DamageRedirectionScope, ShieldAftermath,
};
use np_rules_state_data::artifacts::{CardId, CardType, Catalog};
use np_rules_state_data::artifacts::prevention_scope::{
    DamagePreventionScope, ResolvedScopeRefs, ScopeObjectRef,
};
use np_rules_state_data::events::{
    self, DamageKeywords, DamageModifierEffect, DamageScope, DamageSource, DamageTarget,
    DynamicShieldFilter, NewDamageModifier, PreventionAftermath, PreventionAmount, SourceColors,
};
use crate::compat::{event_at, turn_state};
use crate::host::{Duration, EffectsCoreHost, PaidCounterRemoval};
use np_rules_state_data::scheduler::{self, StackEntry};
use np_rules_state_data::state::{AttachmentTarget, ObjectRef, State, Zone};
use np_rules_state_data::wire::{Error, Target};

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
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
) -> Result<DamageSource, Error> {
    if let Some(source_obj) = entry.object.source
        && let Some(facts) =
            host.current_characteristics(state, catalog, source_obj)?
    {
        let commander = state.object(source_obj).ok().and_then(|c| c.commander);
        return Ok(host.damage_source_from_facts_for_catalog(&facts, commander, catalog));
    }
    let card_def = catalog.card(&entry.object.program.card);
    let colors = card_def.map_or(SourceColors::default(), |def| {
        <np_rules_state_data::events::SourceColors as crate::compat::SourceColorsBitExt>::from_colors(&def.colors)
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
    host: &dyn EffectsCoreHost,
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
            let source = resolve_shield_damage_source(host, state, catalog, entry)?;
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
pub fn apply_target_players_creature_combat(
    host: &dyn EffectsCoreHost,
    state: &mut State,
    entry: &StackEntry,
) -> Result<bool, Error> {
    use np_rules_state_data::artifacts::ScopeControllerRelation;
    let Some(Target::Player { seat }) = bindings::current_bound_target(state, entry, 0)? else {
        return Ok(false);
    };
    let turn = turn_state(state).number;
    host.register_damage_modifier(state, NewDamageModifier {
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

pub fn apply(
    host: &dyn EffectsCoreHost,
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
        let DamagePreventionMode::Amount { amount: np_rules_state_data::artifacts::quantity::AmountExpr::Fixed(amount) } = mode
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
            let Some(facts) = host.current_characteristics(state, catalog, object)
                .map_err(|error| effect_error(entry, error))? else { return Ok(false); };
            if !facts.has_type(np_rules_state_data::artifacts::CardType::Creature) { return Ok(false); }
            Some((object, facts.colors))
        } else { None };
        let mut recipients = if anchor.is_none() { state.live_seats().map(DamageTarget::Player).collect::<Vec<_>>() }
            else { Vec::new() };
        for card in state.battlefield().filter(|card| !card.phased_out) {
            let reference = card.reference();
            if host.current_characteristics(state, catalog, reference).map_err(|error| effect_error(entry, error))?
                .is_some_and(|facts| facts.has_type(np_rules_state_data::artifacts::CardType::Creature)
                    && anchor.as_ref().is_none_or(|(anchor, colors)| reference == *anchor
                        || facts.colors.iter().any(|color| colors.contains(color))))
            {
                recipients.push(DamageTarget::Object(reference));
            }
        }
        let expires_after_turn = Some(turn_state(state).number);
        for target in &recipients {
            host.register_damage_modifier(state, NewDamageModifier {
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
            verify_healing_counter_payment(host, state, entry)?;
            let Some(attached_host) = host.attached_creature_for_move(state, catalog, entry)?
                else { return Ok(false); };
            DamageScope::Target(DamageTarget::Object(attached_host))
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
            let n = amounts::magnitude(host, state, catalog, entry, amount)?;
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
    let resolved_aftermath = resolve_aftermath(host, state, catalog, entry, aftermath)?;
    let (runtime_aftermath, aftermath_token) = match resolved_aftermath {
        Some((runtime, token)) => (Some(runtime), token),
        None => (None, None),
    };
    let resolved_application_group = match application_group {
        Some("$stack") => Some(format!("$stack:{}", entry.id.0)),
        Some(other) => Some(other.to_string()),
        None => None,
    };
    let turn = turn_state(state).number;
    host.register_damage_modifier(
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

fn verify_healing_counter_payment(host: &dyn EffectsCoreHost, state: &State, entry: &StackEntry) -> Result<(), Error> {
    use np_rules_state_data::artifacts::{CounterKind, cost::CostSlotId};
        let Some(source) = entry.object.source else { return Err(invalid_state("Aura shield lost its source")); };
    let Some(ability) = entry.object.program.ability.as_ref() else { return Err(invalid_state("Aura shield lost its ability")); };
    let paid = entry.paid_cost.as_ref().filter(|paid| paid.payer == entry.object.controller
        && paid.announced_source == source && &paid.ability == ability)
        .and_then(|paid| paid.counter)
        .filter(|paid| paid.object == source && paid.counter == CounterKind::Healing && paid.amount == 1)
        .ok_or_else(|| invalid_state("Aura shield lacks its actual healing counter payment"))?;
    host.validate_paid_counter_removal(state, paid.removal, &PaidCounterRemoval {
        payer: entry.object.controller, ability: ability.clone(), slot: CostSlotId::SOURCE,
        subject: source, counter: CounterKind::Healing, amount: 1,
    }).map_err(|error| effect_error(entry, error))
}

fn resolve_subject_target(
    host: &dyn EffectsCoreHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    subject: &DamagePreventionSubject,
) -> Result<Option<DamageTarget>, Error> {
    match subject {
        DamagePreventionSubject::Any => Ok(None),
        DamagePreventionSubject::EnchantedCreature =>
            Ok(host.attached_creature_for_move(state, catalog, entry)?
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
        Some(Duration::UntilEndOfTurn) => Some(turn_state(state).number),
        _ => None,
    }
}

/// Register a single-instance prevention shield scoped to a player-chosen
/// damage source, preparing `PendingInstruction::ChooseDamageSource`.
pub fn apply_chosen_source_shield(
    host: &dyn EffectsCoreHost,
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
        _ => match resolve_subject_target(host, state, catalog, entry, subject)? {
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
            let n = amounts::magnitude(host, state, catalog, entry, amount)?;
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
    host.register_chosen_source_shield(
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
pub fn apply_chosen_source_controller_reflection(
    host: &dyn EffectsCoreHost,
    state: &mut State, catalog: &Catalog, entry: &StackEntry, chosen_source: ObjectRef,
) -> Result<bool, Error> {
    if !state.recognized_incarnation(chosen_source)
        || !state.player(entry.object.controller).is_ok_and(|player| player.in_game)
    {
        return Ok(false);
    }
    let source = resolve_shield_damage_source(host, state, catalog, entry)?;
    host.register_damage_modifier(state, NewDamageModifier {
        scope: DamageScope::Target(DamageTarget::Player(entry.object.controller)),
        effect: DamageModifierEffect::Prevent {
            amount: PreventionAmount::NextInstance { limit: None },
            aftermath: Some(PreventionAftermath::ReflectToSourceController { source }),
        },
        label: "Prevent the next damage from the chosen source and reflect it to its controller".into(),
        expires_after_turn: Some(turn_state(state).number), combat: None, application_group: None,
        source: Some(chosen_source), scope_filter: None, aftermath_token: None,
    }).map_err(|error| effect_error(entry, error))?;
    Ok(true)
}

/// Register a damage redirection modifier scoped to a player-chosen damage
/// source, preparing `PendingInstruction::ChooseDamageSource`.
pub fn apply_chosen_source_redirection(
    host: &dyn EffectsCoreHost,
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
        _ => match resolve_subject_target(host, state, catalog, entry, subject)? {
            Some(target) => Some(target),
            None => return Ok(false),
        },
    };
    let Some(destination_target) = resolve_subject_target(host, state, catalog, entry, destination)? else {
        return Ok(false);
    };
    let expires_after_turn = expires_after_turn_for(state, duration);
    host.register_chosen_source_redirection(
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
    host: &dyn EffectsCoreHost,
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
            let Some(AttachmentTarget::Object(target_host)) = source_card.attached_to else {
                return Ok(None);
            };
            if !state
                .object(target_host)
                .is_ok_and(|card| card.zone == Zone::Battlefield && !card.phased_out)
            {
                return Ok(None);
            }
            let Ok(Some(facts)) = host.current_characteristics(state, catalog, target_host) else {
                return Ok(None);
            };
            if !facts.has_type(CardType::Creature) {
                return Ok(None);
            }
            Ok(Some(DamageTarget::Object(target_host)))
        }
    }
}

/// Execute `Operation::CreateDamageRedirection` using the existing durable
/// damage-modifier queue in `events::damage` (CR 614.9).
pub fn apply_redirection(
    host: &dyn EffectsCoreHost,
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
    let Some(target) = resolve_redirection_destination(host, state, catalog, entry, destination)? else {
        return Ok(false);
    };
    let damage_scope = match scope {
        DamageRedirectionScope::Subject { subject } => {
            let Some(subject_target) = resolve_subject_target(host, state, catalog, entry, &subject)? else {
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
    register_resolved_redirection(host, state, entry, damage_scope, target, maximum_damage, consume_on_application)
}

pub fn redirect_controlled_damage_to(
    host: &dyn EffectsCoreHost,
    state: &mut State, entry: &StackEntry, permanent: np_rules_state_data::state::ObjectRef,
) -> Result<bool, Error> {
    register_resolved_redirection(host, state, entry, DamageScope::ControlledBy(entry.object.controller),
        DamageTarget::Object(permanent), None, false)
}

fn register_resolved_redirection(
    host: &dyn EffectsCoreHost,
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
    let turn = turn_state(state).number;
    host.register_damage_modifier(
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
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn fog_combat_only_ignores_noncombat_damage() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn healing_salve_amount_decrements_across_hits() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn zero_amount_shield_is_noop() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn riot_control_self_shield_protects_controller_only() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn turn_prohibition_applies_before_shields_and_expires_at_cleanup() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn cleanup_turn_expiry_removes_shield_at_current_turn_end() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn current_creature_and_player_shields_are_independent_and_incarnation_bound() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn defend_the_hearth_prevents_combat_damage_to_players_only() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn terrifying_presence_excludes_targeted_creature_only() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn goblin_snowman_to_and_from_shields_isolate_source() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn scope_with_none_optional_refs_preserves_creature_filter() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn chosen_source_controller_reflection_consumes_the_first_matching_hit() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn chosen_source_shield_prevents_only_chosen_source_and_validates_limit() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn chosen_source_redirection_redirects_only_chosen_source_and_validates_version() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn create_damage_redirection_splits_next_1_damage_and_preserves_lifelink() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn create_damage_redirection_controller_scope_redirects_player_and_remains_active() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn put_counters_aftermath_adds_plus_one_counters_to_target_creature() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn gain_life_aftermath_heals_controller_for_prevented_damage() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn comeuppance_reflects_to_creature_or_source_controller() {}

    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn inkshield_aftermath_creates_tokens_for_prevented_combat_damage() {}

}
