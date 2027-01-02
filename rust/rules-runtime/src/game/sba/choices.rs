pub use np_rules_sba_artifacts::sba::choices::{
    CONTINUATION_VERSION, CommanderZoneDecision, SbaChoice, SbaChoiceExt, SbaContinuation,
    SbaSelection, validate_prefix,
};

#[cfg(test)]
use crate::game::state::{ObjectRef, SeatId};
#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::state::ObjectId;

    fn obj(id: u64) -> ObjectRef {
        ObjectRef {
            id: ObjectId(id),
            incarnation: 0,
        }
    }

    #[test]
    fn legend_commander_and_battle_protector_choices_validate_selections() {
        let legend = SbaChoice::Legend {
            controller: SeatId(0),
            candidates: vec![obj(1), obj(2)],
        };
        assert_eq!(legend.actor(), SeatId(0));
        assert!(legend.accepts(&SbaSelection::KeepLegend { object: obj(1) }));
        assert!(legend.accepts(&SbaSelection::KeepLegend { object: obj(2) }));
        assert!(!legend.accepts(&SbaSelection::KeepLegend { object: obj(3) }));
        assert!(!legend.accepts(&SbaSelection::CommanderZone {
            move_to_command: true,
        }));

        let singleton_legend = SbaChoice::Legend {
            controller: SeatId(0),
            candidates: vec![obj(1)],
        };
        assert!(!singleton_legend.accepts(&SbaSelection::KeepLegend { object: obj(1) }));

        let commander = SbaChoice::Commander(CommanderZoneDecision {
            owner: SeatId(1),
            object: obj(4),
        });
        assert_eq!(commander.actor(), SeatId(1));
        assert!(commander.accepts(&SbaSelection::CommanderZone {
            move_to_command: true,
        }));
        assert!(commander.accepts(&SbaSelection::CommanderZone {
            move_to_command: false,
        }));
        assert!(!commander.accepts(&SbaSelection::KeepLegend { object: obj(4) }));

        let protector = SbaChoice::BattleProtector {
            controller: SeatId(0),
            object: obj(5),
            options: vec![SeatId(1), SeatId(2)],
        };
        assert_eq!(protector.actor(), SeatId(0));
        assert!(protector.accepts(&SbaSelection::BattleProtector {
            protector: SeatId(1),
        }));
        assert!(!protector.accepts(&SbaSelection::BattleProtector {
            protector: SeatId(0),
        }));
    }
}
