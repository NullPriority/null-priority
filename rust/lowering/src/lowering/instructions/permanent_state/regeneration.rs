//! Regeneration lowering specs and admission boundary (split from `w8_inst_destroy_regen.rs`).

#![allow(dead_code)]

use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::state::Zone;

use crate::lowering::context::{LoweringError, LoweringResult, exact_str};
use crate::lowering::instructions::zone_moves::destruction_destroy_regen::{
    check_exact_keys, require_schema_v6,
};

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

pub(crate) const REGENERATE_OP: &str = "regenerate";

pub(crate) const CAP_REGEN_SELF: &str = "permanent.regeneration.self_activation";
pub(crate) const CAP_REGEN_FIXED: &str = "permanent.regeneration.fixed_effect";

const REGENERATE_KEYS: &[&str] = &["card", "op"];

// ---------------------------------------------------------------------------
// 1. Regenerate typed specs & validator
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum RegenerateMode {
    ActivatedSelf,
    ActivatedTarget,
    TriggeredSelf,
    TriggeredTarget,
    SpellTarget,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct RegenerateSpec {
    pub(crate) mode: RegenerateMode,
    pub(crate) card_ref: String,
    pub(crate) required_capability: String,
}

pub(crate) fn parse_regenerate_spec(
    map: &Map<String, Value>,
    schema_version: u16,
    event: &str,
    active_zone: &str,
    targets: &[TargetRequirement],
    has_self_cap: bool,
    has_fixed_cap: bool,
) -> LoweringResult<RegenerateSpec> {
    require_schema_v6(schema_version, REGENERATE_OP)?;
    check_exact_keys(map, REGENERATE_KEYS, REGENERATE_OP)?;
    if exact_str(&map["op"], "regenerate.op")? != REGENERATE_OP {
        return Err(LoweringError::native("regenerate.op must be `regenerate`"));
    }
    let card_ref = exact_str(&map["card"], "regenerate.card")?;

    let (mode, required_capability) = match (event, active_zone, card_ref, targets.len()) {
        ("activate", "battlefield", "$source.zone_object", 0) if has_self_cap => {
            (RegenerateMode::ActivatedSelf, CAP_REGEN_SELF)
        }
        ("activate", "battlefield", "$target.0", 1) if has_fixed_cap => {
            (RegenerateMode::ActivatedTarget, CAP_REGEN_FIXED)
        }
        (
            "triggered" | "spell.cast" | "creature.becomes_blocked",
            "battlefield",
            "$source.zone_object",
            0,
        ) if has_self_cap => (RegenerateMode::TriggeredSelf, CAP_REGEN_SELF),
        (
            "triggered" | "spell.cast" | "permanent.turned_face_up",
            "battlefield",
            "$target.0",
            1,
        ) if has_fixed_cap => (RegenerateMode::TriggeredTarget, CAP_REGEN_FIXED),
        ("resolve", "stack", "$target.0", 1) if has_fixed_cap => {
            (RegenerateMode::SpellTarget, CAP_REGEN_FIXED)
        }
        _ => {
            return Err(LoweringError::native(
                "regenerate requires an exact activated, triggered, or spell source/target binding",
            ));
        }
    };

    Ok(RegenerateSpec {
        mode,
        card_ref: card_ref.to_string(),
        required_capability: required_capability.to_string(),
    })
}

/// Matches `is_permanent_target_requirement(requirement, 6)` in
/// `rules-runtime/src/game/effects/admission.rs:2486`.
fn is_permanent_target_requirement(requirement: &TargetRequirement) -> bool {
    matches!(
        requirement,
        TargetRequirement::Creature
            | TargetRequirement::CreatureOrPlaneswalker
            | TargetRequirement::Planeswalker
            | TargetRequirement::Battle
    ) || matches!(
        requirement,
        TargetRequirement::Object { predicate } if predicate.zones == [Zone::Battlefield]
    ) || matches!(
        requirement,
        TargetRequirement::ObjectAlternatives { predicates }
            if !predicates.is_empty()
                && predicates
                    .iter()
                    .all(|predicate| predicate.zones == [Zone::Battlefield])
    )
}

/// Lower a validated [`RegenerateSpec`] only when it matches the exact runtime
/// contract admitted by `rules-runtime/src/game/effects/admission.rs`
/// (lines 1989, 1999, 2425, 2432).
/// On schema >= 6:
/// - `Operation::Regenerate { target: 0 }` admits `ActivatedTarget`,
///   `TriggeredTarget`, and `SpellTarget` (any resolving kind) with a
///   permanent/battlefield `TargetRequirement` at slot 0, including inside
///   multi-instruction lists / `Sequence`.
/// - `Operation::RegenerateSource` admits `ActivatedSelf` with empty targets
///   (including multi-instruction lists / `Sequence`).
/// Fails closed (zero silent drops) for `TriggeredSelf` and for non-battlefield,
/// player, or stack targets.
pub(crate) fn lower_admitted_regenerate(
    spec: &RegenerateSpec,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    match spec.mode {
        RegenerateMode::ActivatedSelf | RegenerateMode::TriggeredSelf => {
            if spec.card_ref == "$source.zone_object" && targets.is_empty() {
                Ok(Operation::RegenerateSource)
            } else {
                Err(LoweringError::native(
                    "Operation::RegenerateSource requires card `$source.zone_object` and empty targets",
                ))
            }
        }
        RegenerateMode::ActivatedTarget
        | RegenerateMode::TriggeredTarget
        | RegenerateMode::SpellTarget => {
            if spec.card_ref == "$target.0"
                && targets.first().is_some_and(is_permanent_target_requirement)
            {
                Ok(Operation::Regenerate { target: 0 })
            } else {
                Err(LoweringError::native(
                    "Operation::Regenerate requires card `$target.0` and a permanent/battlefield `TargetRequirement` at slot 0 (effects/admission.rs)",
                ))
            }
        }
    }
}

// ---------------------------------------------------------------------------
// Focused unit tests (4)
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn regenerate_rejects_below_v6_and_unknown_keys() {
        let valid = json!({"op": "regenerate", "card": "$target.0"});
        let map = valid.as_object().unwrap();
        assert!(
            parse_regenerate_spec(
                map,
                5,
                "resolve",
                "stack",
                &[TargetRequirement::Creature],
                false,
                true
            )
            .is_err()
        );
        let extra = json!({"op": "regenerate", "card": "$target.0", "extra": true});
        assert!(
            parse_regenerate_spec(
                extra.as_object().unwrap(),
                6,
                "resolve",
                "stack",
                &[TargetRequirement::Creature],
                false,
                true,
            )
            .is_err()
        );
    }

    #[test]
    fn regenerate_accepts_spell_and_triggered_self_shapes() {
        let spell = json!({"op": "regenerate", "card": "$target.0"});
        let spec = parse_regenerate_spec(
            spell.as_object().unwrap(),
            6,
            "resolve",
            "stack",
            &[TargetRequirement::Creature],
            true,
            true,
        )
        .unwrap();
        assert_eq!(spec.mode, RegenerateMode::SpellTarget);
        assert_eq!(spec.required_capability, CAP_REGEN_FIXED);

        let triggered_self = json!({"op": "regenerate", "card": "$source.zone_object"});
        let self_spec = parse_regenerate_spec(
            triggered_self.as_object().unwrap(),
            6,
            "triggered",
            "battlefield",
            &[],
            true,
            false,
        )
        .unwrap();
        assert_eq!(self_spec.mode, RegenerateMode::TriggeredSelf);
        assert_eq!(self_spec.required_capability, CAP_REGEN_SELF);
    }

    #[test]
    fn regenerate_accepts_activated_and_triggered_targets_and_rejects_bad_arity() {
        let act_target = json!({"op": "regenerate", "card": "$target.0"});
        let act_spec = parse_regenerate_spec(
            act_target.as_object().unwrap(),
            6,
            "activate",
            "battlefield",
            &[TargetRequirement::Creature],
            false,
            true,
        )
        .unwrap();
        assert_eq!(act_spec.mode, RegenerateMode::ActivatedTarget);
        assert_eq!(act_spec.required_capability, CAP_REGEN_FIXED);

        let trig_target = json!({"op": "regenerate", "card": "$target.0"});
        let trig_spec = parse_regenerate_spec(
            trig_target.as_object().unwrap(),
            6,
            "triggered",
            "battlefield",
            &[TargetRequirement::Creature],
            false,
            true,
        )
        .unwrap();
        assert_eq!(trig_spec.mode, RegenerateMode::TriggeredTarget);

        // Self-regeneration rejects non-empty targets.
        let self_node = json!({"op": "regenerate", "card": "$source.zone_object"});
        assert!(
            parse_regenerate_spec(
                self_node.as_object().unwrap(),
                6,
                "activate",
                "battlefield",
                &[TargetRequirement::Creature],
                true,
                true,
            )
            .is_err()
        );
    }

    #[test]
    fn lower_admitted_regenerate_matches_runtime_admission_boundary() {
        use _np_rules_native::game::artifacts::object_predicate::ObjectPredicate;

        let battlefield_obj = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..ObjectPredicate::default()
            },
        };
        let graveyard_obj = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Graveyard],
                ..ObjectPredicate::default()
            },
        };
        let battlefield_alts = TargetRequirement::ObjectAlternatives {
            predicates: vec![
                ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..ObjectPredicate::default()
                },
                ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..ObjectPredicate::default()
                },
            ],
        };
        let mixed_alts = TargetRequirement::ObjectAlternatives {
            predicates: vec![
                ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..ObjectPredicate::default()
                },
                ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    ..ObjectPredicate::default()
                },
            ],
        };

        let self_node = json!({"op": "regenerate", "card": "$source.zone_object"});
        let self_spec = parse_regenerate_spec(
            self_node.as_object().unwrap(),
            6,
            "activate",
            "battlefield",
            &[],
            true,
            false,
        )
        .unwrap();
        assert_eq!(
            lower_admitted_regenerate(&self_spec, &[]).unwrap(),
            Operation::RegenerateSource
        );

        let target_node = json!({"op": "regenerate", "card": "$target.0"});
        let act_creature = parse_regenerate_spec(
            target_node.as_object().unwrap(),
            6,
            "activate",
            "battlefield",
            &[TargetRequirement::Creature],
            false,
            true,
        )
        .unwrap();
        assert_eq!(
            lower_admitted_regenerate(&act_creature, &[TargetRequirement::Creature]).unwrap(),
            Operation::Regenerate { target: 0 }
        );
        // Permanent/battlefield targets (filtered object, planeswalker, battle,
        // creature-or-planeswalker, battlefield-only alternatives) are admitted on v6.
        for permanent_target in [
            battlefield_obj,
            TargetRequirement::CreatureOrPlaneswalker,
            TargetRequirement::Planeswalker,
            TargetRequirement::Battle,
            battlefield_alts,
        ] {
            assert_eq!(
                lower_admitted_regenerate(&act_creature, &[permanent_target]).unwrap(),
                Operation::Regenerate { target: 0 }
            );
        }
        // Non-battlefield, player, stack, and mixed-zone targets fail closed.
        for rejected_target in [
            TargetRequirement::PermanentOrPlayer,
            TargetRequirement::Player,
            TargetRequirement::AnyTarget,
            TargetRequirement::StackSpell {
                exclude_self: false,
                predicate: None,
            },
            graveyard_obj,
            mixed_alts,
        ] {
            assert!(lower_admitted_regenerate(&act_creature, &[rejected_target]).is_err());
        }
        assert!(lower_admitted_regenerate(&act_creature, &[]).is_err());

        // Triggered self-regeneration lowers to Operation::RegenerateSource on v6.
        let trig_self = parse_regenerate_spec(
            self_node.as_object().unwrap(),
            6,
            "triggered",
            "battlefield",
            &[],
            true,
            false,
        )
        .unwrap();
        assert_eq!(
            lower_admitted_regenerate(&trig_self, &[]).unwrap(),
            Operation::RegenerateSource
        );

        // Triggered and spell targeted regeneration are now admitted on v6.
        let trig_target = parse_regenerate_spec(
            target_node.as_object().unwrap(),
            6,
            "triggered",
            "battlefield",
            &[TargetRequirement::Creature],
            false,
            true,
        )
        .unwrap();
        assert_eq!(
            lower_admitted_regenerate(&trig_target, &[TargetRequirement::Creature]).unwrap(),
            Operation::Regenerate { target: 0 }
        );

        let spell_target = parse_regenerate_spec(
            target_node.as_object().unwrap(),
            6,
            "resolve",
            "stack",
            &[TargetRequirement::Creature],
            false,
            true,
        )
        .unwrap();
        assert_eq!(
            lower_admitted_regenerate(&spell_target, &[TargetRequirement::Creature]).unwrap(),
            Operation::Regenerate { target: 0 }
        );

        // Actual corpus trigger event strings (`Horizon Seed`, `Daru Mender`).
        for event in ["spell.cast", "permanent.turned_face_up"] {
            let trig_ev_spec = parse_regenerate_spec(
                target_node.as_object().unwrap(),
                6,
                event,
                "battlefield",
                &[TargetRequirement::Creature],
                false,
                true,
            )
            .unwrap();
            assert_eq!(trig_ev_spec.mode, RegenerateMode::TriggeredTarget);
            assert_eq!(
                lower_admitted_regenerate(&trig_ev_spec, &[TargetRequirement::Creature]).unwrap(),
                Operation::Regenerate { target: 0 }
            );
        }
    }

}
