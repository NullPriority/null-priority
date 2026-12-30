use super::{
    DamageModifier, DamageModifierEffect, DamageProposal, DamageScope, DamageSource, EventError,
    ModifierId, NewDamageModifier, PreventionAftermath,
};
use crate::game::artifacts::{AbilityId, AbilityKind, Catalog};
use crate::game::layers::{MatchContext, matches_source_facts};
use crate::game::state::{ObjectRef, State, Zone};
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
    for seat in state.live_seats() {
        for &id in state.objects_in(seat, Zone::Battlefield) {
            let card = state
                .card(id)
                .ok_or(EventError::Invalid("damage modifier roster is stale"))?;
            if card.face_down || card.phased_out {
                continue;
            }
            let definition = catalog
                .card(&card.definition)
                .ok_or(EventError::Invalid("damage modifier has no loaded source"))?;
            for ability in &definition.abilities {
                let AbilityKind::DamageRule { rule } = &ability.kind else {
                    continue;
                };
                let (color, amount) = rule.closed_addition().ok_or(EventError::Unsupported(
                    "unrepresented additive damage predicate",
                ))?;
                let id = CATALOG_MODIFIER_ID
                    .checked_add(modifiers.len() as u64)
                    .filter(|id| *id < PROTECTION_MODIFIER_ID)
                    .ok_or(EventError::Invalid("too many damage replacement sources"))?;
                let super::super::artifacts::DamageRule::AddAmount {
                    source: predicate, ..
                } = rule;
                let context = MatchContext {
                    controller: card.controller,
                    source: Some(card.reference()),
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
                    provider: card.reference(),
                    ability: ability.id.clone(),
                    modifier: DamageModifier {
                        id: ModifierId(id),
                        spec: NewDamageModifier {
                            scope: DamageScope::ControllerSourcesToOpponents {
                                controller: card.controller,
                                color,
                            },
                            effect: DamageModifierEffect::Add { amount },
                            label: format!("{} adds {amount} to this damage", definition.name),
                            expires_after_turn: None,
                        },
                    },
                });
            }
        }
    }
    Ok(modifiers)
}
