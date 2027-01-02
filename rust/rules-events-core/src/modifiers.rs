#[allow(unused_imports)]
use crate::ext_prelude::*;

pub use np_rules_state_data::events::modifiers::{CatalogModifier, ScopedPreventionRule};

use super::{
    DamageModifier, DamageModifierEffect, DamageProposal, DamageScope, DamageSource, DamageTarget,
    EventError, EventKind, EventsCoreHost, ModifierId, NewDamageModifier, PreventionAftermath,
    PreventionAmount,
};
use super::CounterRemovalSpec;
use np_card_program::artifacts::damage_rules::{
    DamagePreventionAftermath, DamageRecipientPredicate, DamageRuleContext, LinkedDamageFacts,
    LinkedPrevention, PreventionProhibition, PreventionProhibitionScope,
};
use np_card_program::artifacts::{
    AbilityDefinition, AbilityId, AbilityKind, CardDefinition, CardType, CounterKind,
    DamageRule, ManaColor, ObjectPredicate,
};
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::combat::CombatEvent;
use crate::host::MatchContext;
use np_rules_state_data::state::{ObjectKind, ObjectRef, SeatId, State, Zone};
use serde::{Deserialize, Serialize};

pub const CATALOG_MODIFIER_ID: u64 = 1 << 63;
pub const PROTECTION_MODIFIER_ID: u64 = 3 << 62;
pub const SHIELD_COUNTER_MODIFIER_ID: u64 = 7 << 61;

fn default_recipient() -> DamageRecipientPredicate {
    DamageRecipientPredicate::Any
}

fn is_any_recipient(recipient: &DamageRecipientPredicate) -> bool {
    *recipient == DamageRecipientPredicate::Any
}


pub trait CatalogModifierExt: Sized {
    fn matches(
        &self,
        source: DamageSource,
        combat: bool,
        target_object: Option<ObjectRef>,
        target_controller: SeatId,
        target_is_player: bool,
        target_types: &[CardType],
    ) -> bool;
    fn matches_with_subtypes(
        &self,
        source: DamageSource,
        combat: bool,
        target_object: Option<ObjectRef>,
        target_controller: SeatId,
        target_is_player: bool,
        target_types: &[CardType],
        target_is_snow: bool,
        target_is_attacking: bool,
        target_subtypes: &[String],
    ) -> bool;
}

impl CatalogModifierExt for CatalogModifier {
    fn matches(
        &self,
        source: DamageSource,
        combat: bool,
        target_object: Option<ObjectRef>,
        target_controller: SeatId,
        target_is_player: bool,
        target_types: &[CardType],
    ) -> bool {
        self.matches_with_subtypes(
            source,
            combat,
            target_object,
            target_controller,
            target_is_player,
            target_types,
            false,
            false,
            &[],
        )
    }
    fn matches_with_subtypes(
        &self,
        source: DamageSource,
        combat: bool,
        target_object: Option<ObjectRef>,
        target_controller: SeatId,
        target_is_player: bool,
        target_types: &[CardType],
        target_is_snow: bool,
        target_is_attacking: bool,
        target_subtypes: &[String],
    ) -> bool {
        if self.combat.is_some_and(|required| required != combat) {
            return false;
        }
        if let Some(scope) = self.linked {
            return scope.matches(DamageRuleContext {
                rule_controller: self.controller,
                target_controller,
                target_is_player,
                target_types,
                is_combat: combat,
                source_is_self: source.object == Some(self.provider),
                source_matches_predicate: false,
                source_untapped: false,
                is_rule_controller_turn: false,
                linked: LinkedDamageFacts {
                    source_is_attached: self.attached_object.is_some() && self.attached_object == source.object,
                    source_is_controlled_creature: self.qualified_sources.contains(&source),
                    target_is_attached: self.attached_object.is_some() && self.attached_object == target_object,
                    target_is_self: target_object == Some(self.provider),
                    target_is_snow,
                    target_is_attacking,
                    target_matches_predicate: false,
                },
            });
        }
        if let Some(recipients) = &self.qualified_recipients {
            return !target_is_player
                && target_object.is_some_and(|object| recipients.contains(&object))
                && self.qualified_sources.contains(&source);
        }
        if self.recipient_exclude_self
            && !target_is_player
            && target_object == Some(self.provider)
        {
            return false;
        }
        let recipient_ok = if self.recipient
            == DamageRecipientPredicate::ChosenPlayerOrControlledPermanent
        {
            self.chosen_player
                .is_some_and(|seat| target_controller == seat)
        } else if self.include_controller
            && target_is_player
            && target_controller == self.controller
        {
            true
        } else if !self.recipient.matches_recipient_with_refs(
            self.controller,
            Some(self.provider),
            self.attached_object,
            target_object,
            target_controller,
            target_is_player,
            target_types,
        ) {
            false
        } else if let Some(required_subtype) = self.recipient_subtype.as_deref() {
            !target_is_player
                && target_subtypes
                    .iter()
                    .any(|st| st.eq_ignore_ascii_case(required_subtype))
        } else {
            true
        };
        if !recipient_ok {
            return false;
        }
        self.qualified_sources.contains(&source)
    }
}


pub trait ScopedPreventionRuleExt: Sized {
    fn prohibits(&self, proposal: &DamageProposal, source_is_creature: bool) -> bool;
}

impl ScopedPreventionRuleExt for ScopedPreventionRule {
    fn prohibits(&self, proposal: &DamageProposal, source_is_creature: bool) -> bool {
        if self.combat_only && !proposal.combat {
            return false;
        }
        match self.scope {
            PreventionProhibitionScope::Global => true,
            PreventionProhibitionScope::AllCombat => proposal.combat,
            PreventionProhibitionScope::SelfSource => proposal.source.object == Some(self.provider),
            PreventionProhibitionScope::ControllerCreatures => {
                proposal.source.controller == self.controller && source_is_creature
            }
            PreventionProhibitionScope::Predicate => {
                self.qualified_sources.contains(&proposal.source)
            }
        }
    }
}

fn collect_damage_sources(
    proposals: &[DamageProposal],
    active: &[DamageModifier],
) -> Vec<(DamageSource, ([ManaColor; 5], usize))> {
    proposals
        .iter()
        .map(|proposal| proposal.source)
        .chain(
            active
                .iter()
                .filter_map(|modifier| match modifier.spec.effect {
                    DamageModifierEffect::Prevent {
                        aftermath: Some(PreventionAftermath::Reflect { source, .. }),
                        ..
                    } => Some(source),
                    _ => None,
                }),
        )
        .map(|source| (source, source.colors.unpack()))
        .collect()
}

pub fn is_source_predicate_sealed(predicate: &ObjectPredicate) -> bool {
    predicate.zones.is_empty()
        && predicate.types_all.is_empty()
        && predicate.types_any.is_empty()
        && predicate.types_none.is_empty()
        && predicate.subtypes_all.is_empty()
        && predicate.subtypes_any.is_empty()
        && predicate.legendary.is_none()
        && !predicate.is_source
        && predicate.is_source_attached_object.is_none()
        && !predicate.exclude_attached_object
        && predicate.token.is_none()
        && predicate.mana_value.is_none()
        && predicate.counter_absence.is_none()
        && !predicate.needs_completed_facts()
}

fn is_source_unblocked(host: &dyn EventsCoreHost, state: &State, source: ObjectRef) -> bool {
    let combat = &state.combat;
    let Some(attack) = combat.attacks.iter().find(|attack| attack.assignment.attacker == source).map(|a| a.assignment) else {
        return false;
    };
    if host
        .effective_blocks(state)
        .iter()
        .any(|pair| pair.attacker == source)
        || combat.blocks.iter().any(|pair| pair.assignment.attacker == source)
    {
        return false;
    }
    if let Some(declaration) = host.attack_scope_receipt(state) {
        let band_members = combat
            .attack_bands
            .iter()
            .find(|band| band.members.contains(&source))
            .map(|band| band.members.as_slice());
        let was_blocked_in_events =
            super::events_after(state, declaration)
                .iter()
                .any(|event| match &event.kind {
                    EventKind::Combat(CombatEvent::BlockersDeclared { blockers, .. }) => {
                        blockers.iter().any(|pair| {
                            pair.attacker == source
                                || band_members
                                    .is_some_and(|members| members.contains(&pair.attacker))
                        })
                    }
                    EventKind::Combat(CombatEvent::BlockingPairs { pairs, .. }) => {
                        pairs.iter().any(|pair| {
                            pair.attacker == source
                                || band_members
                                    .is_some_and(|members| members.contains(&pair.attacker))
                        })
                    }
                    _ => false,
                });
        if was_blocked_in_events {
            return false;
        }
    }
    combat.blockers_declared.contains(&attack.defender)
}

#[allow(clippy::too_many_arguments)]
fn matches_damage_source(
    host: &dyn EventsCoreHost,
    state: &State,
    catalog: &Catalog,
    source: DamageSource,
    colors: &[ManaColor],
    predicate: &ObjectPredicate,
    context: MatchContext,
    require_untapped: bool,
    source_controller_turn_only: bool,
    source_unblocked: bool,
) -> Result<bool, EventError> {
    if source_controller_turn_only && source.controller != state.active_player() {
        return Ok(false);
    }
    if source_unblocked {
        let Some(object) = source.object else {
            return Ok(false);
        };
        if !is_source_unblocked(host, state, object) {
            return Ok(false);
        }
    }
    if require_untapped {
        let Some(object) = source.object else {
            return Ok(false);
        };
        if !state
            .object(object)
            .is_ok_and(|card| card.zone == Zone::Battlefield && !card.tapped)
        {
            return Ok(false);
        }
    }
    if is_source_predicate_sealed(predicate) {
        return Ok(host.layers_matches_source_facts(
            source.object,
            source.controller,
            colors,
            predicate,
            context,
        ));
    }
    let Some(object) = source.object else {
        return Ok(false);
    };
    if predicate.is_source_attached_object.is_some() || predicate.exclude_attached_object {
        let Some(provider) = context.source else {
            return Ok(false);
        };
        let Some(link) = host
            .current_object_attachment(state, provider)
            .map_err(EventError::Dependency)?
        else {
            return Ok(false);
        };
        let attached = link.recipient == object;
        if predicate.is_source_attached_object.is_some_and(|required| required != attached)
            || (predicate.exclude_attached_object && attached)
        {
            return Ok(false);
        }
        let mut remaining = predicate.clone();
        remaining.is_source_attached_object = None;
        remaining.exclude_attached_object = false;
        return matches_damage_source(
            host, state, catalog, source, colors, &remaining, context, false, false, false,
        );
    }
    if np_card_program::artifacts::damage_rules::prevention_reads_departed_source(predicate) {
        let requires_enchanted = predicate.state_predicate.as_ref().is_some_and(|state|
            state.enchanted == Some(true));
        let live = host
            .current_characteristics(state, catalog, object)
            .map_err(EventError::Dependency)?;
        let departed = host.departure(state, object);
        if requires_enchanted {
            let enchanted = if let Ok(card) = state.object(object) {
                host.attachment_flags(state, catalog, card).1
            } else {
                departed.and_then(|receipt| receipt.damage_while_enchanted()) == Some(true)
            };
            if !enchanted { return Ok(false); }
        }
        let mut characteristic_only = predicate.clone();
        characteristic_only.state_predicate = None;
        return Ok(live.as_ref().or_else(|| departed.and_then(|receipt| receipt.effective()))
            .is_some_and(|facts| host.layers_matches(facts, &characteristic_only, context)));
    }
    let Ok(card) = state.object(object) else {
        return Ok(false);
    };
    if let Some(required_token) = predicate.token
        && required_token != (card.kind == ObjectKind::Token)
    {
        return Ok(false);
    }
    if let Some(counter_name) = predicate.counter_absence.as_deref()
        && card.counters.get(counter_name).copied().unwrap_or(0) != 0
    {
        return Ok(false);
    }
    if catalog.schema_version() < 4 {
        return Ok(host.layers_matches_source_facts(
            source.object,
            source.controller,
            colors,
            predicate,
            context,
        ));
    }
    let Some(facts) = host
        .current_characteristics(state, catalog, object)
        .map_err(EventError::Dependency)?
    else {
        return Ok(false);
    };
    if predicate.token.is_some() || predicate.counter_absence.is_some() {
        let mut stripped = predicate.clone();
        stripped.token = None;
        stripped.counter_absence = None;
        return Ok(host.layers_matches(&facts, &stripped, context));
    }
    Ok(host.layers_matches(&facts, predicate, context))
}

fn for_each_live_battlefield_ability(
    host: &dyn EventsCoreHost,
    state: &State,
    catalog: &Catalog,
    stale_roster_message: &'static str,
    mut f: impl FnMut(ObjectRef, SeatId, &CardDefinition, &AbilityDefinition) -> Result<(), EventError>,
) -> Result<(), EventError> {
    for seat in state.live_seats() {
        for &id in state.objects_in(seat, Zone::Battlefield) {
            let card = state
                .card(id)
                .ok_or(EventError::Invalid(stale_roster_message))?;
            if card.face_down || card.phased_out {
                continue;
            }
            let definition = catalog
                .card(&card.definition)
                .ok_or(EventError::Invalid("damage modifier has no loaded source"))?;
            for ability in host.card_live_programs(definition, card) {
                if !host.component_ability_active(state, card, definition, &ability.id) {
                    continue;
                }
                f(card.reference(), card.controller, definition, ability)?;
            }
        }
    }
    Ok(())
}

pub fn gather(
    host: &dyn EventsCoreHost,
    state: &State,
    catalog: &Catalog,
    proposals: &[DamageProposal],
    active: &[DamageModifier],
) -> Result<Vec<CatalogModifier>, EventError> {
    let (modifiers, counter_removal_specs) =
        gather_with_counter_removals(host, state, catalog, proposals, active)?;
    if !counter_removal_specs.is_empty() {
        return Err(EventError::Unsupported(
            "PreventAndRemoveCounter requires DamageBasis::capture to use gather_with_counter_removals",
        ));
    }
    Ok(modifiers)
}

pub fn gather_with_counter_removals(
    host: &dyn EventsCoreHost,
    state: &State,
    catalog: &Catalog,
    proposals: &[DamageProposal],
    active: &[DamageModifier],
) -> Result<(Vec<CatalogModifier>, Vec<(ModifierId, CounterRemovalSpec)>), EventError> {
    host.profile_scope("events.damage_modifiers");
    let sources = collect_damage_sources(proposals, active);
    let mut modifiers = Vec::new();
    let mut counter_removal_specs = Vec::new();
    for_each_live_battlefield_ability(
        host,
        state,
        catalog,
        "damage modifier roster is stale",
        |provider, controller, definition, ability| {
            let AbilityKind::DamageRule { rule } = &ability.kind else {
                return Ok(());
            };
            let mut recipient_subtype: Option<String> = None;
            let mut recipient_exclude_self = false;
            let mut include_controller = false;
            let mut source_must_be_self = false;
            let default_predicate = ObjectPredicate::default();
            let controlled_plain = ObjectPredicate {
                controller: np_card_program::artifacts::ControllerRelation::ContextController,
                ..Default::default()
            };
            let mut chosen_damage_type = None;
            let mut linked = None;
            let mut qualified_recipients = None;
            let controlled_creature;
            let (
                predicate,
                recipient,
                combat,
                source_untapped,
                source_controller_turn_only,
                source_unblocked,
                application_group,
                scope,
                effect,
                label,
                counter_removal,
            ) = match rule {
                DamageRule::AddProviderCounterToOpponentDamage { counter } => {
                    rule.validate().map_err(EventError::Dependency)?;
                    let amount = state.counter_kind_count(provider, *counter)?;
                    if amount == 0 { return Ok(()); }
                    (
                        &controlled_plain, DamageRecipientPredicate::OpponentOrOpponentPermanent,
                        None, false, false, false, None, DamageScope::Any,
                        DamageModifierEffect::Add { amount },
                        format!("{} adds {amount} to this damage", definition.name), None,
                    )
                }
                DamageRule::DoubleControlledChosenTypeDamage => {
                    let Some(chosen) = state.chosen_creature_type(provider) else { return Ok(()); };
                    chosen_damage_type = Some(chosen);
                    (
                        &controlled_plain, DamageRecipientPredicate::Any,
                        None, false, false, false, None, DamageScope::Any,
                        DamageModifierEffect::Multiply { factor: 2 },
                        format!("{} doubles this damage", definition.name), None,
                    )
                }
                DamageRule::AddAmount {
                    source,
                    recipient,
                    combat,
                    amount,
                } => {
                    rule.validate().map_err(|_| {
                        EventError::Unsupported("unrepresented additive damage predicate")
                    })?;
                    let scope = if let Some((color, _)) = rule.closed_addition() {
                        DamageScope::ControllerSourcesToOpponents { controller, color }
                    } else {
                        DamageScope::Any
                    };
                    (
                        source,
                        *recipient,
                        *combat,
                        false,
                        false,
                        false,
                        None,
                        scope,
                        DamageModifierEffect::Add { amount: *amount },
                        format!("{} adds {amount} to this damage", definition.name),
                        None,
                    )
                }
                DamageRule::Multiply {
                    factor,
                    source,
                    recipient,
                    combat,
                } => {
                    rule.validate().map_err(|_| {
                        EventError::Unsupported("unrepresented multiplicative damage rule")
                    })?;
                    (
                        source,
                        *recipient,
                        *combat,
                        false,
                        false,
                        false,
                        None,
                        DamageScope::Any,
                        DamageModifierEffect::Multiply { factor: *factor },
                        format!("{} multiplies this damage by {factor}", definition.name),
                        None,
                    )
                }
                DamageRule::PreventAmount {
                    amount,
                    source,
                    recipient,
                    combat,
                    source_untapped,
                } => {
                    rule.validate().map_err(|_| {
                        EventError::Unsupported("unrepresented fixed prevention damage rule")
                    })?;
                    (
                        source,
                        *recipient,
                        *combat,
                        *source_untapped,
                        false,
                        false,
                        None,
                        DamageScope::Any,
                        DamageModifierEffect::Prevent {
                            amount: PreventionAmount::Fixed { amount: *amount },
                            aftermath: None,
                        },
                        format!("{} prevents {amount} of this damage", definition.name),
                        None,
                    )
                }
                DamageRule::PreventLinked { scope } => {
                    if matches!(scope, LinkedPrevention::ByAttached { .. } | LinkedPrevention::ToOrByAttached { .. })
                        && host.current_object_attachment(state, provider)
                            .map_err(EventError::Dependency)?.is_none()
                    {
                        return Ok(());
                    }
                    linked = Some(*scope);
                    let filter = if *scope == LinkedPrevention::CombatToOrByControlledCreature {
                        controlled_creature = ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            controller: np_card_program::artifacts::ControllerRelation::ContextController,
                            types_all: vec![CardType::Creature],
                            ..ObjectPredicate::default()
                        };
                        &controlled_creature
                    } else {
                        &default_predicate
                    };
                    (
                        filter,
                        DamageRecipientPredicate::Any,
                        None,
                        false,
                        false,
                        false,
                        None,
                        DamageScope::Any,
                        DamageModifierEffect::Prevent {
                            amount: PreventionAmount::All,
                            aftermath: None,
                        },
                        format!("{} prevents all of this damage", definition.name),
                        None,
                    )
                }
                DamageRule::PreventMatchingPermanent {
                    source, recipient, combat, amount,
                } => {
                    rule.validate().map_err(EventError::Dependency)?;
                    qualified_recipients = Some(host.layers_select_battlefield(
                        state,
                        catalog,
                        recipient,
                        MatchContext { controller, source: Some(provider) },
                    ).map_err(EventError::Dependency)?);
                    (
                        source,
                        DamageRecipientPredicate::AnyPermanent,
                        *combat,
                        false,
                        false,
                        false,
                        None,
                        DamageScope::Any,
                        DamageModifierEffect::Prevent {
                            amount: amount.map_or(
                                PreventionAmount::All,
                                |amount| PreventionAmount::Fixed { amount },
                            ),
                            aftermath: None,
                        },
                        format!("{} prevents damage to matching permanents", definition.name),
                        None,
                    )
                }
                DamageRule::PreventAll {
                    source,
                    recipient,
                    combat,
                    source_controller_turn_only,
                    application_group,
                } => {
                    rule.validate().map_err(|_| {
                        EventError::Unsupported("unrepresented prevent-all damage rule")
                    })?;
                    (
                        source,
                        *recipient,
                        *combat,
                        false,
                        *source_controller_turn_only,
                        false,
                        application_group.clone(),
                        DamageScope::Any,
                        DamageModifierEffect::Prevent {
                            amount: PreventionAmount::All,
                            aftermath: None,
                        },
                        format!("{} prevents all of this damage", definition.name),
                        None,
                    )
                }
                DamageRule::PreventHalfRoundedUp {
                    source,
                    recipient,
                    combat,
                } => {
                    rule.validate().map_err(|_| {
                        EventError::Unsupported("unrepresented half-prevention damage rule")
                    })?;
                    (
                        source,
                        *recipient,
                        *combat,
                        false,
                        false,
                        false,
                        None,
                        DamageScope::Any,
                        DamageModifierEffect::Prevent {
                            amount: PreventionAmount::HalfRoundedUp,
                            aftermath: None,
                        },
                        format!(
                            "{} prevents half of this damage, rounded up",
                            definition.name
                        ),
                        None,
                    )
                }
                DamageRule::ProhibitPrevention(_)
                | DamageRule::ProhibitPreventionScoped { .. } => return Ok(()),
                DamageRule::PreventAndRemoveCounter {
                    source,
                    recipient,
                    combat,
                    counter_name,
                    amount,
                    require_counter,
                } => {
                    rule.validate().map_err(|_| {
                        EventError::Unsupported(
                            "unrepresented counter-removal prevention damage rule",
                        )
                    })?;
                    let live_count = state.counter_count(provider, counter_name)?;
                    if *require_counter && live_count == 0 {
                        return Ok(());
                    }
                    let prevention_amount = match amount {
                        Some(fixed) => PreventionAmount::Fixed { amount: *fixed },
                        None => PreventionAmount::All,
                    };
                    let label = match amount {
                        Some(fixed) => format!(
                            "{} prevents {fixed} of this damage and removes a {counter_name} counter",
                            definition.name
                        ),
                        None => format!(
                            "{} prevents all of this damage and removes a {counter_name} counter",
                            definition.name
                        ),
                    };
                    let spec = CounterRemovalSpec {
                        subject: provider,
                        counter_name: counter_name.clone(),
                        require_counter: *require_counter,
                        remaining: live_count,
                    };
                    (
                        source,
                        *recipient,
                        *combat,
                        false,
                        false,
                        false,
                        None,
                        DamageScope::Any,
                        DamageModifierEffect::Prevent {
                            amount: prevention_amount,
                            aftermath: None,
                        },
                        label,
                        Some(spec),
                    )
                }
                DamageRule::RedirectToSource {
                    source,
                    recipient,
                    combat,
                    redirector_untapped,
                    source_unblocked,
                } => {
                    rule.validate().map_err(|_| {
                        EventError::Unsupported("unrepresented redirect-to-source damage rule")
                    })?;
                    if *redirector_untapped
                        && !state
                            .object(provider)
                            .is_ok_and(|card| card.zone == Zone::Battlefield && !card.tapped)
                    {
                        return Ok(());
                    }
                    (
                        source,
                        *recipient,
                        *combat,
                        false,
                        false,
                        *source_unblocked,
                        None,
                        DamageScope::Any,
                        DamageModifierEffect::Redirect {
                            target: DamageTarget::Object(provider),
                        },
                        format!("{} redirects this damage to itself", definition.name),
                        None,
                    )
                }
                DamageRule::RedirectToAttached {
                    source,
                    recipient,
                    combat,
                    required_type,
                } => {
                    rule.validate().map_err(|_| {
                        EventError::Unsupported("unrepresented redirect-to-attached damage rule")
                    })?;
                    let Some(host_obj) = state.object(provider).ok().and_then(|c| match c.attached_to {
                        Some(np_rules_state_data::state::AttachmentTarget::Object(o)) => Some(o),
                        _ => None,
                    }) else {
                        return Ok(());
                    };
                    let Ok(host_card) = state.object(host_obj) else {
                        return Ok(());
                    };
                    if host_card.zone != Zone::Battlefield || host_card.phased_out {
                        return Ok(());
                    }
                    let matches_type = if catalog.schema_version() >= 4 {
                        host.current_characteristics(state, catalog, host_obj)
                            .map_err(EventError::Dependency)?
                            .is_some_and(|facts| facts.has_type(*required_type))
                    } else {
                        catalog
                            .card(&host_card.definition)
                            .is_some_and(|def| def.has_type(*required_type))
                    };
                    if !matches_type {
                        return Ok(());
                    }
                    (
                        source,
                        *recipient,
                        *combat,
                        false,
                        false,
                        false,
                        None,
                        DamageScope::Any,
                        DamageModifierEffect::Redirect {
                            target: DamageTarget::Object(host_obj),
                        },
                        format!(
                            "{} redirects this damage to attached object",
                            definition.name
                        ),
                        None,
                    )
                }
                DamageRule::PreventAllBut {
                    remaining,
                    source,
                    recipient,
                    combat,
                    recipient_subtype: req_subtype,
                    recipient_exclude_self: exclude_self,
                    include_controller: incl_ctrl,
                } => {
                    rule.validate().map_err(|_| {
                        EventError::Unsupported("unrepresented prevent-all-but damage rule")
                    })?;
                    recipient_subtype = req_subtype.clone();
                    recipient_exclude_self = *exclude_self;
                    include_controller = *incl_ctrl;
                    (
                        source,
                        *recipient,
                        *combat,
                        false,
                        false,
                        false,
                        None,
                        DamageScope::Any,
                        DamageModifierEffect::Prevent {
                            amount: PreventionAmount::AllBut {
                                remaining: *remaining,
                            },
                            aftermath: None,
                        },
                        format!(
                            "{} prevents all but {remaining} of this damage",
                            definition.name
                        ),
                        None,
                    )
                }
                DamageRule::PreventIfAtMost {
                    max_amount,
                    source,
                    recipient,
                    combat,
                } => {
                    rule.validate().map_err(|_| {
                        EventError::Unsupported("unrepresented threshold prevention damage rule")
                    })?;
                    (
                        source,
                        *recipient,
                        *combat,
                        false,
                        false,
                        false,
                        None,
                        DamageScope::Any,
                        DamageModifierEffect::Prevent {
                            amount: PreventionAmount::AllIfAtMost {
                                max_amount: *max_amount,
                            },
                            aftermath: None,
                        },
                        format!(
                            "{} prevents this damage if {max_amount} or less",
                            definition.name
                        ),
                        None,
                    )
                }
                DamageRule::PreventAllWithAftermath {
                    source,
                    recipient,
                    combat,
                    recipient_exclude_self: exclude_self,
                    source_controller_turn_only,
                    application_group,
                    aftermath,
                } => {
                    rule.validate().map_err(|_| {
                        EventError::Unsupported("unrepresented prevent-all aftermath damage rule")
                    })?;
                    recipient_exclude_self = *exclude_self;
                    let runtime_aftermath = match aftermath {
                        DamagePreventionAftermath::GainLifeToController => {
                            PreventionAftermath::GainLife { seat: controller }
                        }
                        DamagePreventionAftermath::MillRecipient { factor } => {
                            PreventionAftermath::MillRecipient { factor: *factor }
                        }
                        DamagePreventionAftermath::MillOpponents { factor } => {
                            PreventionAftermath::MillOpponents {
                                controller,
                                factor: *factor,
                            }
                        }
                        DamagePreventionAftermath::PutCountersOnRecipient {
                            counter_name,
                            per_damage,
                        } => {
                            let counter = CounterKind::for_name(counter_name).ok_or(
                                EventError::Unsupported(
                                    "unrepresented prevention aftermath counter",
                                ),
                            )?;
                            PreventionAftermath::PutCountersOnRecipient {
                                counter,
                                per_damage: *per_damage,
                            }
                        }
                    };
                    (
                        source,
                        *recipient,
                        *combat,
                        false,
                        *source_controller_turn_only,
                        false,
                        application_group.clone(),
                        DamageScope::Any,
                        DamageModifierEffect::Prevent {
                            amount: PreventionAmount::All,
                            aftermath: Some(runtime_aftermath),
                        },
                        format!("{} prevents all of this damage", definition.name),
                        None,
                    )
                }
                DamageRule::ReplaceWithCountersAndMill {
                    source_is_self,
                    recipient,
                    combat,
                    counter_name,
                    counter_per_damage,
                    mill_factor,
                } => {
                    rule.validate().map_err(|_| {
                        EventError::Unsupported(
                            "unrepresented counters-and-mill damage replacement rule",
                        )
                    })?;
                    let counter = CounterKind::for_name(counter_name).ok_or(
                        EventError::Unsupported("unrepresented replacement counter"),
                    )?;
                    source_must_be_self = *source_is_self;
                    (
                        &default_predicate,
                        *recipient,
                        *combat,
                        false,
                        false,
                        false,
                        None,
                        DamageScope::Any,
                        DamageModifierEffect::ReplaceWithCountersAndMill {
                            source_object: provider,
                            counter,
                            counter_per_damage: *counter_per_damage,
                            mill_factor: *mill_factor,
                        },
                        format!(
                            "{} replaces this damage with counters and mill",
                            definition.name
                        ),
                        None,
                    )
                }
            };
            let chosen_player = if recipient
                == DamageRecipientPredicate::ChosenPlayerOrControlledPermanent
            {
                let Some(seat) = state.chosen_player(provider) else {
                    return Ok(());
                };
                Some(seat)
            } else {
                None
            };
            let id = CATALOG_MODIFIER_ID
                .checked_add(modifiers.len() as u64)
                .filter(|id| *id < PROTECTION_MODIFIER_ID)
                .ok_or(EventError::Invalid("too many damage replacement sources"))?;
            let context = MatchContext {
                controller,
                source: Some(provider),
            };
            let mut qualified_sources = Vec::new();
            for (source, (colors, len)) in &sources {
                let matches_source = if let Some(chosen) = chosen_damage_type {
                    if source.controller != controller {
                        false
                    } else if let Some(object) = source.object {
                        let live = host.current_characteristics(state, catalog, object).map_err(EventError::Dependency)?;
                        let facts = live.as_ref().or_else(|| host.departure(state, object)
                            .and_then(|receipt| receipt.effective()));
                        facts.is_some_and(|facts| facts.all_creature_types
                            || facts.subtypes.iter().any(|subtype| subtype.eq_ignore_ascii_case(chosen)))
                    } else {
                        false
                    }
                } else if source_must_be_self {
                    source.object == Some(provider)
                } else {
                    matches_damage_source(
                        host,
                        state,
                        catalog,
                        *source,
                        &colors[..*len],
                        predicate,
                        context,
                        source_untapped,
                        source_controller_turn_only,
                        source_unblocked,
                    )?
                };
                if matches_source && !qualified_sources.contains(source) {
                    qualified_sources.push(*source);
                }
            }
            let modifier_id = ModifierId(id);
            if let Some(spec) = counter_removal {
                counter_removal_specs.push((modifier_id, spec));
            }
            modifiers.push(CatalogModifier {
                provider,
                ability: ability.id.clone(),
                controller,
                modifier: DamageModifier {
                    id: modifier_id,
                    spec: NewDamageModifier {
                        scope,
                        effect,
                        label,
                        expires_after_turn: None,
                        combat: None,
                        application_group: None,
                        source: None,
                        scope_filter: None,
                        aftermath_token: None,
                    },
                },
                qualified_sources,
                recipient,
                combat,
                application_group,
                attached_object: state.object(provider).ok().and_then(|c| match c.attached_to {
                    Some(np_rules_state_data::state::AttachmentTarget::Object(o)) => Some(o),
                    _ => None,
                }),
                chosen_player,
                recipient_subtype,
                recipient_exclude_self,
                include_controller,
                linked,
                qualified_recipients,
            });
            Ok(())
        },
    )?;
    Ok((modifiers, counter_removal_specs))
}

/// Gather active battlefield `PreventionProhibition` static rules (CR 615.12),
/// completing Questing Beast end-to-end.
pub fn gather_prevention_prohibitions(
    host: &dyn EventsCoreHost,
    state: &State,
    catalog: &Catalog,
) -> Result<Vec<(SeatId, PreventionProhibition)>, EventError> {
    let mut rules = Vec::new();
    for_each_live_battlefield_ability(
        host,
        state,
        catalog,
        "damage prevention prohibition roster is stale",
        |_provider, controller, _definition, ability| {
            if let AbilityKind::DamageRule { rule } = &ability.kind {
                if let Some(prohibition) = rule.prevention_prohibition() {
                    if !prohibition.is_valid() {
                        return Err(EventError::Unsupported(
                            "unrepresented damage prevention prohibition predicate",
                        ));
                    }
                    rules.push((controller, prohibition.clone()));
                }
            }
            Ok(())
        },
    )?;
    Ok(rules)
}

/// Gather active battlefield `DamageRule::ProhibitPreventionScoped` rules (CR 615.12).
pub fn gather_scoped_prevention_prohibitions(
    host: &dyn EventsCoreHost,
    state: &State,
    catalog: &Catalog,
    proposals: &[DamageProposal],
    active: &[DamageModifier],
) -> Result<Vec<ScopedPreventionRule>, EventError> {
    let sources = collect_damage_sources(proposals, active);
    let mut rules = Vec::new();
    for_each_live_battlefield_ability(
        host,
        state,
        catalog,
        "scoped damage prevention prohibition roster is stale",
        |provider, controller, _definition, ability| {
            let AbilityKind::DamageRule { rule } = &ability.kind else {
                return Ok(());
            };
            let Some((scope, predicate, combat_only)) = rule.scoped_prevention_prohibition() else {
                return Ok(());
            };
            rule.validate().map_err(|_| {
                EventError::Unsupported("unrepresented scoped damage prevention prohibition")
            })?;
            let qualified_sources = match (scope, predicate) {
                (PreventionProhibitionScope::Predicate, Some(predicate)) => {
                    let context = MatchContext {
                        controller,
                        source: Some(provider),
                    };
                    let mut matched = Vec::new();
                    for (source, (colors, len)) in &sources {
                        if matches_damage_source(
                            host,
                            state,
                            catalog,
                            *source,
                            &colors[..*len],
                            predicate,
                            context,
                            false,
                            false,
                            false,
                        )? && !matched.contains(source)
                        {
                            matched.push(*source);
                        }
                    }
                    matched
                }
                _ => Vec::new(),
            };
            rules.push(ScopedPreventionRule {
                controller,
                provider,
                scope,
                combat_only,
                qualified_sources,
            });
            Ok(())
        },
    )?;
    Ok(rules)
}

pub fn prevention_prohibited_by_rules(
    rules: &[(SeatId, PreventionProhibition)],
    proposal: &DamageProposal,
    source_is_creature: bool,
) -> bool {
    rules.iter().any(|(controller, rule)| {
        rule.prohibits(
            *controller,
            proposal.source.controller,
            source_is_creature,
            proposal.combat,
        )
    })
}

pub fn apply_prevention_prohibitions(
    proposal: &mut DamageProposal,
    source_is_creature: bool,
    rules: &[(SeatId, PreventionProhibition)],
) {
    if !proposal.source.keywords.prevention_prohibited
        && prevention_prohibited_by_rules(rules, proposal, source_is_creature)
    {
        proposal.source.keywords.prevention_prohibited = true;
    }
}

pub fn apply_scoped_prevention_prohibitions(
    proposal: &mut DamageProposal,
    source_is_creature: bool,
    rules: &[ScopedPreventionRule],
) {
    if !proposal.source.keywords.prevention_prohibited
        && rules
            .iter()
            .any(|rule| rule.prohibits(proposal, source_is_creature))
    {
        proposal.source.keywords.prevention_prohibited = true;
    }
}

/// Source matcher for a chosen-damage-source prevention shield or redirection
/// (`Operation::ChooseDamageSource`).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum ChosenSourceMatcher {
    /// Matches damage dealt by a specific chosen object reference.
    Object(ObjectRef),
    /// Matches damage whose source satisfies a runtime object predicate.
    Predicate {
        controller: SeatId,
        provider: Option<ObjectRef>,
        predicate: ObjectPredicate,
    },
}

impl ChosenSourceMatcher {
    pub fn matches_chosen_source(
        &self,
        host: &dyn EventsCoreHost,
        state: &State,
        catalog: &Catalog,
        source: DamageSource,
    ) -> Result<bool, EventError> {
        match self {
            Self::Object(target) => Ok(source.object == Some(*target)),
            Self::Predicate {
                controller,
                provider,
                predicate,
            } => {
                let (colors, len) = source.colors.unpack();
                let context = MatchContext {
                    controller: *controller,
                    source: *provider,
                };
                matches_damage_source(
                    host,
                    state,
                    catalog,
                    source,
                    &colors[..len],
                    predicate,
                    context,
                    false,
                    false,
                    false,
                )
            }
        }
    }
}

/// Validated `chosen_source_redirection_version` for
/// `Operation::ChooseDamageSource`.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ChosenSourceRedirectionVersion {
    /// Version 1: redirects matching damage from the chosen source to the
    /// configured destination.
    V1 = 1,
    /// Version 2: redirects matching damage from the chosen source to the
    /// configured destination under version-2 validation.
    V2 = 2,
}

impl ChosenSourceRedirectionVersion {
    pub(crate) fn from_raw(version: Option<u32>) -> Result<Self, EventError> {
        match version.unwrap_or(1) {
            1 => Ok(Self::V1),
            2 => Ok(Self::V2),
            _ => Err(EventError::Invalid(
                "chosen_source_redirection_version must be 1 or 2",
            )),
        }
    }
}

/// Single-instance (`next_instance`) source-scoped damage prevention shield.
///
/// Consumes at most one matching damage proposal, honoring CR 615.12
/// (`prevention_prohibited`) and leaving the shield unused when damage cannot
/// be prevented or when the proposal amount is 0.
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct SourceScopedShield {
    pub matcher: ChosenSourceMatcher,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub target: Option<DamageTarget>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub limit: Option<u32>,
    #[serde(default)]
    pub consumed: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub expires_after_turn: Option<u64>,
}

impl SourceScopedShield {
    pub fn try_consume_instance(
        &mut self,
        host: &dyn EventsCoreHost,
        state: &State,
        catalog: &Catalog,
        proposal: &mut DamageProposal,
        current_turn: u64,
    ) -> Result<u32, EventError> {
        if self.consumed
            || proposal.amount == 0
            || proposal.source.keywords.prevention_prohibited
            || self
                .expires_after_turn
                .is_some_and(|turn| turn < current_turn)
        {
            return Ok(0);
        }
        if self.target.is_some_and(|target| target != proposal.target) {
            return Ok(0);
        }
        if !self
            .matcher
            .matches_chosen_source(host, state, catalog, proposal.source)?
        {
            return Ok(0);
        }
        let prevented = proposal.amount.min(self.limit.unwrap_or(proposal.amount));
        proposal.amount -= prevented;
        self.consumed = true;
        Ok(prevented)
    }

    pub fn to_damage_modifier_spec(
        &self,
        label: String,
    ) -> Result<NewDamageModifier, EventError> {
        let ChosenSourceMatcher::Object(chosen_source) = self.matcher else {
            return Err(EventError::Unsupported(
                "predicate-based chosen source shield requires direct evaluation",
            ));
        };
        build_chosen_source_shield_modifier(
            chosen_source,
            self.target,
            self.limit,
            self.expires_after_turn,
            label,
        )
    }
}

/// Build a `NewDamageModifier` representing a single-instance
/// (`PreventionAmount::NextInstance`) prevention shield scoped to a chosen
/// damage source `ObjectRef`.
pub fn build_chosen_source_shield_modifier(
    chosen_source: ObjectRef,
    subject: Option<DamageTarget>,
    limit: Option<u32>,
    expires_after_turn: Option<u64>,
    label: String,
) -> Result<NewDamageModifier, EventError> {
    if limit == Some(0) {
        return Err(EventError::Invalid(
            "chosen source prevention shield limit must be positive",
        ));
    }
    if label.trim().is_empty() {
        return Err(EventError::Invalid("damage modifier has no label"));
    }
    let scope = subject.map_or(DamageScope::Source(chosen_source), DamageScope::Target);
    Ok(NewDamageModifier {
        scope,
        effect: DamageModifierEffect::Prevent {
            amount: PreventionAmount::NextInstance { limit },
            aftermath: None,
        },
        label,
        expires_after_turn,
        combat: None,
        application_group: None,
        source: Some(chosen_source),
        scope_filter: None,
        aftermath_token: None,
    })
}

/// Register a single-instance source-scoped damage prevention shield on `state`.
pub fn register_chosen_source_shield(
    host: &dyn EventsCoreHost,
    state: &mut State,
    chosen_source: ObjectRef,
    subject: Option<DamageTarget>,
    limit: Option<u32>,
    expires_after_turn: Option<u64>,
    label: String,
) -> Result<ModifierId, EventError> {
    let spec = build_chosen_source_shield_modifier(
        chosen_source,
        subject,
        limit,
        expires_after_turn,
        label,
    )?;
    host.register_damage_modifier(state, spec)
}

/// Build a `NewDamageModifier` representing source-scoped damage redirection
/// for `Operation::ChooseDamageSource`, validating
/// `chosen_source_redirection_version` (1 or 2).
pub fn build_chosen_source_redirection_modifier(
    chosen_source: ObjectRef,
    subject: Option<DamageTarget>,
    destination: DamageTarget,
    chosen_source_redirection_version: Option<u32>,
    expires_after_turn: Option<u64>,
    label: String,
) -> Result<NewDamageModifier, EventError> {
    let _version = ChosenSourceRedirectionVersion::from_raw(chosen_source_redirection_version)?;
    if label.trim().is_empty() {
        return Err(EventError::Invalid("damage modifier has no label"));
    }
    let scope = subject.map_or(DamageScope::Source(chosen_source), DamageScope::Target);
    Ok(NewDamageModifier {
        scope,
        effect: DamageModifierEffect::Redirect {
            target: destination,
        },
        label,
        expires_after_turn,
        combat: None,
        application_group: None,
        source: Some(chosen_source),
        scope_filter: None,
        aftermath_token: None,
    })
}

/// Register a source-scoped damage redirection modifier on `state`.
pub fn register_chosen_source_redirection(
    host: &dyn EventsCoreHost,
    state: &mut State,
    chosen_source: ObjectRef,
    subject: Option<DamageTarget>,
    destination: DamageTarget,
    chosen_source_redirection_version: Option<u32>,
    expires_after_turn: Option<u64>,
    label: String,
) -> Result<ModifierId, EventError> {
    let spec = build_chosen_source_redirection_modifier(
        chosen_source,
        subject,
        destination,
        chosen_source_redirection_version,
        expires_after_turn,
        label,
    )?;
    host.register_damage_modifier(state, spec)
}

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::ext_prelude::*;
    use super::*;
    use np_card_program::artifacts::{CardType, ControllerRelation, ObjectPredicate};
    use crate::{DamageKeywords, DamageTarget, SourceColors};
    use np_rules_state_data::state::ObjectId;

    fn controller_creature_rule(combat_only: bool) -> PreventionProhibition {
        PreventionProhibition {
            source: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: ControllerRelation::ContextController,
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            combat_only,
        }
    }

    fn proposal(controller: SeatId, combat: bool) -> DamageProposal {
        DamageProposal {
            source: DamageSource {
                object: None,
                controller,
                keywords: DamageKeywords::default(),
                colors: SourceColors::default(),
                protection_creature: None,
            },
            target: DamageTarget::Player(SeatId(1)),
            amount: 3,
            combat,
        }
    }

    #[test]
    fn prevention_prohibition_respects_combat_controller_and_creature_flags() {
        let [a, b] = [SeatId(0), SeatId(1)];
        let combat_only = [(a, controller_creature_rule(true))];
        let mut p = proposal(a, true);
        apply_prevention_prohibitions(&mut p, true, &combat_only);
        assert!(p.source.keywords.prevention_prohibited);

        let mut noncombat = proposal(a, false);
        apply_prevention_prohibitions(&mut noncombat, true, &combat_only);
        assert!(!noncombat.source.keywords.prevention_prohibited);

        let mut noncreature = proposal(a, true);
        apply_prevention_prohibitions(&mut noncreature, false, &combat_only);
        assert!(!noncreature.source.keywords.prevention_prohibited);

        let mut foreign = proposal(b, true);
        apply_prevention_prohibitions(&mut foreign, true, &combat_only);
        assert!(!foreign.source.keywords.prevention_prohibited);

        let any_damage = [(a, controller_creature_rule(false))];
        apply_prevention_prohibitions(&mut noncombat, true, &any_damage);
        assert!(noncombat.source.keywords.prevention_prohibited);
    }

    #[test]
    fn catalog_modifier_matches_recipient_combat_and_qualified_source() {
        let [alice, bob] = [SeatId(0), SeatId(1)];
        let provider = ObjectRef {
            id: ObjectId(1),
            incarnation: 1,
        };
        let qualified = DamageSource {
            object: Some(ObjectRef {
                id: ObjectId(2),
                incarnation: 1,
            }),
            controller: alice,
            keywords: DamageKeywords::default(),
            colors: SourceColors::from_colors(&[ManaColor::Red]),
            protection_creature: Some(true),
        };
        let other = DamageSource {
            object: Some(ObjectRef {
                id: ObjectId(3),
                incarnation: 1,
            }),
            ..qualified
        };
        let entry = CatalogModifier {
            provider,
            ability: "ability:1".into(),
            controller: alice,
            modifier: DamageModifier {
                id: ModifierId(CATALOG_MODIFIER_ID),
                spec: NewDamageModifier {
                    scope: DamageScope::Any,
                    effect: DamageModifierEffect::Multiply { factor: 2 },
                    label: "Double combat damage to opponent permanents".into(),
                    expires_after_turn: None,
                    combat: None,
                    application_group: None,
                    source: None,
                    scope_filter: None,
                    aftermath_token: None,
                },
            },
            qualified_sources: vec![qualified],
            recipient: DamageRecipientPredicate::OpponentPermanent,
            attached_object: None,
            chosen_player: None,
            recipient_subtype: None,
            recipient_exclude_self: false,
            include_controller: false,
            linked: None,
            qualified_recipients: None,
            combat: Some(true),
            application_group: None,
        };
        assert!(entry.matches(qualified, true, None, bob, false, &[CardType::Creature]));
        assert!(!entry.matches(qualified, false, None, bob, false, &[CardType::Creature]));
        assert!(!entry.matches(qualified, true, None, bob, true, &[]));
        assert!(!entry.matches(qualified, true, None, alice, false, &[CardType::Creature]));
        assert!(!entry.matches(other, true, None, bob, false, &[CardType::Creature]));

        let mut linked = entry.clone();
        linked.attached_object = qualified.object;
        linked.linked = Some(LinkedPrevention::ToOrByAttached { combat_only: true });
        assert!(linked.matches(qualified, true, None, bob, true, &[]));
        assert!(linked.matches(other, true, qualified.object, alice, false, &[CardType::Creature]));
        assert!(!linked.matches(other, true, other.object, alice, false, &[CardType::Creature]));
        assert!(!linked.matches(qualified, false, None, bob, true, &[]));
        linked.linked = Some(LinkedPrevention::ByAttached { combat_only: false });
        assert!(!linked.matches(other, true, qualified.object, alice, false, &[CardType::Creature]));
        linked.attached_object = None;
        assert!(!linked.matches(DamageSource { object: None, ..qualified }, true, None, bob, true, &[]));
        linked.combat = None;
        linked.linked = Some(LinkedPrevention::NoncombatToControllerOrOtherPermanents);
        assert!(linked.matches(other, false, None, alice, true, &[]));
        assert!(!linked.matches(other, false, Some(provider), alice, false, &[CardType::Planeswalker]));
        assert!(!linked.matches(other, false, None, bob, true, &[]));
        linked.linked = Some(LinkedPrevention::BySelfToSnowCreature);
        let own = DamageSource { object: Some(provider), ..qualified };
        assert!(linked.matches_with_subtypes(own, false, other.object, bob, false, &[CardType::Creature], true, false, &[]));
        assert!(!linked.matches(own, false, other.object, bob, false, &[CardType::Creature]));
    }

    #[test]
    fn scoped_prevention_prohibitions_cover_all_five_scopes() {
        let [alice, bob] = [SeatId(0), SeatId(1)];
        let self_obj = ObjectRef {
            id: ObjectId(10),
            incarnation: 1,
        };
        let matched_source = DamageSource {
            object: Some(self_obj),
            controller: alice,
            keywords: DamageKeywords::default(),
            colors: SourceColors::from_colors(&[ManaColor::Red]),
            protection_creature: Some(true),
        };
        let other_source = DamageSource {
            object: Some(ObjectRef {
                id: ObjectId(11),
                incarnation: 1,
            }),
            controller: bob,
            keywords: DamageKeywords::default(),
            colors: SourceColors::default(),
            protection_creature: Some(false),
        };
        let p = |source, combat| DamageProposal {
            source,
            target: DamageTarget::Player(bob),
            amount: 3,
            combat,
        };

        let global = ScopedPreventionRule {
            controller: alice,
            provider: self_obj,
            scope: PreventionProhibitionScope::Global,
            combat_only: false,
            qualified_sources: vec![],
        };
        assert!(global.prohibits(&p(other_source, false), false));

        let all_combat = ScopedPreventionRule {
            controller: alice,
            provider: self_obj,
            scope: PreventionProhibitionScope::AllCombat,
            combat_only: true,
            qualified_sources: vec![],
        };
        assert!(all_combat.prohibits(&p(other_source, true), false));
        assert!(!all_combat.prohibits(&p(other_source, false), false));

        let self_rule = ScopedPreventionRule {
            controller: alice,
            provider: self_obj,
            scope: PreventionProhibitionScope::SelfSource,
            combat_only: false,
            qualified_sources: vec![],
        };
        assert!(self_rule.prohibits(&p(matched_source, false), true));
        assert!(!self_rule.prohibits(&p(other_source, false), true));

        let controller_creatures = ScopedPreventionRule {
            controller: alice,
            provider: self_obj,
            scope: PreventionProhibitionScope::ControllerCreatures,
            combat_only: true,
            qualified_sources: vec![],
        };
        assert!(controller_creatures.prohibits(&p(matched_source, true), true));
        assert!(!controller_creatures.prohibits(&p(matched_source, false), true));
        assert!(!controller_creatures.prohibits(&p(matched_source, true), false));
        assert!(!controller_creatures.prohibits(&p(other_source, true), true));

        let predicate_rule = ScopedPreventionRule {
            controller: alice,
            provider: self_obj,
            scope: PreventionProhibitionScope::Predicate,
            combat_only: false,
            qualified_sources: vec![matched_source],
        };
        assert!(predicate_rule.prohibits(&p(matched_source, false), true));
        assert!(!predicate_rule.prohibits(&p(other_source, true), true));
    }

    #[test]
    fn source_predicate_with_subtypes_all_is_not_sealed() {
        let mut predicate = ObjectPredicate::default();
        assert!(super::is_source_predicate_sealed(&predicate));

        predicate.subtypes_all = vec!["human".to_string(), "warrior".to_string()];
        assert!(!super::is_source_predicate_sealed(&predicate));
    }

    #[test]
    #[ignore = "requires np-rules-native full fixture + damage execution"]
    fn chosen_damage_type_uses_the_designating_source_and_exact_dealer() {}

    #[test]
    #[ignore = "requires np-rules-native full fixture + damage execution"]
    fn provider_counter_bonus_and_first_strike_prevention_use_real_damage_events() {}

    #[test]
    #[ignore = "requires np-rules-native full fixture + damage execution"]
    fn combat_doubling_uses_the_exact_live_equipped_source_and_recipient() {}

    #[test]
    #[ignore = "requires np-rules-native full fixture + damage execution"]
    fn filtered_prevention_uses_exact_recipients_and_committed_amounts() {}

    #[test]
    #[ignore = "requires np-rules-native full fixture + damage execution"]
    fn attacking_prevention_tracks_current_combat_and_revalidates_damage() {}

    #[test]
    #[ignore = "requires np-rules-native full fixture + damage execution"]
    fn prevent_and_remove_counter_gates_on_live_counters_and_emits_spec() {}

    #[test]
    #[ignore = "requires np-rules-native full fixture + damage execution"]
    fn redirect_to_source_gates_untapped_and_unblocked_and_redirects_to_provider() {}

    #[test]
    #[ignore = "requires np-rules-native full fixture + damage execution"]
    fn source_scoped_single_instance_shield_consumes_once_and_respects_source_and_prohibition() {}

    #[test]
    #[ignore = "requires np-rules-native full fixture + damage execution"]
    fn chosen_source_shield_and_redirection_builders_validate_and_register() {}
}
