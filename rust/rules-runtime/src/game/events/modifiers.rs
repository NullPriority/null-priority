use crate::game::artifacts::CardDefinitionExt as _;
use super::damage::CounterRemovalSpec;
use super::{
    DamageModifier, DamageModifierEffect, DamageProposal, DamageScope, DamageSource, DamageTarget,
    EventError, EventKind, ModifierId, NewDamageModifier, PreventionAftermath, PreventionAmount,
};
use crate::game::artifacts::damage_rules::{
    DamagePreventionAftermath, DamageRecipientPredicate, DamageRuleContext, LinkedDamageFacts,
    LinkedPrevention, PreventionProhibition,
    PreventionProhibitionScope,
};
use crate::game::artifacts::{
    AbilityDefinition, AbilityId, AbilityKind, CardDefinition, CardType, Catalog, CounterKind,
    DamageRule, ManaColor, ObjectPredicate,
};
use crate::game::combat::CombatEvent;
use crate::game::layers::{MatchContext, current_characteristics, matches_source_facts};
use crate::game::state::{ObjectKind, ObjectRef, SeatId, State, Zone};
use serde::{Deserialize, Serialize};

pub(super) const CATALOG_MODIFIER_ID: u64 = 1 << 63;
pub(super) const PROTECTION_MODIFIER_ID: u64 = 3 << 62;
pub(super) const SHIELD_COUNTER_MODIFIER_ID: u64 = 7 << 61;

fn default_recipient() -> DamageRecipientPredicate {
    DamageRecipientPredicate::Any
}

fn is_any_recipient(recipient: &DamageRecipientPredicate) -> bool {
    *recipient == DamageRecipientPredicate::Any
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct CatalogModifier {
    pub provider: ObjectRef,
    pub ability: AbilityId,
    pub controller: SeatId,
    pub modifier: DamageModifier,
    pub qualified_sources: Vec<DamageSource>,
    #[serde(default = "default_recipient", skip_serializing_if = "is_any_recipient")]
    pub recipient: DamageRecipientPredicate,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub combat: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub application_group: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub attached_object: Option<ObjectRef>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub chosen_player: Option<SeatId>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub recipient_subtype: Option<String>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub recipient_exclude_self: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub include_controller: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub linked: Option<LinkedPrevention>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub qualified_recipients: Option<Vec<ObjectRef>>,
}

impl CatalogModifier {
    pub(super) fn matches(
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

    #[allow(clippy::too_many_arguments)]
    pub(super) fn matches_with_subtypes(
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

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct ScopedPreventionRule {
    pub controller: SeatId,
    pub provider: ObjectRef,
    pub scope: PreventionProhibitionScope,
    #[serde(default)]
    pub combat_only: bool,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub qualified_sources: Vec<DamageSource>,
}

impl ScopedPreventionRule {
    pub(super) fn prohibits(&self, proposal: &DamageProposal, source_is_creature: bool) -> bool {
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

fn is_source_predicate_sealed(predicate: &ObjectPredicate) -> bool {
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

fn is_source_unblocked(state: &State, source: ObjectRef) -> bool {
    let combat = &state.combat;
    let Some(attack) = combat.attacks().find(|attack| attack.attacker == source) else {
        return false;
    };
    if combat
        .effective_blocks()
        .iter()
        .any(|pair| pair.attacker == source)
        || combat.blocks().any(|pair| pair.attacker == source)
    {
        return false;
    }
    if let Some(declaration) = crate::game::combat::attack_scope_receipt(state) {
        let band_members = combat
            .attack_bands()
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
    combat.blockers_declared().contains(&attack.defender)
}

#[allow(clippy::too_many_arguments)]
fn matches_damage_source(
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
        if !is_source_unblocked(state, object) {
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
        return Ok(matches_source_facts(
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
        let Some(link) = crate::game::attachments::current_object_attachment(state, provider)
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
            state, catalog, source, colors, &remaining, context, false, false, false,
        );
    }
    if crate::game::artifacts::damage_rules::prevention_reads_departed_source(predicate) {
        let requires_enchanted = predicate.state_predicate.as_ref().is_some_and(|state|
            state.enchanted == Some(true));
        let live = current_characteristics(state, catalog, object).map_err(EventError::Dependency)?;
        let departed = super::departure(state, object);
        if requires_enchanted {
            let enchanted = if let Ok(card) = state.object(object) {
                crate::game::layers::predicates::attachment_flags(state, catalog, card).1
            } else {
                departed.and_then(|receipt| receipt.damage_while_enchanted()) == Some(true)
            };
            if !enchanted { return Ok(false); }
        }
        let mut characteristic_only = predicate.clone();
        characteristic_only.state_predicate = None;
        return Ok(live.as_ref().or_else(|| departed.and_then(|receipt| receipt.effective()))
            .is_some_and(|facts| crate::game::layers::matches(facts, &characteristic_only, context)));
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
        return Ok(matches_source_facts(
            source.object,
            source.controller,
            colors,
            predicate,
            context,
        ));
    }
    let Some(facts) =
        current_characteristics(state, catalog, object).map_err(EventError::Dependency)?
    else {
        return Ok(false);
    };
    if predicate.token.is_some() || predicate.counter_absence.is_some() {
        let mut stripped = predicate.clone();
        stripped.token = None;
        stripped.counter_absence = None;
        return Ok(crate::game::layers::matches(&facts, &stripped, context));
    }
    Ok(crate::game::layers::matches(&facts, predicate, context))
}

fn for_each_live_battlefield_ability(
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
            for ability in definition.live_programs(card) {
                if !crate::game::layers::component_ability_active(
                    state,
                    card,
                    definition,
                    &ability.id,
                ) {
                    continue;
                }
                f(card.reference(), card.controller, definition, ability)?;
            }
        }
    }
    Ok(())
}

pub(super) fn gather(
    state: &State,
    catalog: &Catalog,
    proposals: &[DamageProposal],
    active: &[DamageModifier],
) -> Result<Vec<CatalogModifier>, EventError> {
    let (modifiers, counter_removal_specs) =
        gather_with_counter_removals(state, catalog, proposals, active)?;
    if !counter_removal_specs.is_empty() {
        return Err(EventError::Unsupported(
            "PreventAndRemoveCounter requires DamageBasis::capture to use gather_with_counter_removals",
        ));
    }
    Ok(modifiers)
}

pub(super) fn gather_with_counter_removals(
    state: &State,
    catalog: &Catalog,
    proposals: &[DamageProposal],
    active: &[DamageModifier],
) -> Result<(Vec<CatalogModifier>, Vec<(ModifierId, CounterRemovalSpec)>), EventError> {
    #[cfg(feature = "native-profile")]
    let _profile = crate::game::profile::scope("events.damage_modifiers");
    let sources = collect_damage_sources(proposals, active);
    let mut modifiers = Vec::new();
    let mut counter_removal_specs = Vec::new();
    for_each_live_battlefield_ability(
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
                controller: crate::game::artifacts::ControllerRelation::ContextController,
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
                        && crate::game::attachments::current_object_attachment(state, provider)
                            .map_err(EventError::Dependency)?.is_none()
                    {
                        return Ok(());
                    }
                    linked = Some(*scope);
                    let filter = if *scope == LinkedPrevention::CombatToOrByControlledCreature {
                        controlled_creature = ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            controller: crate::game::artifacts::ControllerRelation::ContextController,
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
                    qualified_recipients = Some(crate::game::layers::select_battlefield(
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
                    let Some(host) = state.object(provider).ok().and_then(|c| match c.attached_to {
                        Some(crate::game::state::AttachmentTarget::Object(o)) => Some(o),
                        _ => None,
                    }) else {
                        return Ok(());
                    };
                    let Ok(host_card) = state.object(host) else {
                        return Ok(());
                    };
                    if host_card.zone != Zone::Battlefield || host_card.phased_out {
                        return Ok(());
                    }
                    let matches_type = if catalog.schema_version() >= 4 {
                        current_characteristics(state, catalog, host)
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
                            target: DamageTarget::Object(host),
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
                        let live = current_characteristics(state, catalog, object).map_err(EventError::Dependency)?;
                        let facts = live.as_ref().or_else(|| super::departure(state, object)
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
                    Some(crate::game::state::AttachmentTarget::Object(o)) => Some(o),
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
pub(super) fn gather_prevention_prohibitions(
    state: &State,
    catalog: &Catalog,
) -> Result<Vec<(SeatId, PreventionProhibition)>, EventError> {
    let mut rules = Vec::new();
    for_each_live_battlefield_ability(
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
pub(super) fn gather_scoped_prevention_prohibitions(
    state: &State,
    catalog: &Catalog,
    proposals: &[DamageProposal],
    active: &[DamageModifier],
) -> Result<Vec<ScopedPreventionRule>, EventError> {
    let sources = collect_damage_sources(proposals, active);
    let mut rules = Vec::new();
    for_each_live_battlefield_ability(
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

pub(super) fn prevention_prohibited_by_rules(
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

pub(super) fn apply_prevention_prohibitions(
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

pub(super) fn apply_scoped_prevention_prohibitions(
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
pub(crate) enum ChosenSourceMatcher {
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
    pub(crate) fn matches_chosen_source(
        &self,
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
pub(crate) enum ChosenSourceRedirectionVersion {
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
pub(crate) struct SourceScopedShield {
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
    pub(crate) fn try_consume_instance(
        &mut self,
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
            .matches_chosen_source(state, catalog, proposal.source)?
        {
            return Ok(0);
        }
        let prevented = proposal.amount.min(self.limit.unwrap_or(proposal.amount));
        proposal.amount -= prevented;
        self.consumed = true;
        Ok(prevented)
    }

    pub(crate) fn to_damage_modifier_spec(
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
pub(crate) fn build_chosen_source_shield_modifier(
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
pub(crate) fn register_chosen_source_shield(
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
    super::register_damage_modifier(state, spec)
}

/// Build a `NewDamageModifier` representing source-scoped damage redirection
/// for `Operation::ChooseDamageSource`, validating
/// `chosen_source_redirection_version` (1 or 2).
pub(crate) fn build_chosen_source_redirection_modifier(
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
pub(crate) fn register_chosen_source_redirection(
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
    super::register_damage_modifier(state, spec)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{CardType, ControllerRelation, ObjectPredicate};
    use crate::game::events::{DamageKeywords, DamageTarget, SourceColors};
    use crate::game::state::ObjectId;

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

    fn test_creature_def(
        id: &str,
        name: &str,
        abilities: Vec<AbilityDefinition>,
    ) -> CardDefinition {
        let mut all_abilities = vec![crate::game::artifacts::fixture_ability(
            format!("{id}:spell"),
            AbilityKind::Spell,
            Vec::new(),
            Vec::new(),
        )];
        all_abilities.extend(abilities);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: name.into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: Vec::new(),
            power: Some(2),
            toughness: Some(2),
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: Some(crate::game::artifacts::ManaCost {
                generic: 2,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: all_abilities,
            source: crate::game::artifacts::fixture_card_provenance(),
            saga_final_chapter: None,
        }
    }

    fn test_state_with_cards(
        catalog: &Catalog,
        cards: Vec<crate::game::state::FixtureCard>,
    ) -> State {
        State::from_fixture(
            catalog,
            crate::game::state::Fixture {
                game_id: "damage-modifiers-ext-test".into(),
                seed: 1,
                first_player: SeatId(0),
                config: crate::game::state::GameConfig::default(),
                players: vec![
                    crate::game::state::FixturePlayer {
                        label: "Alice".into(),
                        life: 20,
                    },
                    crate::game::state::FixturePlayer {
                        label: "Bob".into(),
                        life: 20,
                    },
                ],
                cards,
            },
        )
        .unwrap()
    }

    fn find_battlefield_ref(state: &State, def_id: &str) -> ObjectRef {
        state
            .battlefield()
            .find(|card| card.definition == def_id)
            .unwrap()
            .reference()
    }

    fn object_source(object: ObjectRef, controller: SeatId) -> DamageSource {
        DamageSource {
            object: Some(object),
            controller,
            keywords: DamageKeywords::default(),
            colors: SourceColors::default(),
            protection_creature: Some(true),
        }
    }

    fn set_combat_state(
        state: &mut State,
        attacking_player: SeatId,
        declaration: Option<super::super::EventId>,
        blockers_declared: Vec<SeatId>,
        attacks: Vec<(crate::game::combat::AttackAssignment, bool)>,
        blocks: Vec<(crate::game::combat::BlockAssignment, SeatId)>,
    ) {
        let attacks_json: Vec<_> = attacks
            .into_iter()
            .map(|(assignment, was_blocked)| {
                serde_json::json!({
                    "assignment": assignment,
                    "was_blocked": was_blocked,
                })
            })
            .collect();
        let blocks_json: Vec<_> = blocks
            .into_iter()
            .map(|(assignment, controller)| {
                serde_json::json!({
                    "assignment": assignment,
                    "controller": controller,
                })
            })
            .collect();
        state.combat = serde_json::from_value(serde_json::json!({
            "attacking_player": attacking_player,
            "declaration": declaration,
            "attackers_declared": true,
            "had_attackers": !attacks_json.is_empty(),
            "blockers_declared": blockers_declared,
            "attacks": attacks_json,
            "blocks": blocks_json,
            "ordinary_second_damage": [],
            "damage": null,
        }))
        .unwrap();
    }

    #[test]
    fn chosen_damage_type_uses_the_designating_source_and_exact_dealer() {
        use crate::game::artifacts::{EntryRule, fixture_ability, fixture_catalog_v6};
        use crate::game::events::{DamageProgress, commit_damage_with_catalog, prepare_damage_with_catalog};
        let (alice, bob) = (SeatId(0), SeatId(1));
        let source = "00000000-0000-0000-0000-000000000342";
        let chosen = "00000000-0000-0000-0000-000000000343";
        let other = "00000000-0000-0000-0000-000000000344";
        let chooser = test_creature_def(source, "Type chooser", vec![
            fixture_ability(format!("{source}:entry"), AbilityKind::Entry { rule: EntryRule::ChooseCreatureType { options: vec![], counter_per_controlled: None } }, vec![], vec![]),
            fixture_ability(format!("{source}:replace"), AbilityKind::DamageRule { rule: DamageRule::DoubleControlledChosenTypeDamage },
                vec![], vec![]),
        ]);
        let mut elf = test_creature_def(chosen, "Elf", vec![]);
        elf.subtypes = vec!["elf".into()];
        let mut goblin = test_creature_def(other, "Goblin", vec![]);
        goblin.subtypes = vec!["goblin".into()];
        let catalog = fixture_catalog_v6(vec![chooser, elf, goblin]).unwrap();
        let fixture = |id: &str, seat, zone| crate::game::state::FixtureCard {
            definition: id.into(), owner: seat, controller: seat, zone,
            tapped:false, commander:false,
        };
        let mut state = test_state_with_cards(&catalog, vec![
            fixture(source,alice,Zone::Hand), fixture(chosen,alice,Zone::Battlefield),
            fixture(other,alice,Zone::Battlefield), fixture(chosen,bob,Zone::Battlefield),
        ]);
        let hand = state.card(state.objects_in(alice, Zone::Hand)[0]).unwrap().reference();
        let chooser = state.move_object(hand, Zone::Battlefield, Some(alice)).unwrap();
        state.install_entry_creature_type(chooser, "Elf").unwrap();

        for (seat, definition, recipient, expected_life) in [
            (alice, chosen, bob, 18), (alice, other, bob, 19), (bob, chosen, alice, 19),
        ] {
            let dealer = state.battlefield().find(|card| card.controller == seat && card.definition == definition)
                .unwrap().reference();
            let proposal = DamageProposal { source: object_source(dealer, seat),
                target: DamageTarget::Player(recipient), amount: 1, combat: false };
            let DamageProgress::Complete(draft) = prepare_damage_with_catalog(&state,&catalog,vec![proposal]).unwrap()
                else { panic!("one matching double rule should resolve automatically") };
            let mut restored = state.clone();
            commit_damage_with_catalog(&mut restored,&catalog,draft).unwrap();
            assert_eq!(restored.player(recipient).unwrap().life, expected_life);
        }
    }

    #[test]
    fn provider_counter_bonus_and_first_strike_prevention_use_real_damage_events() {
        use crate::game::artifacts::{Keyword, fixture_ability, fixture_catalog_v6};
        use crate::game::events::{DamageProgress, commit_damage_with_catalog, prepare_damage_with_catalog};
        let (alice, bob) = (SeatId(0), SeatId(1));
        let fire_id = "00000000-0000-0000-0000-000000000337";
        let ward_id = "00000000-0000-0000-0000-000000000338";
        let striker_id = "00000000-0000-0000-0000-000000000339";
        let other_id = "00000000-0000-0000-0000-000000000340";
        let mut fire = test_creature_def(fire_id, "Fire source", vec![fixture_ability(
            format!("{fire_id}:rule"), AbilityKind::DamageRule {
                rule: DamageRule::AddProviderCounterToOpponentDamage { counter: CounterKind::Fire },
            }, vec![], vec![],
        )]);
        fire.card_types = vec![CardType::Enchantment];
        fire.power = None;
        fire.toughness = None;
        let ward = test_creature_def(ward_id, "Ward", vec![fixture_ability(
            format!("{ward_id}:rule"), AbilityKind::DamageRule { rule: DamageRule::PreventAll {
                source: ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                    keywords_all: vec![Keyword::FirstStrike], ..Default::default()
                },
                recipient: DamageRecipientPredicate::SelfSource, combat: None,
                source_controller_turn_only: false, application_group: None,
            }}, vec![], vec![],
        )]);
        let mut striker = test_creature_def(striker_id, "First striker", vec![]);
        striker.keywords = vec![Keyword::FirstStrike];
        let catalog = fixture_catalog_v6(vec![fire, ward, striker,
            test_creature_def(other_id, "Other", vec![])]).unwrap();
        let fixture = |id: &str, seat| crate::game::state::FixtureCard {
            definition: id.into(), owner:seat, controller:seat, zone:Zone::Battlefield,
            tapped:false, commander:false,
        };
        let mut state = test_state_with_cards(&catalog, vec![
            fixture(fire_id, alice), fixture(ward_id, alice), fixture(striker_id, bob), fixture(other_id, bob),
        ]);
        let fire = find_battlefield_ref(&state, fire_id);
        let ward = find_battlefield_ref(&state, ward_id);
        let striker = find_battlefield_ref(&state, striker_id);
        let other = find_battlefield_ref(&state, other_id);
        state.add_counters(fire, "fire", 3).unwrap();
        let run = |state: &State, source, target| {
            let mut branch = state.clone();
            let proposal = DamageProposal { source, target, amount: 1, combat: false };
            let DamageProgress::Complete(draft) = prepare_damage_with_catalog(&branch, &catalog, vec![proposal]).unwrap()
                else { panic!("this replacement set should resolve automatically") };
            commit_damage_with_catalog(&mut branch, &catalog, draft).unwrap();
            branch
        };
        let affected = run(&state, object_source(ward, alice), DamageTarget::Player(bob));
        assert_eq!(affected.player(bob).unwrap().life, 16);
        let unaffected = run(&state, object_source(striker, bob), DamageTarget::Player(alice));
        assert_eq!(unaffected.player(alice).unwrap().life, 19);
        assert_eq!(run(&state, object_source(striker, bob), DamageTarget::Object(ward))
            .object(ward).unwrap().marked_damage, 0);
        assert_eq!(run(&state, object_source(other, bob), DamageTarget::Object(ward))
            .object(ward).unwrap().marked_damage, 1);
    }

    #[test]
    fn combat_doubling_uses_the_exact_live_equipped_source_and_recipient() {
        use crate::game::events::{
            DamageProgress, commit_damage_with_catalog, prepare_damage_with_catalog,
        };

        let [alice, bob] = [SeatId(0), SeatId(1)];
        let equipment = "00000000-0000-0000-0000-000000000118";
        let wearer = "00000000-0000-0000-0000-000000000119";
        let other = "00000000-0000-0000-0000-000000000120";
        let replacement = |received: bool| DamageRule::Multiply {
            factor: 2,
            source: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                is_source_attached_object: (!received).then_some(true),
                exclude_attached_object: received,
                ..ObjectPredicate::default()
            },
            recipient: if received {
                DamageRecipientPredicate::SourceAttachedObjectOfType { card_type: CardType::Creature }
            } else { DamageRecipientPredicate::Any },
            combat: Some(true),
        };
        let rules = [false, true].into_iter().enumerate().map(|(i, received)| {
            crate::game::artifacts::fixture_ability(
                format!("{equipment}:static:{i}"),
                AbilityKind::DamageRule { rule: replacement(received) },
                vec![],
                vec![],
            )
        }).collect();
        let mut equipment_def = test_creature_def(equipment, "Equipment", rules);
        equipment_def.card_types = vec![CardType::Artifact];
        equipment_def.subtypes = vec!["Equipment".into()];
        equipment_def.power = None;
        equipment_def.toughness = None;
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![
            equipment_def,
            test_creature_def(wearer, "Wearer", vec![]),
            test_creature_def(other, "Other", vec![]),
        ]).unwrap();
        let fixture = |id: &str, seat| crate::game::state::FixtureCard {
            definition: id.into(),
            owner: seat,
            controller: seat,
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        };
        let mut state = test_state_with_cards(&catalog, vec![
            fixture(equipment, alice), fixture(wearer, alice), fixture(other, bob),
        ]);
        let equipment = find_battlefield_ref(&state, equipment);
        let wearer = find_battlefield_ref(&state, wearer);
        let other = find_battlefield_ref(&state, other);
        state.attach_to_object(equipment, wearer).unwrap();
        for (source, target, combat, expected) in [
            (object_source(wearer, alice), wearer, true, 2),
            (object_source(wearer, alice), other, true, 2),
            (object_source(other, bob), wearer, true, 2),
            (object_source(other, bob), other, true, 1),
            (object_source(other, bob), wearer, false, 1),
        ] {
            let proposal = DamageProposal { source, target: DamageTarget::Object(target), amount: 1, combat };
            let DamageProgress::Complete(draft) =
                prepare_damage_with_catalog(&state, &catalog, vec![proposal]).unwrap()
            else {
                panic!("exact source/recipient roles admit at most one multiplier");
            };
            let mut branch = state.clone();
            commit_damage_with_catalog(&mut branch, &catalog, draft).unwrap();
            assert_eq!(branch.object(target).unwrap().marked_damage, expected);
        }
    }

    #[test]
    fn filtered_prevention_uses_exact_recipients_and_committed_amounts() {
        use crate::game::artifacts::{ControllerRelation, object_predicate::CombatStateFilter};
        use crate::game::combat::AttackAssignment;
        use crate::game::events::{
            DamageProgress, commit_damage_with_catalog, prepare_damage_with_catalog,
        };

        let [alice, bob] = [SeatId(0), SeatId(1)];
        let ward = "00000000-0000-0000-0000-000000000114";
        let soldier = "00000000-0000-0000-0000-000000000115";
        let other = "00000000-0000-0000-0000-000000000116";
        let enemy = "00000000-0000-0000-0000-000000000117";
        let fixture = |id: &str, seat| crate::game::state::FixtureCard {
            definition: id.into(),
            owner: seat,
            controller: seat,
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        };
        for (limit, protected_marked_damage) in [(None, 0), (Some(1), 1)] {
            let ability = crate::game::artifacts::fixture_ability(
                format!("{ward}:static"),
                AbilityKind::DamageRule { rule: DamageRule::PreventMatchingPermanent {
                    source: ObjectPredicate::default(),
                    recipient: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        controller: ControllerRelation::ContextController,
                        types_all: vec![CardType::Creature],
                        subtypes_all: vec!["soldier".into()],
                        combat_state: Some(CombatStateFilter::Attacking),
                        exclude_source: true,
                        ..ObjectPredicate::default()
                    },
                    combat: Some(false),
                    amount: limit,
                }},
                vec![],
                vec![],
            );
            let mut ward_def = test_creature_def(ward, "Ward", vec![ability]);
            ward_def.subtypes = vec!["Soldier".into()];
            let mut soldier_def = test_creature_def(soldier, "Soldier", vec![]);
            soldier_def.subtypes = vec!["Soldier".into()];
            let mut enemy_def = test_creature_def(enemy, "Enemy Soldier", vec![]);
            enemy_def.subtypes = vec!["Soldier".into()];
            // These game-event tests inspect committed damage without an SBA pass.
            let catalog = crate::game::artifacts::fixture_catalog_v6(vec![
                ward_def, soldier_def, test_creature_def(other, "Other", vec![]), enemy_def,
            ]).unwrap();
            let mut state = test_state_with_cards(&catalog, vec![
                fixture(ward, alice), fixture(soldier, alice), fixture(other, alice), fixture(enemy, bob),
            ]);
            let ward = find_battlefield_ref(&state, ward);
            let soldier = find_battlefield_ref(&state, soldier);
            let other = find_battlefield_ref(&state, other);
            let enemy = find_battlefield_ref(&state, enemy);
            let source = object_source(enemy, bob);
            let attack = |attacker| (AttackAssignment { attacker, defender: bob, permanent: None }, false);
            for (attacks, target, combat, expected) in [
                (vec![attack(soldier)], soldier, false, protected_marked_damage),
                (vec![], soldier, false, 2),
                (vec![attack(soldier)], soldier, true, 2),
                (vec![attack(ward)], ward, false, 2),
                (vec![attack(other)], other, false, 2),
                (vec![attack(soldier)], enemy, false, 2),
            ] {
                set_combat_state(&mut state, alice, None, vec![], attacks, vec![]);
                let proposal = DamageProposal { source, target: DamageTarget::Object(target), amount: 2, combat };
                let DamageProgress::Complete(draft) =
                    prepare_damage_with_catalog(&state, &catalog, vec![proposal]).unwrap()
                else {
                    panic!("one prevention rule cannot require ordering");
                };
                let mut branch = state.clone();
                commit_damage_with_catalog(&mut branch, &catalog, draft).unwrap();
                assert_eq!(branch.object(target).unwrap().marked_damage, expected);
            }
        }
    }

    #[test]
    fn attacking_prevention_tracks_current_combat_and_revalidates_damage() {
        use crate::game::combat::AttackAssignment;
        use crate::game::events::{
            DamageProgress, commit_damage_with_catalog, prepare_damage_with_catalog,
        };

        let [alice, bob] = [SeatId(0), SeatId(1)];
        let ward = "00000000-0000-0000-0000-000000000111";
        let attacker = "00000000-0000-0000-0000-000000000112";
        let enemy = "00000000-0000-0000-0000-000000000113";
        let make_card = |id: &str, seat| crate::game::state::FixtureCard {
            definition: id.into(),
            owner: seat,
            controller: seat,
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        };
        for (scope, artifact, combat, protected) in [
            (LinkedPrevention::ToControlledAttacker { combat_only: false }, false, false, true),
            (LinkedPrevention::ToControlledAttacker { combat_only: true }, false, false, false),
            (LinkedPrevention::ToControlledAttacker { combat_only: true }, false, true, true),
            (LinkedPrevention::CombatToControlledArtifactAttacker, false, true, false),
            (LinkedPrevention::CombatToControlledArtifactAttacker, true, false, false),
            (LinkedPrevention::CombatToControlledArtifactAttacker, true, true, true),
        ] {
            let mut creature = test_creature_def(attacker, "Attacker", vec![]);
            if artifact {
                creature.card_types.insert(0, CardType::Artifact);
            }
            let ability = crate::game::artifacts::fixture_ability(
                format!("{ward}:static"),
                AbilityKind::DamageRule { rule: DamageRule::PreventLinked { scope } },
                vec![],
                vec![],
            );
            let catalog = crate::game::artifacts::fixture_catalog_v6(vec![
                test_creature_def(ward, "Ward", vec![ability]),
                creature,
                test_creature_def(enemy, "Opponent", vec![]),
            ]).unwrap();
            let mut state = test_state_with_cards(&catalog, vec![
                make_card(ward, alice), make_card(attacker, alice), make_card(enemy, bob),
            ]);
            let target = find_battlefield_ref(&state, attacker);
            let source = object_source(find_battlefield_ref(&state, enemy), bob);
            let proposal = DamageProposal { source, target: DamageTarget::Object(target), amount: 1, combat };
            let prepare = |state: &State, proposal| {
                let DamageProgress::Complete(draft) =
                    prepare_damage_with_catalog(state, &catalog, vec![proposal]).unwrap()
                else {
                    panic!("a single prevention effect needs no ordering decision")
                };
                draft
            };
            let idle = prepare(&state, proposal);
            let mut idle_branch = state.clone();
            commit_damage_with_catalog(&mut idle_branch, &catalog, idle.clone()).unwrap();
            assert_eq!(idle_branch.object(target).unwrap().marked_damage, 1);

            let attack = AttackAssignment { attacker: target, defender: bob, permanent: None };
            set_combat_state(&mut state, alice, None, vec![], vec![(attack, false)], vec![]);
            assert!(commit_damage_with_catalog(&mut state, &catalog, idle).is_err());
            assert_eq!(state.object(target).unwrap().marked_damage, 0);

            let live = prepare(&state, proposal);
            let mut branch = state.clone();
            commit_damage_with_catalog(&mut branch, &catalog, live.clone()).unwrap();
            assert_eq!(branch.object(target).unwrap().marked_damage, if protected { 0 } else { 1 });

            if protected {
                use crate::game::events::{
                    DamageContinuation, register_damage_modifier, validate_damage_continuation_with_catalog,
                };
                let mut pending = state.clone();
                register_damage_modifier(&mut pending, NewDamageModifier {
                    scope: DamageScope::Target(proposal.target),
                    effect: DamageModifierEffect::Add { amount: 1 },
                    label: "Increase damage".into(),
                    expires_after_turn: None,
                    combat: None,
                    application_group: None,
                    source: None,
                    scope_filter: None,
                    aftermath_token: None,
                }).unwrap();
                let DamageProgress::Awaiting(choice) =
                    prepare_damage_with_catalog(&pending, &catalog, vec![proposal]).unwrap()
                else {
                    panic!("the recipient orders the increase and prevention")
                };
                let encoded = serde_json::to_vec(&choice).unwrap();
                let restored: DamageContinuation = serde_json::from_slice(&encoded).unwrap();
                validate_damage_continuation_with_catalog(&pending, &catalog, &restored).unwrap();
                set_combat_state(&mut pending, alice, None, vec![], vec![], vec![]);
                assert!(validate_damage_continuation_with_catalog(&pending, &catalog, &restored).is_err());
            }

            let mut prohibited = proposal;
            prohibited.source.keywords.prevention_prohibited = true;
            let draft = prepare(&state, prohibited);
            let mut branch = state.clone();
            commit_damage_with_catalog(&mut branch, &catalog, draft).unwrap();
            assert_eq!(branch.object(target).unwrap().marked_damage, 1);

            set_combat_state(&mut state, alice, None, vec![], vec![], vec![]);
            assert!(commit_damage_with_catalog(&mut state, &catalog, live).is_err());
            assert_eq!(state.object(target).unwrap().marked_damage, 0);
        }
    }

    #[test]
    fn prevent_and_remove_counter_gates_on_live_counters_and_emits_spec() {
        let [alice, bob] = [SeatId(0), SeatId(1)];
        let phantom_id = "00000000-0000-0000-0000-000000000101";
        let fixed_id = "00000000-0000-0000-0000-000000000102";
        let attacker_id = "00000000-0000-0000-0000-000000000103";

        let phantom_def = test_creature_def(
            phantom_id,
            "Phantom Test",
            vec![crate::game::artifacts::fixture_ability(
                format!("{phantom_id}:static"),
                AbilityKind::DamageRule {
                    rule: DamageRule::PreventAndRemoveCounter {
                        source: ObjectPredicate::default(),
                        recipient: DamageRecipientPredicate::SelfSource,
                        combat: None,
                        counter_name: "+1/+1".into(),
                        amount: None,
                        require_counter: true,
                    },
                },
                Vec::new(),
                Vec::new(),
            )],
        );
        let fixed_def = test_creature_def(
            fixed_id,
            "Fixed Counter Ward",
            vec![crate::game::artifacts::fixture_ability(
                format!("{fixed_id}:static"),
                AbilityKind::DamageRule {
                    rule: DamageRule::PreventAndRemoveCounter {
                        source: ObjectPredicate::default(),
                        recipient: DamageRecipientPredicate::SelfSource,
                        combat: Some(true),
                        counter_name: "+1/+1".into(),
                        amount: Some(3),
                        require_counter: false,
                    },
                },
                Vec::new(),
                Vec::new(),
            )],
        );
        let attacker_def = test_creature_def(attacker_id, "Attacker", Vec::new());
        let catalog =
            crate::game::artifacts::fixture_catalog_v6(vec![phantom_def, fixed_def, attacker_def])
                .unwrap();

        let make_card = |def_id: &str, seat: SeatId| crate::game::state::FixtureCard {
            definition: def_id.into(),
            owner: seat,
            controller: seat,
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        };
        let mut state = test_state_with_cards(
            &catalog,
            vec![
                make_card(phantom_id, alice),
                make_card(fixed_id, alice),
                make_card(attacker_id, bob),
            ],
        );
        let phantom = find_battlefield_ref(&state, phantom_id);
        let fixed = find_battlefield_ref(&state, fixed_id);
        let attacker = find_battlefield_ref(&state, attacker_id);
        let src = object_source(attacker, bob);
        let proposals = vec![
            DamageProposal {
                source: src,
                target: DamageTarget::Object(phantom),
                amount: 4,
                combat: true,
            },
            DamageProposal {
                source: src,
                target: DamageTarget::Object(fixed),
                amount: 4,
                combat: true,
            },
        ];

        // With 0 counters: require_counter=true skips phantom; require_counter=false keeps fixed.
        let (mods_zero, specs_zero) =
            gather_with_counter_removals(&state, &catalog, &proposals, &[]).unwrap();
        assert_eq!(mods_zero.len(), 1);
        assert_eq!(mods_zero[0].provider, fixed);
        assert_eq!(
            mods_zero[0].modifier.spec.effect,
            DamageModifierEffect::Prevent {
                amount: PreventionAmount::Fixed { amount: 3 },
                aftermath: None,
            }
        );
        assert_eq!(
            specs_zero,
            vec![(
                mods_zero[0].modifier.id,
                CounterRemovalSpec {
                    subject: fixed,
                    counter_name: "+1/+1".into(),
                    require_counter: false,
                    remaining: 0,
                },
            )]
        );
        assert!(gather(&state, &catalog, &proposals, &[]).is_err());

        // With 2 counters on phantom: emits PreventionAmount::All + matching CounterRemovalSpec.
        state
            .object_mut(phantom)
            .unwrap()
            .counters
            .insert("+1/+1".into(), 2);
        let (mods_live, specs_live) =
            gather_with_counter_removals(&state, &catalog, &proposals, &[]).unwrap();
        let phantom_mod = mods_live.iter().find(|m| m.provider == phantom).unwrap();
        assert_eq!(
            phantom_mod.modifier.spec.effect,
            DamageModifierEffect::Prevent {
                amount: PreventionAmount::All,
                aftermath: None,
            }
        );
        assert!(phantom_mod.matches(src, true, Some(phantom), alice, false, &[CardType::Creature]));
        assert!(!phantom_mod.matches(src, true, Some(fixed), alice, false, &[CardType::Creature]));
        assert!(specs_live.contains(&(
            phantom_mod.modifier.id,
            CounterRemovalSpec {
                subject: phantom,
                counter_name: "+1/+1".into(),
                require_counter: true,
                remaining: 2,
            },
        )));
    }

    #[test]
    fn redirect_to_source_gates_untapped_and_unblocked_and_redirects_to_provider() {
        use crate::game::combat::{AttackAssignment, BlockAssignment};

        let [alice, bob] = [SeatId(0), SeatId(1)];
        let redirector_id = "00000000-0000-0000-0000-000000000201";
        let attacker_id = "00000000-0000-0000-0000-000000000202";
        let blocker_id = "00000000-0000-0000-0000-000000000203";

        let redirector_def = test_creature_def(
            redirector_id,
            "Guardian Test",
            vec![crate::game::artifacts::fixture_ability(
                format!("{redirector_id}:static"),
                AbilityKind::DamageRule {
                    rule: DamageRule::RedirectToSource {
                        source: ObjectPredicate {
                            types_all: vec![CardType::Creature],
                            ..ObjectPredicate::default()
                        },
                        recipient: DamageRecipientPredicate::Controller,
                        combat: Some(true),
                        redirector_untapped: true,
                        source_unblocked: true,
                    },
                },
                Vec::new(),
                Vec::new(),
            )],
        );
        let attacker_def = test_creature_def(attacker_id, "Attacker", Vec::new());
        let blocker_def = test_creature_def(blocker_id, "Blocker", Vec::new());
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![
            redirector_def,
            attacker_def,
            blocker_def,
        ])
        .unwrap();

        let make_card = |def_id: &str, seat: SeatId, tapped: bool| crate::game::state::FixtureCard {
            definition: def_id.into(),
            owner: seat,
            controller: seat,
            zone: Zone::Battlefield,
            tapped,
            commander: false,
        };
        let mut state = test_state_with_cards(
            &catalog,
            vec![
                make_card(redirector_id, alice, false),
                make_card(attacker_id, bob, false),
                make_card(blocker_id, alice, false),
            ],
        );
        let redirector = find_battlefield_ref(&state, redirector_id);
        let attacker = find_battlefield_ref(&state, attacker_id);
        let blocker = find_battlefield_ref(&state, blocker_id);
        let src = object_source(attacker, bob);
        let proposals = vec![DamageProposal {
            source: src,
            target: DamageTarget::Player(alice),
            amount: 3,
            combat: true,
        }];

        // Non-attacking source: RedirectToSource emits modifier with empty qualified_sources.
        let mods_idle = gather(&state, &catalog, &proposals, &[]).unwrap();
        assert_eq!(mods_idle.len(), 1);
        assert_eq!(
            mods_idle[0].modifier.spec.effect,
            DamageModifierEffect::Redirect {
                target: DamageTarget::Object(redirector),
            }
        );
        assert!(mods_idle[0].qualified_sources.is_empty());

        let assignment = AttackAssignment {
            attacker,
            defender: alice,
            permanent: None,
        };
        // Blockers not declared yet -> not unblocked.
        set_combat_state(&mut state, bob, None, vec![], vec![(assignment, false)], vec![]);
        let mods_pre_block = gather(&state, &catalog, &proposals, &[]).unwrap();
        assert!(mods_pre_block[0].qualified_sources.is_empty());

        // Blockers declared and attacker unblocked -> source qualifies and matches controller.
        set_combat_state(
            &mut state,
            bob,
            None,
            vec![alice],
            vec![(assignment, false)],
            vec![],
        );
        let mods_unblocked = gather(&state, &catalog, &proposals, &[]).unwrap();
        assert_eq!(mods_unblocked[0].qualified_sources, vec![src]);
        assert!(mods_unblocked[0].matches(src, true, None, alice, true, &[]));
        assert!(!mods_unblocked[0].matches(src, false, None, alice, true, &[]));
        assert!(!mods_unblocked[0].matches(src, true, None, bob, true, &[]));

        // Tapped redirector fails redirector_untapped gate.
        state.object_mut(redirector).unwrap().tapped = true;
        let mods_tapped = gather(&state, &catalog, &proposals, &[]).unwrap();
        assert!(mods_tapped.is_empty());
        state.object_mut(redirector).unwrap().tapped = false;

        // Currently blocked attacker does not qualify.
        let block = BlockAssignment { blocker, attacker };
        set_combat_state(
            &mut state,
            bob,
            None,
            vec![alice],
            vec![(assignment, true)],
            vec![(block, alice)],
        );
        let mods_blocked = gather(&state, &catalog, &proposals, &[]).unwrap();
        assert!(mods_blocked[0].qualified_sources.is_empty());

        // Departed blocker recorded in BlockersDeclared still counts as blocked (CR 509.1h).
        let decl = super::super::emit(
            &mut state,
            EventKind::Combat(CombatEvent::AttackersDeclared {
                player: bob,
                attackers: vec![assignment],
                declaration: None,
            }),
        )
        .unwrap();
        set_combat_state(
            &mut state,
            bob,
            Some(decl),
            vec![alice],
            vec![(assignment, false)],
            vec![],
        );
        super::super::emit(
            &mut state,
            EventKind::Combat(CombatEvent::BlockersDeclared {
                player: alice,
                blockers: vec![block],
                automatic: false,
            }),
        )
        .unwrap();
        let mods_departed_blocker = gather(&state, &catalog, &proposals, &[]).unwrap();
        assert!(mods_departed_blocker[0].qualified_sources.is_empty());
    }

    #[test]
    fn source_scoped_single_instance_shield_consumes_once_and_respects_source_and_prohibition() {
        let [alice, bob] = [SeatId(0), SeatId(1)];
        let chosen_id = "00000000-0000-0000-0000-000000000301";
        let other_id = "00000000-0000-0000-0000-000000000302";
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![
            test_creature_def(chosen_id, "Chosen Source", Vec::new()),
            test_creature_def(other_id, "Other Source", Vec::new()),
        ])
        .unwrap();
        let make_card = |def_id: &str, seat: SeatId| crate::game::state::FixtureCard {
            definition: def_id.into(),
            owner: seat,
            controller: seat,
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        };
        let state = test_state_with_cards(
            &catalog,
            vec![make_card(chosen_id, bob), make_card(other_id, bob)],
        );
        let chosen = find_battlefield_ref(&state, chosen_id);
        let other = find_battlefield_ref(&state, other_id);

        let mut shield = SourceScopedShield {
            matcher: ChosenSourceMatcher::Object(chosen),
            target: Some(DamageTarget::Player(alice)),
            limit: Some(3),
            consumed: false,
            expires_after_turn: Some(5),
        };

        // Wrong source does not consume shield.
        let mut wrong_source = DamageProposal {
            source: object_source(other, bob),
            target: DamageTarget::Player(alice),
            amount: 4,
            combat: false,
        };
        assert_eq!(
            shield
                .try_consume_instance(&state, &catalog, &mut wrong_source, 1)
                .unwrap(),
            0
        );
        assert_eq!(wrong_source.amount, 4);
        assert!(!shield.consumed);

        // Wrong target does not consume shield.
        let mut wrong_target = DamageProposal {
            source: object_source(chosen, bob),
            target: DamageTarget::Player(bob),
            amount: 4,
            combat: false,
        };
        assert_eq!(
            shield
                .try_consume_instance(&state, &catalog, &mut wrong_target, 1)
                .unwrap(),
            0
        );
        assert!(!shield.consumed);

        // Prevention prohibited (CR 615.12) leaves shield unused.
        let mut prohibited = DamageProposal {
            source: DamageSource {
                keywords: DamageKeywords {
                    prevention_prohibited: true,
                    ..DamageKeywords::default()
                },
                ..object_source(chosen, bob)
            },
            target: DamageTarget::Player(alice),
            amount: 4,
            combat: false,
        };
        assert_eq!(
            shield
                .try_consume_instance(&state, &catalog, &mut prohibited, 1)
                .unwrap(),
            0
        );
        assert_eq!(prohibited.amount, 4);
        assert!(!shield.consumed);

        // First matching instance consumes shield up to limit.
        let mut first = DamageProposal {
            source: object_source(chosen, bob),
            target: DamageTarget::Player(alice),
            amount: 5,
            combat: false,
        };
        assert_eq!(
            shield
                .try_consume_instance(&state, &catalog, &mut first, 1)
                .unwrap(),
            3
        );
        assert_eq!(first.amount, 2);
        assert!(shield.consumed);

        // Subsequent matching instance is not prevented.
        let mut second = DamageProposal {
            source: object_source(chosen, bob),
            target: DamageTarget::Player(alice),
            amount: 5,
            combat: false,
        };
        assert_eq!(
            shield
                .try_consume_instance(&state, &catalog, &mut second, 1)
                .unwrap(),
            0
        );
        assert_eq!(second.amount, 5);

        // Predicate matcher works with ObjectPredicate.
        let mut predicate_shield = SourceScopedShield {
            matcher: ChosenSourceMatcher::Predicate {
                controller: alice,
                provider: None,
                predicate: ObjectPredicate {
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
            },
            target: None,
            limit: None,
            consumed: false,
            expires_after_turn: None,
        };
        let mut pred_proposal = DamageProposal {
            source: object_source(other, bob),
            target: DamageTarget::Player(alice),
            amount: 7,
            combat: true,
        };
        assert_eq!(
            predicate_shield
                .try_consume_instance(&state, &catalog, &mut pred_proposal, 1)
                .unwrap(),
            7
        );
        assert_eq!(pred_proposal.amount, 0);
        assert!(predicate_shield.consumed);
        assert!(
            predicate_shield
                .to_damage_modifier_spec("Predicate shield".into())
                .is_err()
        );
    }

    #[test]
    fn chosen_source_shield_and_redirection_builders_validate_and_register() {
        let [alice, bob] = [SeatId(0), SeatId(1)];
        let chosen_id = "00000000-0000-0000-0000-000000000401";
        let dest_id = "00000000-0000-0000-0000-000000000402";
        let catalog = crate::game::artifacts::fixture_catalog_v6(vec![
            test_creature_def(chosen_id, "Chosen Source", Vec::new()),
            test_creature_def(dest_id, "Redirect Target", Vec::new()),
        ])
        .unwrap();
        let make_card = |def_id: &str, seat: SeatId| crate::game::state::FixtureCard {
            definition: def_id.into(),
            owner: seat,
            controller: seat,
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        };
        let mut state = test_state_with_cards(
            &catalog,
            vec![make_card(chosen_id, bob), make_card(dest_id, alice)],
        );
        let chosen = find_battlefield_ref(&state, chosen_id);
        let dest = find_battlefield_ref(&state, dest_id);

        // Shield rejects limit == Some(0).
        assert!(
            build_chosen_source_shield_modifier(
                chosen,
                Some(DamageTarget::Player(alice)),
                Some(0),
                None,
                "Invalid shield".into(),
            )
            .is_err()
        );

        let shield_spec = build_chosen_source_shield_modifier(
            chosen,
            Some(DamageTarget::Player(alice)),
            Some(4),
            Some(2),
            "Prevent next 4 from chosen source".into(),
        )
        .unwrap();
        assert_eq!(shield_spec.scope, DamageScope::Target(DamageTarget::Player(alice)));
        assert_eq!(shield_spec.source, Some(chosen));
        assert_eq!(
            shield_spec.effect,
            DamageModifierEffect::Prevent {
                amount: PreventionAmount::NextInstance { limit: Some(4) },
                aftermath: None,
            }
        );
        let _shield_id = register_chosen_source_shield(
            &mut state,
            chosen,
            None,
            None,
            Some(2),
            "Prevent next damage from chosen source".into(),
        )
        .unwrap();

        // Redirection validates version 1/2 and rejects unsupported versions.
        assert!(
            build_chosen_source_redirection_modifier(
                chosen,
                Some(DamageTarget::Player(alice)),
                DamageTarget::Object(dest),
                Some(3),
                None,
                "Invalid version".into(),
            )
            .is_err()
        );

        for version in [None, Some(1), Some(2)] {
            let redirect_spec = build_chosen_source_redirection_modifier(
                chosen,
                Some(DamageTarget::Player(alice)),
                DamageTarget::Object(dest),
                version,
                Some(3),
                "Redirect chosen source damage".into(),
            )
            .unwrap();
            assert_eq!(
                redirect_spec.scope,
                DamageScope::Target(DamageTarget::Player(alice))
            );
            assert_eq!(redirect_spec.source, Some(chosen));
            assert_eq!(
                redirect_spec.effect,
                DamageModifierEffect::Redirect {
                    target: DamageTarget::Object(dest),
                }
            );
        }

        let _redirect_id = register_chosen_source_redirection(
            &mut state,
            chosen,
            None,
            DamageTarget::Object(dest),
            Some(2),
            Some(3),
            "Redirect chosen source damage (v2)".into(),
        )
        .unwrap();
    }
}
