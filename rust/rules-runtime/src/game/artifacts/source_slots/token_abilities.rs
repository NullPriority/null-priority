//! Verify a token ability against the exact creating instruction and printed face.

use super::{AbilityDefinition, CardDefinition, CardType};

pub(super) fn exact_opponent_graveyard_choice(
    selection: &super::super::private_selection::ApnapSelection,
) -> bool {
    use super::super::private_selection::{ApnapAction, ApnapSelection, ApnapZone};
    *selection
        == ApnapSelection {
            players: super::super::RecipientRef::AnnouncedTarget { slot: 0 },
            zone: ApnapZone::Graveyard,
            predicate: super::super::ObjectPredicate {
                zones: vec![crate::game::state::Zone::Graveyard],
                ..Default::default()
            },
            count: 1,
            count_expr: None,
            alternative_discard: None,
            minimum: None,
            hidden: false,
            action: ApnapAction::Exile,
        }
}

pub(super) fn exact_sacrifice_mana_child(
    token: &super::super::TokenDefinition,
    child: &AbilityDefinition,
) -> bool {
    let mut expected = super::super::ActivationSpec::from_v1(super::super::ManaColor::Colorless);
    expected.cost.tap_source = false;
    expected.cost.sacrifice_source = true;
    token.card_types == [super::super::CardType::Creature]
        && child.id == format!("{}:mana:0", token.id)
        && child.kind
            == (super::super::AbilityKind::Activated {
                activation: expected,
            })
        && child.has_no_extras()
        && child.target_groups.is_empty()
        && !child.has_mode_shape()
        && token.validate_for_pack(6)
}

pub(super) fn exact_attack_gain_life_child(
    token: &super::super::TokenDefinition,
    child: &AbilityDefinition,
) -> bool {
    use super::super::{AbilityKind, CardType, Operation, TriggerEvent};
    token.card_types == [CardType::Creature]
        && child.id == format!("{}:triggered:0", token.id)
        && child.kind
            == (AbilityKind::Triggered {
                event: TriggerEvent::SelfAttacked,
            })
        && child.instructions == [Operation::GainLife { amount: 1 }]
        && child.targets.is_empty()
        && child.target_groups.is_empty()
        && child.costs.is_none()
        && !child.has_mode_shape()
        && token.validate_for_pack(6)
}

pub(super) fn exact_self_death_damage_child(
    token: &super::super::TokenDefinition,
    child: &AbilityDefinition,
) -> bool {
    use super::super::{
        AbilityKind, CardType, ObjectPredicate, Operation, TargetRequirement, TriggerEvent,
    };
    use crate::game::events::{
        Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming,
    };
    use crate::game::state::Zone;
    let event = TriggerEvent::Subscription(Subscription {
        source: SourceRoster::Battlefield,
        timing: Timing::Zone {
            transition: ZoneTiming::Dies,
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
        intervening: None,
    });
    token.card_types == [CardType::Creature]
        && child.id == format!("{}:triggered:0", token.id)
        && child.kind == (AbilityKind::Triggered { event })
        && child.targets == [TargetRequirement::AnyTarget]
        && child.instructions
            == [Operation::Damage {
                amount: 1,
                target: 0,
            }]
        && child.target_groups.is_empty()
        && child.costs.is_none()
        && !child.has_mode_shape()
        && token.validate_for_pack(6)
}

pub(super) fn room_token_creator_on_own_face(
    card: &CardDefinition,
    creator: &AbilityDefinition,
    face: &str,
) -> bool {
    use super::super::{AbilityKind, Operation, TriggerEvent};
    use crate::game::state::RoomDoor;
    let Some([left, right]) = card.printed_room_faces() else {
        return false;
    };
    creator.targets.is_empty()
        && creator.target_groups.is_empty()
        && creator.costs.is_none()
        && matches!(
            creator.instructions.as_slice(),
            [Operation::CreateToken {
                count: 1..,
                recipient: None,
                tapped: false,
                attacking: false,
                cleanup: None,
                ..
            }]
        )
        && matches!(&creator.kind, AbilityKind::Triggered { event: TriggerEvent::SelfRoomUnlocked { door: Some(door) } }
        if face == match door { RoomDoor::Left => left, RoomDoor::Right => right })
}

pub(super) fn attack_life_token_creator(creator: &AbilityDefinition) -> bool {
    use super::super::{AbilityKind, Operation, TriggerEvent};
    matches!(
        creator.kind,
        AbilityKind::Triggered {
            event: TriggerEvent::SelfEnteredBattlefield
        }
    ) && creator.targets.is_empty()
        && creator.target_groups.is_empty()
        && creator.costs.is_none()
        && matches!(
            creator.instructions.as_slice(),
            [Operation::CreateToken {
                count: 1,
                recipient: None,
                tapped: false,
                attacking: false,
                cleanup: None,
                ..
            }]
        )
}

pub(super) fn accepts_exact_creature_target(target: &super::super::TargetRequirement) -> bool {
    use super::super::{ObjectPredicate, TargetRequirement};
    use crate::game::state::Zone;
    matches!(target, TargetRequirement::Creature)
        || matches!(target, TargetRequirement::Object { predicate } if
        predicate == &ObjectPredicate {
            zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature], ..Default::default()
        } || predicate == &ObjectPredicate {
            zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature], ..Default::default()
        })
}
