//! Card-local bindings and assembly for immutable cast-permission descriptors.

pub use np_program_permissions::cast_permissions::*;

mod fixed_alternate;
pub use fixed_alternate::bound_fixed_alternate;

use super::cost::ObjectCost;
use super::object_predicate::ObjectPredicate;
use super::selected_cost::{PayerAccess, SelectedCost, SelectedOperation, SourceRelation};
use super::{AbilityKind, CardDefinition, CardLayout, CardType, ManaColor, ManaCost};
use np_game_types::object::Zone;

pub fn printed_sneak_price(definition: &CardDefinition) -> Option<ManaCost> {
    if definition.layout != CardLayout::Single
        || definition.secondary_face.is_some()
        || definition
            .spell_ability()
            .is_none_or(|spell| spell.costs.is_some())
        || ![CardType::Creature, CardType::Instant, CardType::Sorcery]
            .into_iter()
            .any(|kind| definition.has_type(kind))
    {
        return None;
    }
    let mut terms = definition
        .abilities
        .iter()
        .filter_map(|ability| match &ability.kind {
            AbilityKind::CastPermission {
                permission: CastPermission::Sneak { mana },
            } => Some(*mana),
            _ => None,
        });
    let price = terms.next()?;
    terms.next().is_none().then_some(price)
}

/// CR 702.74a. This is a normal, mandatory self-entry trigger.
pub fn evoke_entry_subscription() -> crate::event_spec::Subscription {
    use crate::event_spec::{
        Cardinality, InterveningCondition, SourceRoster, SubjectRelation, Subscription,
        Timing, ZoneTiming,
    };
    Subscription {
        source: SourceRoster::Battlefield,
        timing: Timing::Zone {
            transition: ZoneTiming::Enter,
            subject: SubjectRelation::Source,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..Default::default()
            },
            token: None,
            mana_value_at_most: None,
            equipped: None,
        },
        cardinality: Cardinality::EachMember,
        limit: None,
        intervening: Some(InterveningCondition::SourceEvoked),
    }
}

/// A legacy permission alone cannot safely authorize a cast without its
/// paired battlefield trigger. The cast method identifies one exact price.
pub fn bound_evoke_permission(
    definition: &super::CardDefinition,
) -> Option<&CastPermission> {
    if definition.secondary_face.is_some() || !definition.has_type(CardType::Creature) {
        return None;
    }
    let mut prices = definition.abilities.iter().filter_map(|ability| match &ability.kind {
        super::AbilityKind::CastPermission { permission }
            if permission.cast_method() == Some(CastMethod::Evoke) => Some((ability, permission)),
        _ => None,
    });
    let (carrier, permission) = prices.next()?;
    let price_supported = match permission {
        CastPermission::Evoke { extended_mana: None, .. } => true,
        CastPermission::EvokeHandExile { mana, exile_hand_color } => {
            mana.generic == 0 && mana.colored == [0; 6] && *exile_hand_color != ManaColor::Colorless
                && definition.spell_ability().is_some_and(|ability| ability.costs.is_none())
        }
        _ => false,
    };
    if !price_supported || prices.next().is_some() {
        return None;
    }
    let trigger_id = format!("{}:evoke-entry", carrier.id);
    let trigger = definition.abilities.iter().find(|ability| ability.id == trigger_id)?;
    let has_exact_trigger = matches!(
        &trigger.kind,
        super::AbilityKind::Triggered { event: super::TriggerEvent::Subscription(subscription) }
            if *subscription == evoke_entry_subscription()
    ) && trigger.targets.is_empty()
        && trigger.target_groups.is_empty()
        && trigger.costs.is_none()
        && !trigger.has_mode_shape()
        && trigger.instructions == [super::Operation::SacrificeSourceByCurrentController];
    has_exact_trigger.then_some(permission)
}

/// One Offering price on the normal front face. Its selected payment is
/// attached to the spell program only for this cast route.
pub fn offering_subtype(definition: &super::CardDefinition) -> Option<&str> {
    if definition.secondary_face.is_some() || !definition.has_type(CardType::Creature)
        || definition.spell_ability().is_none_or(|spell| spell.costs.is_some())
        || definition.mana_cost.is_none()
    {
        return None;
    }
    let mut terms = definition.abilities.iter().filter_map(|ability| match &ability.kind {
        super::AbilityKind::CastPermission {
            permission: CastPermission::Offering { subtype },
        } => Some(subtype.as_str()),
        _ => None,
    });
    let subtype = terms.next()?;
    (terms.next().is_none()
        && crate::vocabulary::CREATURE_SUBTYPES.binary_search(&subtype).is_ok()).then_some(subtype)
}

/// Extension methods for [`CardDefinition`] cast-permission shape checks.
pub trait CastPermissionCardExt {
    fn harmonize_terms(&self) -> Option<(ManaCost, bool)>;
    fn valid_jump_start_source(&self) -> bool;
}

impl CastPermissionCardExt for super::CardDefinition {
    fn harmonize_terms(&self) -> Option<(ManaCost, bool)> {
        if self.layout != super::CardLayout::Single || self.secondary_face.is_some()
            || !(self.has_type(CardType::Instant) || self.has_type(CardType::Sorcery))
        {
            return None;
        }
        let spell = self.spell_ability()?;
        let mut prices = self.abilities.iter().filter_map(|ability| match ability.kind {
            super::AbilityKind::CastPermission { permission: CastPermission::Harmonize { mana, announced_x } }
                => Some((mana, announced_x)),
            _ => None,
        });
        let (mana, announced_x) = prices.next()?;
        let expected = super::cost::CostSpec { x_units: u16::from(u8::from(announced_x)), ..Default::default() };
        let empty = super::cost::CostSpec::default();
        (prices.next().is_none() && spell.costs.as_ref().unwrap_or(&empty) == &expected)
            .then_some((mana, announced_x))
    }

    fn valid_jump_start_source(&self) -> bool {
        self.layout == super::CardLayout::Single
            && self.secondary_face.is_none()
            && self.mana_cost.is_some()
            && (self.has_type(super::CardType::Instant) || self.has_type(super::CardType::Sorcery))
            && self.spell_ability().is_some_and(|spell| spell.costs.is_none())
    }
}

/// Locate the unique printed graveyard permission for this spell.
pub fn graveyard_payment<'a>(
    definition: &'a super::CardDefinition,
    spell: &super::AbilityDefinition,
) -> Option<(Option<ManaCost>, u32, Option<&'a SelectedCost>, bool)> {
    if definition.token || definition.layout != super::CardLayout::Single
        || definition.secondary_face.is_some() || spell.costs.is_some()
        || definition.spell_ability().is_none_or(|printed| printed.id != spell.id)
    {
        return None;
    }
    let mut permissions = definition.abilities.iter().filter_map(|ability| match &ability.kind {
        super::AbilityKind::CastPermission {
            permission: CastPermission::GraveyardPaid { mana, life, selected, creature_surcharge },
        } => Some((*mana, *life, selected.as_ref(), *creature_surcharge)),
        _ => None,
    });
    let payment = permissions.next()?;
    permissions.next().is_none().then_some(payment)
}

/// Use the same method-specific spell costs for the offer, payment and restore.
pub fn priced_spell<'a>(
    definition: &super::CardDefinition,
    ability: &'a super::AbilityDefinition,
    method: CastMethod,
) -> Result<std::borrow::Cow<'a, super::AbilityDefinition>, np_game_types::error::Error> {
    use np_game_types::error::{Error, ErrorCode};
    if method == CastMethod::Bestow {
        let enchant = super::attachment::bestow_enchant(definition)
            .filter(|_| definition.spell_ability().is_some_and(|spell| spell.id == ability.id))
            .ok_or_else(|| Error::new(ErrorCode::InvalidArtifact, "Missing admitted Bestow spell"))?;
        let mut bestowed = ability.clone();
        bestowed.targets.push(enchant.target_requirement());
        return Ok(std::borrow::Cow::Owned(bestowed));
    }
    let invalid = || Error::new(ErrorCode::InvalidState, "Invalid cast payment program");
    if method == CastMethod::AlternativeFixedMana
        && definition.abilities.iter().any(|ability| matches!(ability.kind,
            super::AbilityKind::CastPermission { permission: CastPermission::AlternativeFixedPayment { .. } }))
    {
        let (_, payment) = bound_fixed_alternate(definition, ability).ok_or_else(invalid)?;
        let spec = payment.cost_spec();
        spec.validate()?;
        let mut priced = ability.clone();
        priced.costs = Some(spec);
        return Ok(std::borrow::Cow::Owned(priced));
    }
    let evoke_term = if method == CastMethod::Evoke {
        match bound_evoke_permission(definition).ok_or_else(invalid)? {
            CastPermission::Evoke { .. } => return Ok(std::borrow::Cow::Borrowed(ability)),
            CastPermission::EvokeHandExile { exile_hand_color, .. } => Some(SelectedCost {
                operation: SelectedOperation::Exile,
                access: PayerAccess::OwnHand,
                source_relation: SourceRelation::Another,
                count: 1,
                predicate: Some(ObjectPredicate {
                    zones: vec![Zone::Hand],
                    colors_all: vec![*exile_hand_color],
                    ..Default::default()
                }),
            }),
            _ => return Err(invalid()),
        }
    } else {
        None
    };
    if method == CastMethod::GraveyardPaid {
        let (_, life, selected, _) = graveyard_payment(definition, ability).ok_or_else(invalid)?;
        if life == 0 && selected.is_none() {
            return Ok(std::borrow::Cow::Borrowed(ability));
        }
        let mut spec = super::cost::CostSpec::default();
        if life > 0 {
            spec.objects.push(ObjectCost::LifePayment { amount: life });
        }
        if let Some(term) = selected {
            spec.objects.push(ObjectCost::Selected { term: term.clone() });
        }
        spec.validate()?;
        let mut priced = ability.clone();
        priced.costs = Some(spec);
        return Ok(std::borrow::Cow::Owned(priced));
    }
    if !matches!(
        method,
        CastMethod::WebSlinging | CastMethod::GraveyardDiscard | CastMethod::JumpStart | CastMethod::Evoke | CastMethod::Offering | CastMethod::Sneak
    ) {
        return Ok(std::borrow::Cow::Borrowed(ability));
    }
    let mut payments = definition.abilities.iter().filter_map(|ab| match &ab.kind {
        super::AbilityKind::CastPermission { permission }
            if method == CastMethod::WebSlinging => permission.web_slinging_term().cloned(),
        super::AbilityKind::CastPermission {
            permission: CastPermission::GraveyardDiscard { count },
        } if method == CastMethod::GraveyardDiscard => Some(SelectedCost {
            operation: SelectedOperation::Discard,
            access: PayerAccess::OwnHand,
            source_relation: SourceRelation::Another,
            count: *count,
            predicate: None,
        }),
        super::AbilityKind::CastPermission {
            permission: CastPermission::JumpStart,
        } if method == CastMethod::JumpStart => Some(SelectedCost {
            operation: SelectedOperation::Discard,
            access: PayerAccess::OwnHand,
            source_relation: SourceRelation::Another,
            count: 1,
            predicate: None,
        }),
        _ => None,
    });
    let term = if method == CastMethod::Sneak {
        printed_sneak_price(definition).ok_or_else(invalid)?;
        SelectedCost {
            operation: SelectedOperation::ReturnToOwnerHand,
            access: PayerAccess::ControlledBattlefield,
            source_relation: SourceRelation::Another,
            count: 1,
            predicate: Some(ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![super::CardType::Creature],
                combat_state: Some(super::object_predicate::CombatStateFilter::UnblockedAttacking),
                ..Default::default()
            }),
        }
    } else if method == CastMethod::Offering {
        let subtype = offering_subtype(definition).ok_or_else(invalid)?;
        SelectedCost::sacrifice(1, SourceRelation::Another, Some(ObjectPredicate {
            zones: vec![Zone::Battlefield],
            subtypes_all: vec![subtype.into()],
            ..Default::default()
        }))
    } else {
        evoke_term.or_else(|| payments.next()).ok_or_else(invalid)?
    };
    if payments.next().is_some()
        || definition.secondary_face.is_some()
        || (method == CastMethod::WebSlinging && !definition.has_type(CardType::Creature))
        || (method == CastMethod::JumpStart && !definition.valid_jump_start_source())
        || !matches!(ability.kind, super::AbilityKind::Spell)
        || definition.spell_ability().is_none_or(|spell| spell.id != ability.id)
        || ability.costs.is_some()
    {
        return Err(invalid());
    }
    let spec = super::cost::CostSpec {
        objects: vec![ObjectCost::Selected { term }],
        ..Default::default()
    };
    spec.validate()?;
    let mut priced = ability.clone();
    priced.costs = Some(spec);
    Ok(std::borrow::Cow::Owned(priced))
}
