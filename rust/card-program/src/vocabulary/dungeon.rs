//! Immutable dungeon program contracts.


use crate::artifacts::AbilityKind;
use crate::artifacts::TriggerEvent;
use crate::artifacts::instruction::TombChoiceRoom;
use crate::artifacts::trigger::PlayerRelation;
use crate::event_spec::Cardinality;
use crate::event_spec::SourceRoster;
use crate::event_spec::StepPlayer;
use crate::event_spec::Timing;
use np_game_types::turn::Step;

pub fn tomb_room_reference(room: TombChoiceRoom) -> DungeonRoomRef {
    DungeonRoomRef::new(
        DungeonId::Tomb,
        match room {
            TombChoiceRoom::VeilsOfFear => 1,
            TombChoiceRoom::SandfallCell => 2,
            TombChoiceRoom::Oubliette => 3,
        },
    )
}

pub fn is_opponent_upkeep(kind: &AbilityKind) -> bool {
    matches!(kind, AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) }
    if sub.source == SourceRoster::Battlefield && sub.cardinality == Cardinality::EachMember
        && sub.intervening.is_none() && sub.limit.is_none()
        && matches!(sub.timing, Timing::Step {
            step: Step::Upkeep, player: StepPlayer::Controller(PlayerRelation::Opponent),
            only_first_postcombat_main: false,
        }))
}

pub use np_program_events::dungeon::*;
