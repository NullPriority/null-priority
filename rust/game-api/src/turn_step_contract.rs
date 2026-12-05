//! Generated from the pinned turn-step owner.
//! quorune/turn_step_owner.py SHA-256 fa7702d15eaf33d35452a8f12343f405a7690dd5cdeb3623f679b544fafd9ad6.

pub(super) const TURN_STEPS: &[(&str, &str)] = &[
    ("beginning", "untap"),
    ("beginning", "upkeep"),
    ("beginning", "draw"),
    ("precombat_main", "main"),
    ("combat", "beginning_combat"),
    ("combat", "declare_attackers"),
    ("combat", "declare_blockers"),
    ("combat", "combat_damage"),
    ("combat", "end_combat"),
    ("postcombat_main", "main"),
    ("ending", "end_step"),
    ("ending", "cleanup"),
];

pub(super) const UNTAP: usize = 0;
pub(super) const BEGIN_COMBAT: usize = 4;
pub(super) const END_COMBAT: usize = 8;
pub(super) const POSTCOMBAT_MAIN: usize = 9;
pub(super) const END_STEP: usize = 10;
pub(super) const CLEANUP: usize = 11;
