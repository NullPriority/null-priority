//! Compare issued land plays by immediate mana needs in the actor's hand.
//! This is a forecast only. Never create offers, assume a future draw, or
//! treat the estimate as permission to cast or as a payment quote.
use super::{
    AbilityKind, Action, CardType, CardView, Catalog, Observation, OfferId, Operation, Viewer,
};
use crate::game::artifacts::{
    AbilityDefinition, ActivationResult, CardDefinition, CardLayout, ManaColorDomain, ManaCost,
    ManaOutput,
};

#[derive(Clone, Copy, Default)]
struct Supply {
    fixed: [u32; 6],
    flexible: u32,
    any_color: u32,
    identity: [bool; 6],
}

impl Supply {
    fn add(&mut self, output: &ManaOutput, extended: bool) -> bool {
        match output {
            ManaOutput::FixedBundle(bundle) => {
                for (count, gain) in self.fixed.iter_mut().zip(bundle) {
                    *count = count.saturating_add(*gain);
                }
                true
            }
            ManaOutput::OneFrom(ManaColorDomain::CommanderIdentity)
                if self.identity.iter().any(|&v| v) =>
            {
                self.flexible += 1;
                true
            }
            ManaOutput::OneFrom(ManaColorDomain::FixedColors(colors))
                if extended && colors.len() == 5 =>
            {
                let mask = colors.iter().fold(0u8, |acc, c| acc | (1 << c.index()));
                if mask != 0b11111 {
                    return false;
                }
                self.any_color += 1;
                true
            }
            _ => false,
        }
    }

    fn covers(self, cost: &ManaCost) -> bool {
        let mut flexible = self.flexible;
        let mut any = self.any_color;
        for (i, &required) in cost.colored.iter().enumerate() {
            let mut gap = u32::from(required).saturating_sub(self.fixed[i]);
            if self.identity[i] {
                let used = gap.min(flexible);
                flexible -= used;
                gap -= used;
            }
            if gap > 0 {
                if i == 5 || gap > any {
                    return false;
                }
                any -= gap;
            }
        }
        let needed =
            u64::from(cost.generic) + cost.colored.iter().copied().map(u64::from).sum::<u64>();
        self.fixed.into_iter().map(u64::from).sum::<u64>()
            + u64::from(self.flexible)
            + u64::from(self.any_color)
            >= needed
    }
}

fn printed<'a>(catalog: &'a Catalog, card: &CardView) -> Option<&'a CardDefinition> {
    if card.face_down || card.phased_out {
        return None;
    }
    let def = catalog.card(card.definition.as_deref()?)?;
    (def.layout == CardLayout::Single && !def.token).then_some(def)
}

/// Limit the estimate to untapped lands with a single plain tap ability.
/// Lands with entry effects, extra costs or restrictions retain ordinary order.
fn output(def: &CardDefinition) -> Option<&ManaOutput> {
    if !def.card_types.contains(&CardType::Land) {
        return None;
    }
    let [ability] = def.abilities.as_slice() else {
        return None;
    };
    tap_output(ability)
}

fn tap_output(ability: &AbilityDefinition) -> Option<&ManaOutput> {
    let AbilityKind::Activated { activation } = &ability.kind else {
        return None;
    };
    let ActivationResult::Mana(mana) = &activation.result else {
        return None;
    };
    let cost = &activation.cost;
    (cost.tap_source
        && !cost.exile_source
        && !cost.discard_source
        && !cost.sacrifice_source
        && !cost.has_non_mana_payment()
        && !cost.costs_mana()
        && activation.spend_restriction.is_none()
        && activation.requirements.is_empty()
        && ability.costs.is_none()
        && ability.instructions.is_empty())
    .then_some(mana)
}

fn price(def: &CardDefinition) -> Option<ManaCost> {
    let price = def.mana_cost?;
    let develops = def.card_types.iter().any(|t| {
        matches!(
            t,
            CardType::Creature
                | CardType::Artifact
                | CardType::Enchantment
                | CardType::Planeswalker
        )
    });
    def.abilities
        .iter()
        .any(|a| {
            matches!(a.kind, AbilityKind::Spell)
                && a.costs.is_none()
                && a.targets.is_empty()
                && a.modes.is_empty()
                && (develops
                    || matches!(
                        a.instructions.as_slice(),
                        [Operation::CreateToken {
                            recipient: None,
                            ..
                        }]
                    ))
        })
        .then_some(price)
}

fn initial_supply(catalog: &Catalog, me: &super::PlayerView) -> Supply {
    let mut base = Supply {
        fixed: me.mana,
        ..Supply::default()
    };
    for c in me.command.iter().filter(|c| c.owner == me.seat) {
        if let Some(def) = printed(catalog, c) {
            for color in &def.color_identity {
                base.identity[color.index()] = true;
            }
        }
    }
    base
}

/// Find an otherwise affordable early play blocked by missing colors.
/// A hand with another payable play or any unknown land is left alone.
pub(crate) fn missing_opening_color(catalog: &Catalog, view: &Observation) -> bool {
    let Some(plan) = &view.opening_plan else {
        return false;
    };
    if plan.duel || plan.free_redraws == 0 || plan.fast_mana || !(2..=5).contains(&plan.lands) {
        return false;
    }
    let Some(d) = &view.decision else {
        return false;
    };
    let Some(me) = view.player(d.actor) else {
        return false;
    };
    if view.viewer != Viewer::Seat(d.actor) {
        return false;
    }
    let mut supply = initial_supply(catalog, me);
    for card in &me.hand {
        if card.card_types.contains(&CardType::Land) {
            let Some(mana) = printed(catalog, card).and_then(output) else {
                return false;
            };
            if !supply.add(mana, true) {
                return false;
            }
        }
    }
    let mut has_play = false;
    for card in me.hand.iter().chain(&me.command) {
        let Some(def) = printed(catalog, card) else {
            return false;
        };
        if let Some(cost) = price(def) {
            let value =
                u32::from(cost.generic) + cost.colored.iter().copied().map(u32::from).sum::<u32>();
            if value <= plan.lands.min(3) as u32 {
                if supply.covers(&cost) {
                    return false;
                }
                has_play = true;
            }
        }
    }
    has_play
}

pub(crate) fn development_lands(
    catalog: &Catalog,
    view: &Observation,
    extended: bool,
) -> Vec<OfferId> {
    let Some(d) = &view.decision else {
        return Vec::new();
    };
    if view.viewer != Viewer::Seat(d.actor)
        || d.actor != view.turn.active
        || !view.stack.is_empty()
        || d.offers
            .iter()
            .filter(|o| matches!(o.action, Action::PlayLand { .. }))
            .take(2)
            .count()
            < 2
    {
        return Vec::new();
    }
    let Some(me) = view.player(d.actor) else {
        return Vec::new();
    };
    if me.hand.len() > 32 || me.battlefield.len() > 96 || d.offers.len() > 256 {
        return Vec::new();
    }
    let mut base = initial_supply(catalog, me);
    // Include mana creatures and artifacts only when the engine offered
    // the ability now. Multiple modes of one permanent are not separate
    // sources. Decline to forecast an ambiguous second tap ability.
    for card in me
        .battlefield
        .iter()
        .filter(|c| !c.tapped && c.controller == d.actor)
    {
        let Some(def) = printed(catalog, card) else {
            continue;
        };
        let mut available = def.abilities.iter().filter_map(|entry| {
            let mana = tap_output(entry)?;
            d.offers
                .iter()
                .any(|o| {
                    matches!(&o.action,Action::Activate{source,ability}
                if *source==card.reference && *ability==entry.id)
                })
                .then_some(mana)
        });
        if let Some(mana) = available.next() {
            if available.next().is_some() || !base.add(mana, extended) {
                return Vec::new();
            }
        }
    }
    let costs: Vec<_> = me
        .hand
        .iter()
        .filter_map(|c| price(printed(catalog, c)?))
        .filter(|cost| !base.covers(cost))
        .collect();
    if costs.is_empty() {
        return Vec::new();
    }
    let mut candidates = Vec::new();
    let mut land_count = 0;
    let mut all = 0u32;
    for offer in &d.offers {
        let Action::PlayLand { source } = offer.action else {
            continue;
        };
        let Some(card) = me.hand.iter().find(|c| c.reference == source) else {
            return Vec::new();
        };
        let Some(mana) = printed(catalog, card).and_then(output) else {
            return Vec::new();
        };
        let mut supply = base;
        if !supply.add(mana, extended) {
            return Vec::new();
        }
        land_count += 1;
        // Compare the sets of spells, not arbitrary weights. A land is
        // preferred only if it keeps every alternative available as well.
        let mask = costs
            .iter()
            .enumerate()
            .filter(|(_, cost)| supply.covers(cost))
            .fold(0u32, |mask, (index, _)| mask | (1u32 << index));
        if mask != 0 {
            all |= mask;
            candidates.push((offer.id, mask));
        }
    }
    candidates.retain(|(_, mask)| !extended || *mask == all);
    if candidates.len() == land_count {
        return Vec::new();
    }
    candidates.into_iter().map(|(id, _)| id).collect()
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn flexible_mana_is_spent_once_and_never_outside_visible_identity() {
        let mut pool = Supply {
            fixed: [1, 0, 0, 0, 0, 0],
            identity: [false, true, false, false, true, false],
            flexible: 1,
            any_color: 0,
        };
        let mut cost = ManaCost {
            generic: 0,
            colored: [1, 1, 0, 0, 0, 0],
        };
        assert!(pool.covers(&cost));
        cost.colored[4] = 1;
        assert!(!pool.covers(&cost));
        pool.flexible += 1;
        assert!(pool.covers(&cost));
        cost.colored[2] = 1;
        pool.flexible += 1;
        assert!(!pool.covers(&cost));
    }
}
