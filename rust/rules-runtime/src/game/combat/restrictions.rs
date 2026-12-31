//! Source-bound restrictions evaluated on the actual blocker at declaration.

use crate::game::artifacts::{CardType, ObjectPredicate, PowerBound};
use crate::game::combat::{AttackAssignment, AttackRecipient, AttackedPermanentKind};
use crate::game::layers::{CharacteristicFacts, CharacteristicRead, MatchContext, matches};
use crate::game::state::{ManaPool, SeatId, State, Zone};
use crate::game::wire::{Error, ErrorCode};
use serde::{Deserialize, Serialize};

pub use super::declaration_rules::{
    BlockRejection, basic_landwalk_type, flanking_trigger_count, has_fear, has_flanking,
    has_flying, has_horsemanship, has_intimidate, has_shadow, has_skulk,
};

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct BlockerRestriction {
    pub predicate: ObjectPredicate,
}

impl BlockerRestriction {
    /// Returns whether this source-bound restriction forbids `blocker` from
    /// blocking `attacker`, reusing the shared layer predicate matcher.
    pub fn forbids_blocker(
        &self,
        attacker: &CharacteristicFacts,
        blocker: &CharacteristicFacts,
    ) -> bool {
        matches(
            blocker,
            &self.predicate,
            MatchContext {
                controller: attacker.controller,
                source: Some(attacker.reference),
            },
        )
    }

    pub fn validate(&self, schema_version: u16) -> Result<(), Error> {
        if !matches!(schema_version, 4 | 5 | 6)
            || !matches!(self.predicate.power, Some(PowerBound::AtMost(_)))
            || self.predicate
                != (ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    power: self.predicate.power,
                    ..ObjectPredicate::default()
                })
        {
            return Err(Error::new(
                ErrorCode::InvalidArtifact,
                "Blocker restriction requires a versioned source-bound creature power upper bound",
            ));
        }
        Ok(())
    }
}

/// Which attack recipients a defending player's attack-tax effect protects (CR 508.1h).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AttackTaxScope {
    /// Ghostly Prison / Propaganda / Windborn Muse: taxes only attacks on the player.
    PlayerOnly,
    /// Onakke Oathkeeper: taxes only attacks on planeswalkers controlled by the defending player.
    PlaneswalkerOnly,
    /// Sphere of Safety: taxes attacks on the player or planeswalkers they control.
    PlayerOrPlaneswalker,
    /// Generalized tax also covering battles protected by the defending player.
    PlayerOrPlaneswalkerOrBattle,
}

impl AttackTaxScope {
    pub fn covers_recipient(self, recipient: AttackRecipient, defender: SeatId) -> bool {
        if recipient.defending_player() != defender {
            return false;
        }
        match self {
            Self::PlayerOnly => matches!(recipient, AttackRecipient::Player(_)),
            Self::PlaneswalkerOnly => matches!(
                recipient,
                AttackRecipient::Object(object)
                    if object.permanent.kind == AttackedPermanentKind::Planeswalker
            ),
            Self::PlayerOrPlaneswalker => {
                matches!(recipient, AttackRecipient::Player(_))
                    || matches!(
                        recipient,
                        AttackRecipient::Object(object)
                            if object.permanent.kind == AttackedPermanentKind::Planeswalker
                    )
            }
            Self::PlayerOrPlaneswalkerOrBattle => true,
        }
    }
}

/// One active per-attacker generic-mana tax protecting `defender`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct AttackTaxSource {
    pub defender: SeatId,
    pub scope: AttackTaxScope,
    pub generic_mana_per_attacker: u32,
}

/// Aggregate generic-mana cost owed to declare a set of attackers (CR 508.1h).
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub struct AttackTaxQuote {
    pub generic_mana: u32,
    pub taxed_attackers: usize,
}

/// Ghostly Prison: `{2}` per creature attacking `defender` (players only).
pub const fn ghostly_prison_tax(defender: SeatId) -> AttackTaxSource {
    AttackTaxSource {
        defender,
        scope: AttackTaxScope::PlayerOnly,
        generic_mana_per_attacker: 2,
    }
}

/// Propaganda: `{2}` per creature attacking `defender` (players only).
pub const fn propaganda_tax(defender: SeatId) -> AttackTaxSource {
    AttackTaxSource {
        defender,
        scope: AttackTaxScope::PlayerOnly,
        generic_mana_per_attacker: 2,
    }
}

/// Sphere of Safety: `{X}` per creature attacking `defender` or planeswalkers
/// they control, where `X` is the number of enchantments `defender` controls.
pub const fn sphere_of_safety_tax(defender: SeatId, enchantment_count: u32) -> AttackTaxSource {
    AttackTaxSource {
        defender,
        scope: AttackTaxScope::PlayerOrPlaneswalker,
        generic_mana_per_attacker: enchantment_count,
    }
}

/// Count unphased battlefield enchantments currently controlled by `controller`
/// for dynamic attack taxes such as Sphere of Safety.
pub(crate) fn count_controlled_enchantments(
    read: &CharacteristicRead<'_>,
    controller: SeatId,
) -> Result<u32, Error> {
    let mut count = 0_u32;
    for card in read
        .state()
        .battlefield()
        .filter(|card| card.controller == controller && !card.phased_out)
    {
        if read
            .current(card.reference())?
            .is_some_and(|facts| facts.has_type(CardType::Enchantment))
        {
            count = count.saturating_add(1);
        }
    }
    Ok(count)
}

/// Sum the generic-mana tax owed per attacking creature aimed at `recipient`.
pub fn attack_tax_per_attacker(taxes: &[AttackTaxSource], recipient: AttackRecipient) -> u32 {
    taxes
        .iter()
        .filter(|tax| tax.scope.covers_recipient(recipient, tax.defender))
        .fold(0_u32, |acc, tax| {
            acc.saturating_add(tax.generic_mana_per_attacker)
        })
}

/// Compute total generic mana and taxed-attacker count for a proposed declaration.
pub fn calculate_attack_tax(
    taxes: &[AttackTaxSource],
    assignments: &[AttackAssignment],
) -> AttackTaxQuote {
    let mut quote = AttackTaxQuote::default();
    for assignment in assignments {
        let per_attacker = attack_tax_per_attacker(taxes, assignment.recipient());
        if per_attacker > 0 {
            quote.generic_mana = quote.generic_mana.saturating_add(per_attacker);
            quote.taxed_attackers += 1;
        }
    }
    quote
}

/// Whether `available_mana` is sufficient to pay all attack taxes for `assignments`.
pub fn can_afford_attack_tax(
    taxes: &[AttackTaxSource],
    assignments: &[AttackAssignment],
    available_mana: u32,
) -> bool {
    calculate_attack_tax(taxes, assignments).generic_mana <= available_mana
}

/// Unrestricted mana pool available to pay generic attack taxes (CR 508.1h).
/// Restricted mana lots (such as `CreatureSpellOnly`) cannot pay attack taxes.
pub(crate) fn unrestricted_mana_pool(state: &State, actor: SeatId) -> Result<ManaPool, Error> {
    let pool = state.player(actor)?.mana;
    let restricted = state.restricted_mana_pool(actor)?;
    let mut available = ManaPool::default();
    for color in 0..6 {
        available[color] = pool[color].checked_sub(restricted[color]).ok_or_else(|| {
            Error::new(
                ErrorCode::InvalidState,
                "Restricted mana exceeds the player's mana pool",
            )
        })?;
    }
    Ok(available)
}

/// Total unrestricted mana available for generic attack-tax payments.
pub(crate) fn unrestricted_mana_total(state: &State, actor: SeatId) -> Result<u32, Error> {
    Ok(unrestricted_mana_pool(state, actor)?
        .into_iter()
        .fold(0_u32, |acc, unit| acc.saturating_add(unit)))
}

/// Plan a deterministic generic-mana debit (colorless first, then W/U/B/R/G)
/// strictly from unrestricted mana. Fails if total unrestricted mana is insufficient.
pub(crate) fn plan_generic_mana_debit(
    state: &State,
    actor: SeatId,
    amount: u32,
) -> Result<ManaPool, Error> {
    if amount == 0 {
        return Ok(ManaPool::default());
    }
    let available = unrestricted_mana_pool(state, actor)?;
    let mut remaining = amount;
    let mut debit = ManaPool::default();
    for color in [5, 0, 1, 2, 3, 4] {
        if remaining == 0 {
            break;
        }
        let take = available[color].min(remaining);
        debit[color] = take;
        remaining -= take;
    }
    if remaining > 0 {
        return Err(Error::new(
            ErrorCode::InvalidSelection,
            format!("Insufficient unrestricted mana to pay attack tax of {amount} generic mana"),
        ));
    }
    Ok(debit)
}

/// Whether a global declaration cap limits total attackers or total blockers
/// across the entire proposed combat declaration (not reset per opponent).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum GlobalDeclarationCapKind {
    Attackers,
    Blockers,
}

/// Active global combat declaration quantity cap (CR 508.1d / CR 509.1b),
/// such as Silent Arbiter (`1`) or Caverns of Despair (`2`).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct GlobalDeclarationCap {
    pub kind: GlobalDeclarationCapKind,
    pub maximum: u16,
}

/// Return the tightest (minimum) active cap for `kind`, or `None` if uncapped.
pub fn effective_global_declaration_cap(
    caps: &[GlobalDeclarationCap],
    kind: GlobalDeclarationCapKind,
) -> Option<u16> {
    caps.iter()
        .filter(|cap| cap.kind == kind)
        .map(|cap| cap.maximum)
        .min()
}

/// Validate that a proposed full combat declaration obeys every active global cap
/// for `kind` across all defending players/recipients simultaneously.
pub fn validate_global_declaration_cap(
    caps: &[GlobalDeclarationCap],
    kind: GlobalDeclarationCapKind,
    declared_count: usize,
) -> Result<(), Error> {
    if let Some(maximum) = effective_global_declaration_cap(caps, kind)
        && declared_count > usize::from(maximum)
    {
        let label = match kind {
            GlobalDeclarationCapKind::Attackers => "attacker",
            GlobalDeclarationCapKind::Blockers => "blocker",
        };
        return Err(Error::new(
            ErrorCode::InvalidSelection,
            format!("Global combat cap allows at most {maximum} {label}(s), got {declared_count}"),
        ));
    }
    Ok(())
}

/// Enforce and collect all active attack taxes owed for `assignments`.
/// Never bypasses payment when `quote.generic_mana > 0`.
pub(crate) fn validate_and_pay_attack_tax(
    state: &mut State,
    actor: SeatId,
    taxes: &[AttackTaxSource],
    assignments: &[AttackAssignment],
) -> Result<AttackTaxQuote, Error> {
    let quote = calculate_attack_tax(taxes, assignments);
    if quote.generic_mana == 0 {
        return Ok(quote);
    }
    let debit = plan_generic_mana_debit(state, actor, quote.generic_mana)?;
    state.spend_mana(actor, debit, ManaPool::default())?;
    Ok(quote)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_battlefield_creature_power_upper_bounds_are_admitted() {
        let mut restriction = BlockerRestriction {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                power: Some(PowerBound::AtMost(2)),
                ..ObjectPredicate::default()
            },
        };
        assert!(restriction.validate(4).is_ok());
        assert!(restriction.validate(5).is_ok());
        assert!(restriction.validate(3).is_err());
        restriction.predicate.power = Some(PowerBound::AtMost(3));
        assert!(restriction.validate(4).is_ok());
        restriction.predicate.power = Some(PowerBound::AtLeast(3));
        assert!(restriction.validate(4).is_err());
        restriction.predicate.power = Some(PowerBound::AtMost(3));
        restriction.predicate.subtypes_any.push("bear".into());
        assert!(restriction.validate(4).is_err());
    }

    #[test]
    fn forbids_blocker_evaluates_power_upper_bound_with_attacker_context() {
        use crate::game::state::{ObjectId, ObjectRef, SeatId};

        let facts = |id: u64, power: i32| CharacteristicFacts {
            reference: ObjectRef {
                id: ObjectId(id),
                incarnation: 1,
            },
            zone: Zone::Battlefield,
            controller: SeatId(if id == 1 { 0 } else { 1 }),
            name: format!("Creature {id}"),
            types: vec![CardType::Creature],
            subtypes: Vec::new(),
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            all_creature_types: false,
            colors: Vec::new(),
            mana_value: None,
            power: Some(power),
            toughness: Some(2),
            keywords: Vec::new(),
            protection: Vec::new(),
            hexproof_from: Vec::new(),
            hexproof_from_qualities: Vec::new(),
            toxic_value: 0,
            declaration_rules: Vec::new(),
            band_qualities: Vec::new(),
        };
        let restriction = BlockerRestriction {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                power: Some(PowerBound::AtMost(2)),
                ..ObjectPredicate::default()
            },
        };
        let attacker = facts(1, 3);
        assert!(restriction.forbids_blocker(&attacker, &facts(2, 2)));
        assert!(!restriction.forbids_blocker(&attacker, &facts(3, 3)));
    }

    #[test]
    fn attack_tax_ghostly_prison_propaganda_sphere_and_stacking() {
        use crate::game::combat::{AttackedObject, AttackedPermanent};
        use crate::game::state::{ObjectId, ObjectRef, SeatId};

        let def_b = SeatId(1);
        let def_c = SeatId(2);
        let atk_1 = AttackAssignment {
            attacker: ObjectRef {
                id: ObjectId(1),
                incarnation: 1,
            },
            defender: def_b,
            permanent: None,
        };
        let atk_pw_b = AttackAssignment {
            attacker: ObjectRef {
                id: ObjectId(2),
                incarnation: 1,
            },
            defender: def_b,
            permanent: Some(AttackedPermanent {
                object: ObjectRef {
                    id: ObjectId(10),
                    incarnation: 1,
                },
                kind: AttackedPermanentKind::Planeswalker,
            }),
        };
        let atk_battle_b = AttackAssignment {
            attacker: ObjectRef {
                id: ObjectId(3),
                incarnation: 1,
            },
            defender: def_b,
            permanent: Some(AttackedPermanent {
                object: ObjectRef {
                    id: ObjectId(11),
                    incarnation: 1,
                },
                kind: AttackedPermanentKind::Battle,
            }),
        };
        let atk_c = AttackAssignment {
            attacker: ObjectRef {
                id: ObjectId(4),
                incarnation: 1,
            },
            defender: def_c,
            permanent: None,
        };

        // Ghostly Prison + Propaganda protect only the player, not planeswalkers or battles.
        let player_taxes = [ghostly_prison_tax(def_b), propaganda_tax(def_b)];
        assert_eq!(attack_tax_per_attacker(&player_taxes, AttackRecipient::Player(def_b)), 4);
        assert_eq!(attack_tax_per_attacker(&player_taxes, atk_pw_b.recipient()), 0);
        assert_eq!(attack_tax_per_attacker(&player_taxes, atk_battle_b.recipient()), 0);
        assert_eq!(attack_tax_per_attacker(&player_taxes, AttackRecipient::Player(def_c)), 0);

        let quote = calculate_attack_tax(&player_taxes, &[atk_1, atk_pw_b, atk_battle_b, atk_c]);
        assert_eq!(
            quote,
            AttackTaxQuote {
                generic_mana: 4,
                taxed_attackers: 1,
            }
        );
        assert!(can_afford_attack_tax(&player_taxes, &[atk_1, atk_pw_b], 4));
        assert!(!can_afford_attack_tax(&player_taxes, &[atk_1, atk_pw_b], 3));

        // Sphere of Safety taxes player + planeswalkers they control, not battles,
        // and stacks additively with Ghostly Prison on player attacks.
        let sphere_plus_prison = [ghostly_prison_tax(def_b), sphere_of_safety_tax(def_b, 3)];
        assert_eq!(attack_tax_per_attacker(&sphere_plus_prison, atk_1.recipient()), 5);
        assert_eq!(attack_tax_per_attacker(&sphere_plus_prison, atk_pw_b.recipient()), 3);
        assert_eq!(attack_tax_per_attacker(&sphere_plus_prison, atk_battle_b.recipient()), 0);
        assert_eq!(
            calculate_attack_tax(&sphere_plus_prison, &[atk_1, atk_pw_b, atk_battle_b]),
            AttackTaxQuote {
                generic_mana: 8,
                taxed_attackers: 2,
            }
        );

        // Generalized tax scope also covers battles protected by that defender.
        let all_scope = [AttackTaxSource {
            defender: def_b,
            scope: AttackTaxScope::PlayerOrPlaneswalkerOrBattle,
            generic_mana_per_attacker: 1,
        }];
        let battle_recipient = AttackRecipient::Object(AttackedObject {
            permanent: atk_battle_b.permanent.unwrap(),
            defending_player: def_b,
        });
        assert_eq!(attack_tax_per_attacker(&all_scope, battle_recipient), 1);

        // Zero enchantments on Sphere of Safety imposes no tax.
        assert_eq!(
            calculate_attack_tax(&[sphere_of_safety_tax(def_b, 0)], &[atk_1, atk_pw_b]),
            AttackTaxQuote::default()
        );
    }

    #[test]
    fn attack_tax_planeswalker_only_taxes_only_defenders_planeswalkers() {
        use crate::game::combat::AttackedPermanent;
        use crate::game::state::{ObjectId, ObjectRef, SeatId};

        let def_b = SeatId(1);
        let def_c = SeatId(2);
        let atk_player_b = AttackAssignment {
            attacker: ObjectRef {
                id: ObjectId(1),
                incarnation: 1,
            },
            defender: def_b,
            permanent: None,
        };
        let atk_pw_b = AttackAssignment {
            attacker: ObjectRef {
                id: ObjectId(2),
                incarnation: 1,
            },
            defender: def_b,
            permanent: Some(AttackedPermanent {
                object: ObjectRef {
                    id: ObjectId(10),
                    incarnation: 1,
                },
                kind: AttackedPermanentKind::Planeswalker,
            }),
        };
        let atk_battle_b = AttackAssignment {
            attacker: ObjectRef {
                id: ObjectId(3),
                incarnation: 1,
            },
            defender: def_b,
            permanent: Some(AttackedPermanent {
                object: ObjectRef {
                    id: ObjectId(11),
                    incarnation: 1,
                },
                kind: AttackedPermanentKind::Battle,
            }),
        };
        let atk_pw_c = AttackAssignment {
            attacker: ObjectRef {
                id: ObjectId(4),
                incarnation: 1,
            },
            defender: def_c,
            permanent: Some(AttackedPermanent {
                object: ObjectRef {
                    id: ObjectId(12),
                    incarnation: 1,
                },
                kind: AttackedPermanentKind::Planeswalker,
            }),
        };

        let oathkeeper = [AttackTaxSource {
            defender: def_b,
            scope: AttackTaxScope::PlaneswalkerOnly,
            generic_mana_per_attacker: 1,
        }];
        assert_eq!(attack_tax_per_attacker(&oathkeeper, atk_pw_b.recipient()), 1);
        assert_eq!(attack_tax_per_attacker(&oathkeeper, atk_player_b.recipient()), 0);
        assert_eq!(attack_tax_per_attacker(&oathkeeper, atk_battle_b.recipient()), 0);
        assert_eq!(attack_tax_per_attacker(&oathkeeper, atk_pw_c.recipient()), 0);

        assert_eq!(
            calculate_attack_tax(&oathkeeper, &[atk_player_b, atk_pw_b, atk_battle_b, atk_pw_c]),
            AttackTaxQuote {
                generic_mana: 1,
                taxed_attackers: 1,
            }
        );
        assert!(can_afford_attack_tax(&oathkeeper, &[atk_player_b, atk_pw_b, atk_battle_b], 1));
        assert!(!can_afford_attack_tax(&oathkeeper, &[atk_player_b, atk_pw_b, atk_battle_b], 0));

        // Stacks with Sphere of Safety on planeswalkers only; player gets only Sphere, battle gets 0.
        let stacked = [oathkeeper[0], sphere_of_safety_tax(def_b, 2)];
        assert_eq!(attack_tax_per_attacker(&stacked, atk_player_b.recipient()), 2);
        assert_eq!(attack_tax_per_attacker(&stacked, atk_pw_b.recipient()), 3);
        assert_eq!(attack_tax_per_attacker(&stacked, atk_battle_b.recipient()), 0);
    }

    #[test]
    fn global_declaration_cap_applies_across_entire_combat_not_per_opponent() {
        let silent_arbiter = [
            GlobalDeclarationCap {
                kind: GlobalDeclarationCapKind::Attackers,
                maximum: 1,
            },
            GlobalDeclarationCap {
                kind: GlobalDeclarationCapKind::Blockers,
                maximum: 1,
            },
        ];
        assert_eq!(
            effective_global_declaration_cap(&silent_arbiter, GlobalDeclarationCapKind::Attackers),
            Some(1)
        );
        assert!(
            validate_global_declaration_cap(&silent_arbiter, GlobalDeclarationCapKind::Attackers, 1)
                .is_ok()
        );
        // Two attackers aimed at two different defenders still violate a global cap of 1.
        assert!(
            validate_global_declaration_cap(&silent_arbiter, GlobalDeclarationCapKind::Attackers, 2)
                .is_err()
        );
        assert!(
            validate_global_declaration_cap(&silent_arbiter, GlobalDeclarationCapKind::Blockers, 2)
                .is_err()
        );

        // Multiple caps intersect via the tightest (minimum) bound (Silent Arbiter + Caverns of Despair).
        let stacked = [
            GlobalDeclarationCap {
                kind: GlobalDeclarationCapKind::Attackers,
                maximum: 2,
            },
            silent_arbiter[0],
        ];
        assert_eq!(
            effective_global_declaration_cap(&stacked, GlobalDeclarationCapKind::Attackers),
            Some(1)
        );
        assert!(
            validate_global_declaration_cap(&stacked, GlobalDeclarationCapKind::Attackers, 2).is_err()
        );

        // Removing all sources restores uncapped declarations.
        assert_eq!(
            effective_global_declaration_cap(&[], GlobalDeclarationCapKind::Attackers),
            None
        );
        assert!(
            validate_global_declaration_cap(&[], GlobalDeclarationCapKind::Attackers, 3).is_ok()
        );
    }
}
