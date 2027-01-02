//! Verify a token ability against the exact creating instruction and printed face.

use crate::token::TokenValidateExt;
use super::{AbilityDefinition, CardDefinition, CardType};

pub(crate) fn exact_opponent_graveyard_choice(
    selection: &np_program_mechanics::artifacts::private_selection::ApnapSelection,
) -> bool {
    use np_program_mechanics::artifacts::private_selection::{ApnapAction, ApnapSelection, ApnapZone};
    *selection
        == ApnapSelection {
            players: np_program_mechanics::artifacts::RecipientRef::AnnouncedTarget { slot: 0 },
            zone: ApnapZone::Graveyard,
            predicate: np_program_mechanics::artifacts::ObjectPredicate {
                zones: vec![np_game_types::object::Zone::Graveyard],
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

pub(crate) fn exact_sacrifice_mana_child(
    token: &np_program_mechanics::artifacts::TokenDefinition,
    child: &AbilityDefinition,
) -> bool {
    crate::token::is_sacrifice_for_colorless(
        &token.id, &token.card_types, child,
    ) && token.validate_for_pack(6)
}

pub(crate) fn exact_attack_gain_life_child(
    token: &np_program_mechanics::artifacts::TokenDefinition,
    child: &AbilityDefinition,
) -> bool {
    use crate::token::TokenValidateExt;
use np_program_mechanics::artifacts::{AbilityKind, CardType, Operation, TriggerEvent};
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

pub(crate) fn exact_self_death_damage_child(
    token: &np_program_mechanics::artifacts::TokenDefinition,
    child: &AbilityDefinition,
) -> bool {
    use crate::token::TokenValidateExt;
use np_program_mechanics::artifacts::{
        AbilityKind, CardType, ObjectPredicate, Operation, TargetRequirement, TriggerEvent,
    };
    use np_program_mechanics::event_spec::{
        Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming,
    };
    use np_game_types::object::Zone;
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

pub(crate) fn room_token_creator_on_own_face(
    card: &CardDefinition,
    creator: &AbilityDefinition,
    face: &str,
) -> bool {
    use crate::token::TokenValidateExt;
use np_program_mechanics::artifacts::{AbilityKind, Operation, TriggerEvent};
    use np_game_types::object::RoomDoor;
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

pub(crate) fn attack_life_token_creator(creator: &AbilityDefinition) -> bool {
    use crate::token::TokenValidateExt;
use np_program_mechanics::artifacts::{AbilityKind, Operation, TriggerEvent};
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

pub(crate) fn accepts_exact_creature_target(target: &np_program_mechanics::artifacts::TargetRequirement) -> bool {
    use crate::token::TokenValidateExt;
use np_program_mechanics::artifacts::{ObjectPredicate, TargetRequirement};
    use np_game_types::object::Zone;
    matches!(target, TargetRequirement::Creature)
        || matches!(target, TargetRequirement::Object { predicate } if
        predicate == &ObjectPredicate {
            zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature], ..Default::default()
        } || predicate == &ObjectPredicate {
            zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature], ..Default::default()
        })
}
