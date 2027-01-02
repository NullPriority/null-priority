//! Thin forwarding shim for `np_rules_combat::combat::declaration_rules`.

use std::collections::BTreeSet;
use super::runtime_host::RuntimeCombatHost;
use crate::game::layers::CharacteristicFacts;
use crate::game::wire::Error;

pub use np_rules_combat::combat::declaration_rules::{
    BlockPairInput, BlockRejection, DeclarationRestriction,
    bands, blocker_capacity, blocker_count_cap, blocker_count_satisfied,
    flanking_trigger_count, forbids_attacking_source_controller,
    forbids_attacking_source_controller_player_only, has_fear, has_flanking, has_flying,
    has_horsemanship, has_intimidate, has_shadow, has_skulk, hexproof_from_blocks_targeting,
    menace_satisfied, minimum_blockers, must_be_blocked_by_all,
    must_be_blocked_by_all_requirements,
};

pub fn block_evasion_rejection(
    attacker: &CharacteristicFacts,
    blocker: &CharacteristicFacts,
    defender_land_subtypes: &BTreeSet<String>,
) -> Option<BlockRejection> {
    np_rules_combat::combat::declaration_rules::block_evasion_rejection(
        &RuntimeCombatHost,
        attacker,
        blocker,
        defender_land_subtypes,
    )
}

pub fn evaluate_block_pair(input: &BlockPairInput<'_>) -> Result<Option<BlockRejection>, Error> {
    np_rules_combat::combat::declaration_rules::evaluate_block_pair(&RuntimeCombatHost, input)
}

pub fn allows_block_assignment(
    attacker: &CharacteristicFacts,
    blocker: &CharacteristicFacts,
) -> bool {
    np_rules_combat::combat::declaration_rules::allows_block_assignment(
        &RuntimeCombatHost,
        attacker,
        blocker,
    )
}

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::combat::{AttackBand, AttackRecipient, BandQuality, BlockAssignment};
    use crate::game::state::{ObjectRef, SeatId};
    use np_rules_combat::combat::declaration_rules::bands::{
        BandingFacts, damage_assignment_actor, expand_block_edges, validate_bands,
    };
    use std::collections::{BTreeMap, BTreeSet};

    fn object(id: u64) -> ObjectRef {
        crate::game::combat::test_obj(id, 1)
    }
    fn ordinary(ordinary: bool) -> BandingFacts {
        BandingFacts {
            ordinary,
            legendary: false,
            colors: Vec::new(),
            creature_subtypes: Vec::new(),
            keywords: Vec::new(),
            bands_with: Vec::new(),
        }
    }

    #[test]
    fn band_requires_common_aim_and_expands_one_announced_block() {
        let (one, two, blocker) = (object(1), object(2), object(3));
        let aims = BTreeMap::from([
            (one, AttackRecipient::Player(SeatId(1))),
            (two, AttackRecipient::Player(SeatId(1))),
        ]);
        let bands = vec![AttackBand {
            members: vec![one, two],
        }];
        let facts = BTreeMap::from([(one, ordinary(true)), (two, ordinary(false))]);
        assert!(validate_bands(&bands, &aims, &facts).is_ok());
        let expanded = expand_block_edges(
            &[BlockAssignment {
                blocker,
                attacker: two,
            }],
            &bands,
            &BTreeSet::from([one, two]),
        );
        assert_eq!(
            expanded,
            [
                BlockAssignment {
                    blocker,
                    attacker: one
                },
                BlockAssignment {
                    blocker,
                    attacker: two
                },
            ]
        );
        assert!(
            validate_bands(
                &bands,
                &BTreeMap::from([(one, aims[&one]), (two, AttackRecipient::Player(SeatId(2))),]),
                &facts
            )
            .is_err()
        );
    }

    #[test]
    fn bands_with_other_needs_a_second_matching_counterpart_for_damage_control() {
        let (one, two) = (object(1), object(2));
        let special = BandingFacts {
            legendary: true,
            bands_with: vec![BandQuality::Legendary],
            ..ordinary(false)
        };
        let another = BandingFacts {
            legendary: true,
            ..ordinary(false)
        };
        let both = BTreeMap::from([(one, special), (two, another)]);
        assert_eq!(
            damage_assignment_actor(SeatId(0), SeatId(1), [one], &both),
            SeatId(0)
        );
        assert_eq!(
            damage_assignment_actor(SeatId(0), SeatId(1), [one, two], &both),
            SeatId(1)
        );
    }
}
