//! Declared casting price operands. The snapshot supplies all capacity.

use super::grouped_targets::addon_slot;
use super::payment::{Price, invalid_selection, number_range_slot, single_number};
use super::{cast_costs::CastQuote, choice_values, funding};
use crate::game::artifacts::Catalog;
use crate::game::artifacts::cast_permissions::CastMethod;
use crate::game::artifacts::cost::{ConspirePayment, CostSpec, DeclaredAddon};
use crate::game::state::{ObjectRef, Player, State};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection};

pub(super) const X_SLOT: &str = "x";
pub(super) const KICKER_SLOT: &str = "kicker";
pub(super) const ENTWINE_SLOT: &str = "entwine";
pub(super) const CONSPIRE_SLOT: &str = "conspire";
pub(super) const BARGAIN_SLOT: &str = "bargain";
pub(super) const SPLICE_SLOT: &str = "splice";
const BASE: &str = "base";
const PAID: &str = "pay";

pub(super) fn conspire_slot_name(index: usize) -> String {
    if index == 0 {
        CONSPIRE_SLOT.to_owned()
    } else {
        format!("{CONSPIRE_SLOT}_{index}")
    }
}

pub(super) fn is_conspire_slot(id: &str) -> bool {
    id == CONSPIRE_SLOT
        || id
            .strip_prefix("conspire_")
            .and_then(|rest| rest.parse::<usize>().ok())
            .is_some_and(|idx| idx > 0 && conspire_slot_name(idx) == id)
}

#[allow(dead_code)]
pub(super) fn is_bargain_slot(id: &str) -> bool {
    id == BARGAIN_SLOT
}

#[allow(dead_code)]
pub(super) fn is_splice_slot(id: &str) -> bool {
    id == SPLICE_SLOT
}

/// Read ordered distinct hand-card splice sources from `selection`.
///
/// CR 702.47a: each distinct card with splice in hand may be revealed once
/// when announcing an eligible host spell; announcement order is preserved.
#[allow(dead_code)]
pub(super) fn read_splice_sources(selection: &Selection) -> Result<Vec<ObjectRef>, Error> {
    let mut seen = std::collections::BTreeSet::new();
    let mut sources = Vec::new();
    for value in choice_values(selection, SPLICE_SLOT) {
        let ChoiceValue::CostObject { object } = value else {
            return Err(invalid_selection(
                "The selected splice source must be a cost object choice",
            ));
        };
        if !seen.insert(object.id) {
            return Err(invalid_selection(
                "The same card cannot be spliced onto a spell more than once",
            ));
        }
        sources.push(*object);
    }
    Ok(sources)
}

pub(super) fn read_conspire_payments(
    spec: Option<&CostSpec>,
    selection: &Selection,
) -> Result<Vec<ConspirePayment>, Error> {
    let conspire_specs = spec.map_or(&[][..], |cost| cost.conspire.as_slice());
    for input in &selection.choices {
        if is_conspire_slot(&input.slot) {
            let allowed = (0..conspire_specs.len()).any(|idx| conspire_slot_name(idx) == input.slot);
            if !allowed {
                return Err(invalid_selection("The selected conspire slot was not admitted"));
            }
        }
    }
    let mut payments = Vec::new();
    for (idx, conspire) in conspire_specs.iter().enumerate() {
        let values = choice_values(selection, &conspire_slot_name(idx));
        match values {
            [] => {}
            [
                ChoiceValue::CostObject { object: c0 },
                ChoiceValue::CostObject { object: c1 },
            ] => {
                if c0.id == c1.id {
                    return Err(invalid_selection(
                        "Conspire requires two distinct creatures",
                    ));
                }
                payments.push(ConspirePayment {
                    instance_id: conspire.instance_id.clone(),
                    creatures: [*c0, *c1],
                });
            }
            _ => {
                return Err(invalid_selection(
                    "Conspire requires either zero or two cost object choices",
                ));
            }
        }
    }
    Ok(payments)
}

pub(super) fn read_bargain_sacrifice(
    spec: Option<&CostSpec>,
    selection: &Selection,
) -> Result<Option<ObjectRef>, Error> {
    let bargain_allowed = spec.is_some_and(CostSpec::has_bargain);
    match choice_values(selection, BARGAIN_SLOT) {
        [] => Ok(None),
        [ChoiceValue::CostObject { object }] if bargain_allowed => Ok(Some(*object)),
        _ => Err(invalid_selection(
            "The selected bargain sacrifice was not admitted",
        )),
    }
}

/// Reports whether this exact issued cast has an affordable paid Kicker branch.
pub fn offers_paid_kicker(offer: &crate::game::wire::Offer) -> bool {
    matches!(offer.action, crate::game::wire::Action::Cast { .. })
        && offer.choices.iter().any(|slot| {
            slot.id == KICKER_SLOT
                && slot
                    .options
                    .iter()
                    .any(|choice| matches!(choice, ChoiceValue::Option { id } if id == PAID))
        })
}

#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub(super) struct Terms {
    pub announced_x: Option<u32>,
    pub kicker_paid: bool,
    pub entwine_paid: bool,
    pub addon: Option<DeclaredAddon>,
}

impl Terms {
    pub(super) fn read(
        spec: Option<&CostSpec>,
        selection: &Selection,
        complete: bool,
    ) -> Result<Self, Error> {
        let x_allowed = spec.is_some_and(|cost| cost.x_units != 0 || cost.has_announced_x_life());
        let kicker_allowed = spec.is_some_and(|cost| cost.kicker.is_some());
        let entwine_allowed = spec.is_some_and(|cost| cost.entwine.is_some());
        let announced_x = if x_allowed {
            match single_number(selection, X_SLOT, "An admitted exact X is required")? {
                Some(value) => Some(value),
                None if !complete => Some(0),
                None => return Err(invalid_selection("An admitted exact X is required")),
            }
        } else if choice_values(selection, X_SLOT).is_empty() {
            None
        } else {
            return Err(invalid_selection("An admitted exact X is required"));
        };
        let kicker_paid = match choice_values(selection, KICKER_SLOT) {
            [] => false,
            [ChoiceValue::Option { id }] if kicker_allowed && id == BASE => false,
            [ChoiceValue::Option { id }] if kicker_allowed && id == PAID => true,
            _ => return Err(invalid_selection("The selected kicker was not admitted")),
        };
        let entwine_paid = match choice_values(selection, ENTWINE_SLOT) {
            [] => false,
            [ChoiceValue::Option { id }] if entwine_allowed && id == BASE => false,
            [ChoiceValue::Option { id }] if entwine_allowed && id == PAID => true,
            _ => return Err(invalid_selection("The selected entwine was not admitted")),
        };
        let addon = if let Some(cost) = spec {
            if cost.addons.len() > 1 {
                return Err(Error::new(
                    ErrorCode::UnsupportedCapability,
                    "Multiple repeatable addon slots are not admitted",
                ));
            }
            let expected_slot = cost.addons.first().map(|addon| addon.slot);
            for input in &selection.choices {
                if let Some(rest) = input.slot.strip_prefix("addon_") {
                    let allowed = expected_slot
                        .is_some_and(|slot| rest == slot.0.to_string());
                    if !allowed {
                        return Err(invalid_selection(
                            "The selected repeatable price slot was not admitted",
                        ));
                    }
                }
            }
            if let Some(addon) = cost.addons.first() {
                match single_number(
                    selection,
                    &addon_slot(addon.slot),
                    "An exact repeatable price count is required",
                )? {
                    Some(value) => Some(DeclaredAddon {
                        slot: addon.slot,
                        repetitions: value,
                    }),
                    None if !complete => None,
                    None => {
                        return Err(invalid_selection(
                            "An exact repeatable price count is required",
                        ));
                    }
                }
            } else {
                None
            }
        } else {
            if selection
                .choices
                .iter()
                .any(|input| input.slot.starts_with("addon_"))
            {
                return Err(invalid_selection(
                    "The selected repeatable price slot was not admitted",
                ));
            }
            None
        };
        Ok(Self {
            announced_x,
            kicker_paid,
            entwine_paid,
            addon,
        })
    }

    pub(super) fn price(self, quote: &CastQuote<'_>) -> Result<Price, Error> {
        let spec = quote.ability.costs.as_ref();
        let mut price = quote.before_reduction;
        if let Some(cost) = spec {
            if let Some(x) = self.announced_x {
                if cost.x_units != 0 {
                    price = price.add_generic(i64::from(x).saturating_mul(i64::from(cost.x_units)));
                }
            }
            if self.kicker_paid {
                let kicker = cost
                    .kicker
                    .as_ref()
                    .ok_or_else(|| invalid_selection("The selected kicker was not admitted"))?;
                price = price.add_fixed(kicker);
            }
            if self.entwine_paid {
                let entwine = cost
                    .entwine
                    .as_ref()
                    .ok_or_else(|| invalid_selection("The selected entwine was not admitted"))?;
                price = price.add_fixed(&entwine.mana);
            }
            if let Some(addon) = self.addon {
                let approved = cost
                    .addons
                    .iter()
                    .find(|price| price.slot == addon.slot)
                    .ok_or_else(|| {
                        invalid_selection("The selected repeatable price slot was not admitted")
                    })?;
                price = price.add_repetitions(&approved.mana, addon.repetitions);
            }
        } else if self.announced_x.is_some()
            || self.kicker_paid
            || self.entwine_paid
            || self.addon.is_some()
        {
            return Err(invalid_selection(
                "This spell does not admit declared additional price terms",
            ));
        }
        Ok(price.reduce_generic(quote.reduction))
    }

    pub(super) fn checked_price(self, quote: &CastQuote<'_>) -> Result<Price, Error> {
        if quote.path.method != CastMethod::Printed && self.announced_x.is_some_and(|x| x != 0) {
            return Err(invalid_selection(
                "This fixed alternate price requires X to be zero",
            ));
        }
        self.price(quote)
    }

    pub(super) fn checked_discounted_price(
        self,
        quote: &CastQuote<'_>,
        discount: &super::cast_paths::AdditionalCastDiscount,
    ) -> Result<Price, Error> {
        let base = self.checked_price(quote)?;
        if discount.generic_reduction == 0 && discount.colored_reduction == [0; 6] {
            return Ok(base);
        }
        base.apply_discount(discount.generic_reduction, discount.colored_reduction)
    }
}

pub(super) struct OfferedPrice {
    pub declaration: Vec<ChoiceSlot>,
    pub payment: Vec<ChoiceSlot>,
}

pub(super) fn offer(
    state: &State,
    quote: &CastQuote<'_>,
    player: &Player,
    catalog: &Catalog,
    sources: &[funding::FundingGroup],
    addon_ceiling: Option<u32>,
    modifier_generic_capacity: i64,
    entwine_legal: bool,
) -> Result<Option<OfferedPrice>, Error> {
    let for_price =
        |price| super::spell_payment(state, player, catalog, price, quote.spend_scope, sources);
    let base = for_price(quote.price)?;
    let base_generic = i64::try_from(
        quote
            .price
            .advice()
            .1
            .saturating_sub(quote.price.snow().max(0) as u64),
    )
    .unwrap_or(i64::MAX);
    let max_generic_discount = modifier_generic_capacity.max(0).min(base_generic);
    let discounted_window = if max_generic_discount > 0 {
        let discounted_price = quote.price.apply_discount(max_generic_discount, [0; 6])?;
        Some(for_price(discounted_price)?)
    } else {
        None
    };
    let base_payable = base.payable();
    if !base_payable && !discounted_window.as_ref().is_some_and(|w| w.payable()) {
        return Ok(None);
    }
    let mut declaration = Vec::new();
    let mut payment = base.slots()?;
    if let Some(discounted) = discounted_window.as_ref() {
        if discounted.payable() {
            merge_payment_slots(&mut payment, discounted.slots()?);
        }
    }
    let Some(spec) = quote.ability.costs.as_ref() else {
        return Ok(Some(OfferedPrice {
            declaration,
            payment,
        }));
    };
    if spec.x_units > 0 {
        let capacity = (upper_generic_capacity(player, sources, quote.reduction)?
            .max(0)
            / i64::from(spec.x_units))
            .min(i64::from(u32::MAX)) as u32;
        // The closed fixed price has no X-dependent reducers or targets.
        // Compute an optimistic numeric bound, then prove its feasible prefix.
        let high = if quote.path.method == CastMethod::Printed {
            capacity
        } else {
            0
        };
        let low = maximum_affordable(high, |x| {
            let price = Terms {
                announced_x: Some(x),
                kicker_paid: false,
                entwine_paid: false,
                addon: None,
            }
            .price(quote)?;
            Ok(for_price(price)?.payable())
        })?;
        declaration.push(numeric_slot(X_SLOT.into(), low));
        let highest = Terms {
            announced_x: Some(low),
            kicker_paid: false,
            entwine_paid: false,
            addon: None,
        }
        .price(quote)?;
        merge_payment_slots(&mut payment, for_price(highest)?.slots()?);
    } else if spec.has_announced_x_life() {
        let max_payable_life = if quote.path.method == CastMethod::Printed && player.life > 0 {
            let life = u32::try_from(player.life).unwrap_or(0);
            if life > 0
                && crate::game::events::can_pay_life(state, player.id, 1).map_err(Error::from)?
            {
                maximum_affordable(life, |x| {
                    crate::game::events::can_pay_life(state, player.id, x).map_err(Error::from)
                })?
            } else {
                0
            }
        } else {
            0
        };
        declaration.push(numeric_slot(X_SLOT.into(), max_payable_life));
    }
    if spec.kicker.is_some() {
        let paid = Terms {
            announced_x: None,
            kicker_paid: true,
            entwine_paid: false,
            addon: None,
        }
        .price(quote)?;
        let paid = for_price(paid)?;
        if paid.payable() {
            declaration.push(ChoiceSlot {
                id: KICKER_SLOT.into(),
                min: 0,
                max: 1,
                options: [BASE, PAID]
                    .map(|id| ChoiceValue::Option { id: id.into() })
                    .to_vec(),
            });
            merge_payment_slots(&mut payment, paid.slots()?);
        }
    }
    if entwine_legal && spec.entwine.is_some() {
        let paid = Terms {
            announced_x: None,
            kicker_paid: false,
            entwine_paid: true,
            addon: None,
        }
        .price(quote)?;
        let paid = for_price(paid)?;
        if paid.payable() {
            declaration.push(ChoiceSlot {
                id: ENTWINE_SLOT.into(),
                min: 0,
                max: 1,
                options: [BASE, PAID]
                    .map(|id| ChoiceValue::Option { id: id.into() })
                    .to_vec(),
            });
            merge_payment_slots(&mut payment, paid.slots()?);
        }
    }
    if let Some(addon) = spec.addons.first() {
        let limit = addon_bound(
            state,
            quote,
            player,
            catalog,
            sources,
            Terms::default(),
            addon_ceiling,
        )?;
        declaration.push(numeric_slot(addon_slot(addon.slot), limit));
        if limit != 0 {
            let highest = Terms {
                addon: Some(DeclaredAddon {
                    slot: addon.slot,
                    repetitions: limit,
                }),
                ..Terms::default()
            };
            merge_payment_slots(&mut payment, for_price(highest.price(quote)?)?.slots()?);
        }
    }
    Ok(Some(OfferedPrice {
        declaration,
        payment,
    }))
}

fn upper_generic_capacity(
    player: &Player,
    sources: &[funding::FundingGroup],
    reduction: i64,
) -> Result<i64, Error> {
    let groups: Vec<_> = sources.iter().collect();
    let upper = funding::upper_pool(player.mana.map(i64::from), &groups)?;
    Ok(upper
        .into_iter()
        .fold(0i64, |sum, amount| sum.saturating_add(amount))
        .saturating_add(reduction.max(0)))
}

pub(super) fn numeric_slot(id: String, maximum: u32) -> ChoiceSlot {
    number_range_slot(id, 1, 0, maximum, Some(0))
}

/// Exact affordable repeat count with the other accepted price terms fixed.
pub(super) fn addon_bound(
    state: &State,
    quote: &CastQuote<'_>,
    player: &Player,
    catalog: &Catalog,
    sources: &[funding::FundingGroup],
    fixed: Terms,
    target_ceiling: Option<u32>,
) -> Result<u32, Error> {
    let addon = quote
        .ability
        .costs
        .as_ref()
        .and_then(|cost| cost.addons.first())
        .ok_or_else(|| Error::new(ErrorCode::InvalidArtifact, "Missing repeatable price slot"))?;
    let unit = addon
        .mana
        .colored
        .into_iter()
        .fold(i64::from(addon.mana.generic), |sum, amount| {
            sum.saturating_add(i64::from(amount))
        });
    if unit == 0 {
        return Err(Error::new(
            ErrorCode::InvalidArtifact,
            "Repeatable price slot requires a positive mana cost",
        ));
    }
    let capacity = (upper_generic_capacity(player, sources, quote.reduction)?.max(0) / unit)
        .min(i64::from(target_ceiling.unwrap_or(u32::MAX))) as u32;
    maximum_affordable(capacity, |repetitions| {
        let terms = Terms {
            addon: Some(DeclaredAddon {
                slot: addon.slot,
                repetitions,
            }),
            ..fixed
        };
        Ok(super::spell_payment(
            state,
            player,
            catalog,
            terms.checked_price(quote)?,
            quote.spend_scope,
            sources,
        )?
        .payable())
    })
}

fn maximum_affordable(
    mut high: u32,
    mut fits: impl FnMut(u32) -> Result<bool, Error>,
) -> Result<u32, Error> {
    let mut low = 0;
    while low < high {
        let middle = high - (high - low) / 2;
        if fits(middle)? {
            low = middle
        } else {
            high = middle - 1
        }
    }
    Ok(low)
}

pub(super) fn merge_payment_slots(all: &mut Vec<ChoiceSlot>, alternative: Vec<ChoiceSlot>) {
    for slot in alternative {
        let Some(existing) = all.iter_mut().find(|item| item.id == slot.id) else {
            all.push(slot);
            continue;
        };
        for option in slot.options {
            if let ChoiceValue::NumberRange {
                minimum,
                maximum,
                suggested,
            } = option
            {
                if let Some((lower, upper, existing_suggested)) =
                    existing.options.iter_mut().find_map(|item| match item {
                        ChoiceValue::NumberRange {
                            minimum,
                            maximum,
                            suggested,
                        } => Some((minimum, maximum, suggested)),
                        _ => None,
                    })
                {
                    *lower = (*lower).min(minimum);
                    *upper = (*upper).max(maximum);
                    *existing_suggested = existing_suggested
                        .or(suggested)
                        .map(|value| value.clamp(*lower, *upper));
                } else {
                    existing.options.push(ChoiceValue::NumberRange {
                        minimum,
                        maximum,
                        suggested,
                    });
                }
            } else if !existing.options.contains(&option) {
                existing.options.push(option);
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::cost::{CostSlotId, RepeatableAddon};
    use crate::game::artifacts::ManaCost;
    use crate::game::wire::{Action, ChoiceInput, Offer, OfferId};
    use crate::game::state::{ObjectId, ObjectRef};

    #[test]
    fn terms_read_rejects_unadmitted_x_kicker_and_addons() {
        let empty = Selection {
            choices: Vec::new(),
        };
        assert_eq!(Terms::read(None, &empty, true).unwrap(), Terms::default());

        let with_x = Selection {
            choices: vec![ChoiceInput {
                slot: X_SLOT.into(),
                values: vec![ChoiceValue::Number { value: 2 }],
            }],
        };
        assert!(Terms::read(None, &with_x, true).is_err());

        let with_addon = Selection {
            choices: vec![ChoiceInput {
                slot: "addon_0".into(),
                values: vec![ChoiceValue::Number { value: 1 }],
            }],
        };
        assert!(Terms::read(None, &with_addon, true).is_err());

        let x_spec = CostSpec {
            objects: Vec::new(),
            x_units: 1,
            kicker: None,
            addons: Vec::new(),
            payment_modifiers: Vec::new(),
            extended_mana: None,
            ..Default::default()
        };
        assert_eq!(
            Terms::read(Some(&x_spec), &empty, false).unwrap().announced_x,
            Some(0)
        );
        assert!(Terms::read(Some(&x_spec), &empty, true).is_err());

        let addon_spec = CostSpec {
            objects: Vec::new(),
            x_units: 0,
            kicker: None,
            addons: vec![RepeatableAddon {
                slot: CostSlotId(0),
                mana: ManaCost {
                    generic: 1,
                    colored: [0; 6],
                },
            }],
            payment_modifiers: Vec::new(),
            extended_mana: None,
            ..Default::default()
        };
        assert_eq!(
            Terms::read(Some(&addon_spec), &with_addon, true)
                .unwrap()
                .addon,
            Some(DeclaredAddon {
                slot: CostSlotId(0),
                repetitions: 1,
            })
        );
        let wrong_addon = Selection {
            choices: vec![ChoiceInput {
                slot: "addon_1".into(),
                values: vec![ChoiceValue::Number { value: 1 }],
            }],
        };
        assert!(Terms::read(Some(&addon_spec), &wrong_addon, true).is_err());
    }

    #[test]
    fn merge_payment_slots_widens_ranges_and_clamps_suggestions() {
        let mut all = vec![number_range_slot("spend_r".into(), 0, 1, 2, Some(1))];
        let alt = vec![number_range_slot("spend_r".into(), 0, 0, 4, Some(3))];
        merge_payment_slots(&mut all, alt);
        assert_eq!(
            all[0].options,
            vec![ChoiceValue::NumberRange {
                minimum: 0,
                maximum: 4,
                suggested: Some(1),
            }]
        );
    }

    #[test]
    fn offers_paid_kicker_matches_cast_offers_with_pay_option() {
        let source = ObjectRef {
            id: ObjectId(1),
            incarnation: 1,
        };
        let offer = Offer {
            id: OfferId(1),
            action: Action::Cast {
                source,
                ability: "card:spell".into(),
            },
            choices: vec![ChoiceSlot {
                id: KICKER_SLOT.into(),
                min: 0,
                max: 1,
                options: vec![
                    ChoiceValue::Option { id: BASE.into() },
                    ChoiceValue::Option { id: PAID.into() },
                ],
            }],
        };
        assert!(offers_paid_kicker(&offer));
    }

    #[test]
    fn conspire_and_bargain_slot_readers_validate_arity_and_admission() {
        use crate::game::artifacts::cost::{BargainCostSpec, ConspireCostSpec};

        let obj = |id: u64| ObjectRef {
            id: ObjectId(id),
            incarnation: 1,
        };
        let empty = Selection {
            choices: Vec::new(),
        };
        assert!(read_conspire_payments(None, &empty).unwrap().is_empty());
        assert_eq!(read_bargain_sacrifice(None, &empty).unwrap(), None);

        let conspire_spec = CostSpec {
            conspire: vec![
                ConspireCostSpec {
                    instance_id: "front:conspire:1".into(),
                },
                ConspireCostSpec {
                    instance_id: "front:conspire:2".into(),
                },
            ],
            ..Default::default()
        };
        let one_conspire = Selection {
            choices: vec![ChoiceInput {
                slot: CONSPIRE_SLOT.into(),
                values: vec![ChoiceValue::CostObject { object: obj(1) }],
            }],
        };
        assert!(read_conspire_payments(Some(&conspire_spec), &one_conspire).is_err());

        let dup_conspire = Selection {
            choices: vec![ChoiceInput {
                slot: CONSPIRE_SLOT.into(),
                values: vec![
                    ChoiceValue::CostObject { object: obj(1) },
                    ChoiceValue::CostObject { object: obj(1) },
                ],
            }],
        };
        assert!(read_conspire_payments(Some(&conspire_spec), &dup_conspire).is_err());

        let two_conspire = Selection {
            choices: vec![
                ChoiceInput {
                    slot: CONSPIRE_SLOT.into(),
                    values: vec![
                        ChoiceValue::CostObject { object: obj(1) },
                        ChoiceValue::CostObject { object: obj(2) },
                    ],
                },
                ChoiceInput {
                    slot: conspire_slot_name(1),
                    values: vec![
                        ChoiceValue::CostObject { object: obj(3) },
                        ChoiceValue::CostObject { object: obj(4) },
                    ],
                },
            ],
        };
        assert!(read_conspire_payments(None, &two_conspire).is_err());
        let parsed = read_conspire_payments(Some(&conspire_spec), &two_conspire).unwrap();
        assert_eq!(parsed.len(), 2);
        assert_eq!(parsed[0].instance_id, "front:conspire:1");
        assert_eq!(parsed[1].creatures, [obj(3), obj(4)]);

        let bad_slot = Selection {
            choices: vec![ChoiceInput {
                slot: conspire_slot_name(2),
                values: vec![
                    ChoiceValue::CostObject { object: obj(5) },
                    ChoiceValue::CostObject { object: obj(6) },
                ],
            }],
        };
        assert!(read_conspire_payments(Some(&conspire_spec), &bad_slot).is_err());

        let bargain_spec = CostSpec {
            bargain: Some(BargainCostSpec {
                instance_id: "front:bargain:1".into(),
            }),
            ..Default::default()
        };
        let one_bargain = Selection {
            choices: vec![ChoiceInput {
                slot: BARGAIN_SLOT.into(),
                values: vec![ChoiceValue::CostObject { object: obj(9) }],
            }],
        };
        assert!(read_bargain_sacrifice(None, &one_bargain).is_err());
        assert_eq!(
            read_bargain_sacrifice(Some(&bargain_spec), &empty).unwrap(),
            None
        );
        assert_eq!(
            read_bargain_sacrifice(Some(&bargain_spec), &one_bargain).unwrap(),
            Some(obj(9))
        );
        let two_bargain = Selection {
            choices: vec![ChoiceInput {
                slot: BARGAIN_SLOT.into(),
                values: vec![
                    ChoiceValue::CostObject { object: obj(9) },
                    ChoiceValue::CostObject { object: obj(10) },
                ],
            }],
        };
        assert!(read_bargain_sacrifice(Some(&bargain_spec), &two_bargain).is_err());
    }

    #[test]
    fn splice_slot_reader_preserves_order_and_rejects_duplicates() {
        let obj = |id: u64, incarnation: u32| ObjectRef {
            id: ObjectId(id),
            incarnation,
        };
        let empty = Selection {
            choices: Vec::new(),
        };
        assert!(read_splice_sources(&empty).unwrap().is_empty());
        assert!(is_splice_slot(SPLICE_SLOT));
        assert!(!is_splice_slot(BARGAIN_SLOT));

        let ordered = Selection {
            choices: vec![ChoiceInput {
                slot: SPLICE_SLOT.into(),
                values: vec![
                    ChoiceValue::CostObject { object: obj(11, 1) },
                    ChoiceValue::CostObject { object: obj(7, 2) },
                ],
            }],
        };
        assert_eq!(
            read_splice_sources(&ordered).unwrap(),
            vec![obj(11, 1), obj(7, 2)]
        );

        let duplicate_id = Selection {
            choices: vec![ChoiceInput {
                slot: SPLICE_SLOT.into(),
                values: vec![
                    ChoiceValue::CostObject { object: obj(11, 1) },
                    ChoiceValue::CostObject { object: obj(11, 2) },
                ],
            }],
        };
        assert!(read_splice_sources(&duplicate_id).is_err());

        let wrong_variant = Selection {
            choices: vec![ChoiceInput {
                slot: SPLICE_SLOT.into(),
                values: vec![ChoiceValue::Option { id: PAID.into() }],
            }],
        };
        assert!(read_splice_sources(&wrong_variant).is_err());
    }
}
