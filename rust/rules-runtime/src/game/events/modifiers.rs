use super::{
    DamageModifier, DamageModifierEffect, DamageProposal, DamageScope, DamageSource, EventError,
    ModifierId, NewDamageModifier, PreventionAftermath,
};
use crate::game::artifacts::damage_rules::PreventionProhibition;
use crate::game::artifacts::{
    AbilityDefinition, AbilityId, AbilityKind, CardDefinition, Catalog, DamageRule,
};
use crate::game::layers::{MatchContext, matches_source_facts};
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use serde::{Deserialize, Serialize};

pub(super) const CATALOG_MODIFIER_ID: u64 = 1 << 63;
pub(super) const PROTECTION_MODIFIER_ID: u64 = 3 << 62;
pub(super) const SHIELD_COUNTER_MODIFIER_ID: u64 = 7 << 61;

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct CatalogModifier {
    pub provider: ObjectRef,
    pub ability: AbilityId,
    pub modifier: DamageModifier,
    pub qualified_sources: Vec<DamageSource>,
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
    let sources: Vec<_> = proposals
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
        .collect();
    let mut modifiers = Vec::new();
    for_each_live_battlefield_ability(
        state,
        catalog,
        "damage modifier roster is stale",
        |provider, controller, definition, ability| {
            let AbilityKind::DamageRule { rule } = &ability.kind else {
                return Ok(());
            };
            let (predicate, color, amount) = match rule {
                DamageRule::AddAmount { source, .. } => {
                    let (color, amount) = rule.closed_addition().ok_or(EventError::Unsupported(
                        "unrepresented additive damage predicate",
                    ))?;
                    (source, color, amount)
                }
                DamageRule::ProhibitPrevention(_) => return Ok(()),
            };
            let id = CATALOG_MODIFIER_ID
                .checked_add(modifiers.len() as u64)
                .filter(|id| *id < PROTECTION_MODIFIER_ID)
                .ok_or(EventError::Invalid("too many damage replacement sources"))?;
            let context = MatchContext {
                controller,
                source: Some(provider),
            };
            let qualified_sources = sources
                .iter()
                .filter_map(|(source, (colors, len))| {
                    matches_source_facts(
                        source.object,
                        source.controller,
                        &colors[..*len],
                        predicate,
                        context,
                    )
                    .then_some(*source)
                })
                .collect();
            modifiers.push(CatalogModifier {
                qualified_sources,
                provider,
                ability: ability.id.clone(),
                modifier: DamageModifier {
                    id: ModifierId(id),
                    spec: NewDamageModifier {
                        scope: DamageScope::ControllerSourcesToOpponents { controller, color },
                        effect: DamageModifierEffect::Add { amount },
                        label: format!("{} adds {amount} to this damage", definition.name),
                        expires_after_turn: None,
                    },
                },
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
