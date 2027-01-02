//! Thin forwarding shim for `np_rules_combat::combat::rule_modes`.

pub use np_rules_combat::combat::rule_modes::{
    BlockCounterpartFacts, CombatRuleModes, CombatRuleModesExt, CommanderDamageIdentity,
};

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use np_rules_combat::combat::rule_modes::LegacyCombatMarkers;
    use np_rules_state_data::combat::rule_modes::{
        AttackingEntryPublication, QualifiedAttackFacts, UnblockedAttackerPublication,
    };

    #[test]
    fn only_closed_combat_marker_values_form_a_rules_mode() {
        let prior = CombatRuleModes::from_legacy(LegacyCombatMarkers {
            qualified_attacks: Some(2),
            attacking_entry: Some(1),
            unblocked: Some(1),
            ..LegacyCombatMarkers::default()
        })
        .unwrap();
        assert_eq!(prior.commander_damage, CommanderDamageIdentity::OracleCard);
        assert_eq!(
            prior.qualified_attacks,
            QualifiedAttackFacts::FullStatistics
        );
        assert_eq!(
            prior.attacking_entry,
            AttackingEntryPublication::QualifyingSubscriber
        );
        assert_eq!(prior.unblocked, UnblockedAttackerPublication::Legacy);
        assert!(
            CombatRuleModes::from_legacy(LegacyCombatMarkers {
                ninjutsu_bands: Some(2),
                ..LegacyCombatMarkers::default()
            })
            .is_err()
        );
        assert_ne!(CombatRuleModes::current(), CombatRuleModes::established());
    }
}
