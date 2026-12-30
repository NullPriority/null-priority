//! Immutable entry-time facts for the existing zone transaction.

use super::EventError;
use super::zone::{ZoneChoiceKind, ZoneDeparture, ZoneProposal, ZoneSelection};
use crate::game::artifacts::entry::{BasicLandType, EntryRule};
use crate::game::artifacts::{AbilityId, AbilityKind, CardType, Catalog, CounterKind, ManaColor};
use crate::game::layers::current_characteristics;
use crate::game::state::{ObjectRef, SeatId, State, Zone};
use serde::{Deserialize, Serialize};

pub(super) const ENTRY_COLORS: [ManaColor; 5] = [
    ManaColor::White,
    ManaColor::Blue,
    ManaColor::Black,
    ManaColor::Red,
    ManaColor::Green,
];

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
struct LifeOption {
    ability: AbilityId,
    amount: u32,
    before: i32,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct EntryPlan {
    pub subject: ObjectRef,
    pub controller: SeatId,
    tapped: bool,
    counters: Option<EntryCounters>,
    life: Option<LifeOption>,
    color: Option<AbilityId>,
    // Even with an automatic answer, the live check-land outcome is part
    // of the immutable draft and must still match at completion.
    pub extended: bool,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct EntryCounters {
    pub kind: CounterKind,
    pub amount: u32,
}

#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub(super) struct EntryResult {
    pub tapped: bool,
    pub counters: Option<EntryCounters>,
    pub color: Option<ManaColor>,
    pub life_paid: u32,
}

fn destination_controller(proposal: &ZoneProposal, before: &ZoneDeparture) -> SeatId {
    proposal
        .controller
        .unwrap_or(if before.origin == Zone::Stack {
            before.controller
        } else {
            before.owner
        })
}

pub(super) fn prepare_entry_plan(
    state: &State,
    catalog: &Catalog,
    proposal: &ZoneProposal,
    before: &ZoneDeparture,
) -> Result<Option<EntryPlan>, EventError> {
    if proposal.destination != Zone::Battlefield || before.origin == Zone::Battlefield {
        return Ok(None);
    }
    let definition = catalog
        .card(&before.definition)
        .ok_or(EventError::Invalid("entry source has no loaded definition"))?;
    let controller = destination_controller(proposal, before);
    let mut plan = EntryPlan {
        subject: proposal.object,
        controller,
        tapped: false,
        counters: None,
        life: None,
        color: None,
        extended: false,
    };
    let mut has_tap_rule = false;
    for ability in &definition.abilities {
        let AbilityKind::Entry { rule } = &ability.kind else {
            continue;
        };
        rule.validate().map_err(EventError::Dependency)?;
        if matches!(
            rule,
            EntryRule::Tapped
                | EntryRule::TappedUnlessLifePaid { .. }
                | EntryRule::TappedUnlessControlledBasicType { .. }
        ) {
            if has_tap_rule {
                return Err(EventError::Unsupported("competing entry tap replacements"));
            }
            has_tap_rule = true;
        }
        match rule {
            EntryRule::Tapped => plan.tapped = true,
            EntryRule::PlusOneCounters { amount } if plan.counters.is_none() => {
                plan.counters = Some(EntryCounters {
                    kind: CounterKind::PlusOnePlusOne,
                    amount: *amount,
                });
            }
            EntryRule::Counters { counter, amount } if plan.counters.is_none() => {
                plan.extended = true;
                plan.counters = Some(EntryCounters {
                    kind: *counter,
                    amount: *amount,
                });
            }
            EntryRule::TappedUnlessLifePaid { amount } => {
                if !definition.card_types.contains(&CardType::Land) {
                    return Err(EventError::Unsupported(
                        "entry life rule requires its authored land",
                    ));
                }
                plan.extended = true;
                plan.life = Some(LifeOption {
                    ability: ability.id.clone(),
                    amount: *amount,
                    before: state.player(controller)?.life,
                });
            }
            EntryRule::TappedUnlessControlledBasicType { basic_land_types } => {
                if !definition.card_types.contains(&CardType::Land) {
                    return Err(EventError::Unsupported(
                        "entry subtype rule requires its authored land",
                    ));
                }
                plan.extended = true;
                plan.tapped = !controls_matching_land(
                    state,
                    catalog,
                    controller,
                    proposal.object,
                    basic_land_types,
                )?;
            }
            EntryRule::ChooseColor if plan.color.is_none() => {
                plan.extended = true;
                plan.color = Some(ability.id.clone());
            }
            _ => {
                return Err(EventError::Unsupported(
                    "competing entry counter or designation rules",
                ));
            }
        }
    }
    Ok(Some(plan))
}

fn controls_matching_land(
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
    entering: ObjectRef,
    types: &[BasicLandType; 2],
) -> Result<bool, EventError> {
    for &id in state.objects_in(controller, Zone::Battlefield) {
        let card = state
            .card(id)
            .ok_or(EventError::Invalid("entry land check roster is stale"))?;
        let reference = card.reference();
        if reference == entering || card.phased_out || card.face_down {
            continue;
        }
        let Some(facts) =
            current_characteristics(state, catalog, reference).map_err(EventError::Dependency)?
        else {
            continue;
        };
        if facts.controller == controller
            && facts.has_type(CardType::Land)
            && types.iter().any(|kind| {
                facts
                    .subtypes
                    .iter()
                    .any(|subtype| subtype.eq_ignore_ascii_case(kind.as_str()))
            })
        {
            return Ok(true);
        }
    }
    Ok(false)
}

impl EntryPlan {
    pub(super) fn choices(
        &self,
        paid_this_batch: u32,
    ) -> impl Iterator<Item = (&AbilityId, ZoneChoiceKind)> {
        self.life
            .iter()
            .filter(move |life| {
                i64::from(life.before) - i64::from(paid_this_batch) >= i64::from(life.amount)
            })
            .map(|life| {
                (
                    &life.ability,
                    ZoneChoiceKind::EntryPayLife {
                        amount: life.amount,
                    },
                )
            })
            .chain(self.color.iter().map(|ability| {
                (
                    ability,
                    ZoneChoiceKind::EntryColor {
                        colors: ENTRY_COLORS,
                    },
                )
            }))
    }

    pub(super) fn result(
        &self,
        selections: impl IntoIterator<Item = ZoneSelection>,
    ) -> Result<EntryResult, EventError> {
        let mut life = None;
        let mut color = None;
        for selection in selections {
            match selection {
                ZoneSelection::PayLife if self.life.is_some() && life.is_none() => {
                    life = Some(true)
                }
                ZoneSelection::EnterTapped if self.life.is_some() && life.is_none() => {
                    life = Some(false)
                }
                ZoneSelection::ChooseColor { color: value }
                    if self.color.is_some() && color.is_none() && ENTRY_COLORS.contains(&value) =>
                {
                    color = Some(value);
                }
                _ => {
                    return Err(EventError::Invalid(
                        "entry answer does not match an authored rule",
                    ));
                }
            }
        }
        if self.color.is_some() && color.is_none() {
            return Err(EventError::Invalid("entry color is missing"));
        }
        let life_paid = self
            .life
            .as_ref()
            .filter(|_| life == Some(true))
            .map_or(0, |life| life.amount);
        Ok(EntryResult {
            tapped: self.tapped || (self.life.is_some() && life_paid == 0),
            counters: self.counters,
            color,
            life_paid,
        })
    }
}
