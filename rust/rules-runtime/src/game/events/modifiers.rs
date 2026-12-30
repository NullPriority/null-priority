use super::{
    DamageModifier, DamageModifierEffect, DamageProposal, DamageScope, DamageSource, EventError,
    ModifierId, NewDamageModifier, PreventionAftermath, PreventionAmount,
};
use crate::game::artifacts::damage_rules::{
    DamageRecipientPredicate, PreventionProhibition, PreventionProhibitionScope,
};
use crate::game::artifacts::{
    AbilityDefinition, AbilityId, AbilityKind, CardDefinition, CardType, Catalog, DamageRule,
    ManaColor, ObjectPredicate,
};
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
}

impl CatalogModifier {
    pub(super) fn matches(
        &self,
        source: DamageSource,
        combat: bool,
        target_controller: SeatId,
        target_is_player: bool,
        target_types: &[CardType],
    ) -> bool {
        if self.combat.is_some_and(|required| required != combat) {
            return false;
        }
        if !self.recipient.matches_recipient(
            self.controller,
            target_controller,
            target_is_player,
            target_types,
        ) {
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
        && predicate.token.is_none()
        && predicate.mana_value.is_none()
        && predicate.counter_absence.is_none()
        && !predicate.needs_completed_facts()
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
) -> Result<bool, EventError> {
    if source_controller_turn_only && source.controller != state.active_player() {
        return Ok(false);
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
            for ability in &definition.abilities {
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
    #[cfg(feature = "native-profile")]
    let _profile = crate::game::profile::scope("events.damage_modifiers");
    let sources = collect_damage_sources(proposals, active);
    let mut modifiers = Vec::new();
    for_each_live_battlefield_ability(
        state,
        catalog,
        "damage modifier roster is stale",
        |provider, controller, definition, ability| {
            let AbilityKind::DamageRule { rule } = &ability.kind else {
                return Ok(());
            };
            let (
                predicate,
                recipient,
                combat,
                source_untapped,
                source_controller_turn_only,
                application_group,
                scope,
                effect,
                label,
            ) = match rule {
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
                        None,
                        scope,
                        DamageModifierEffect::Add { amount: *amount },
                        format!("{} adds {amount} to this damage", definition.name),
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
                        None,
                        DamageScope::Any,
                        DamageModifierEffect::Multiply { factor: *factor },
                        format!("{} multiplies this damage by {factor}", definition.name),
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
                        None,
                        DamageScope::Any,
                        DamageModifierEffect::Prevent {
                            amount: PreventionAmount::Fixed { amount: *amount },
                            aftermath: None,
                        },
                        format!("{} prevents {amount} of this damage", definition.name),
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
                        application_group.clone(),
                        DamageScope::Any,
                        DamageModifierEffect::Prevent {
                            amount: PreventionAmount::All,
                            aftermath: None,
                        },
                        format!("{} prevents all of this damage", definition.name),
                    )
                }
                DamageRule::ProhibitPrevention(_)
                | DamageRule::ProhibitPreventionScoped { .. } => return Ok(()),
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
                if matches_damage_source(
                    state,
                    catalog,
                    *source,
                    &colors[..*len],
                    predicate,
                    context,
                    source_untapped,
                    source_controller_turn_only,
                )? && !qualified_sources.contains(source)
                {
                    qualified_sources.push(*source);
                }
            }
            modifiers.push(CatalogModifier {
                provider,
                ability: ability.id.clone(),
                controller,
                modifier: DamageModifier {
                    id: ModifierId(id),
                    spec: NewDamageModifier {
                        scope,
                        effect,
                        label,
                        expires_after_turn: None,
                        combat: None,
                        application_group: None,
                        source: None,
                        scope_filter: None,
                    },
                },
                qualified_sources,
                recipient,
                combat,
                application_group,
            });
            Ok(())
        },
    )?;
    Ok(modifiers)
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
                },
            },
            qualified_sources: vec![qualified],
            recipient: DamageRecipientPredicate::OpponentPermanent,
            combat: Some(true),
            application_group: None,
        };
        assert!(entry.matches(qualified, true, bob, false, &[CardType::Creature]));
        assert!(!entry.matches(qualified, false, bob, false, &[CardType::Creature]));
        assert!(!entry.matches(qualified, true, bob, true, &[]));
        assert!(!entry.matches(qualified, true, alice, false, &[CardType::Creature]));
        assert!(!entry.matches(other, true, bob, false, &[CardType::Creature]));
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
}
