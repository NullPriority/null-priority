//! Exact public mana producers that use a live board fact.

use super::{PUBLIC_QUANTITY, SourceMeta, mana_cost_to_json, mana_is_nonzero};
use crate::lowering::context::{LoweringError, LoweringResult};
use crate::lowering::input::AbilityIR;
use _np_rules_native::game::artifacts::activation::{
    BoardManaAmount, ManaColorDomain, ScalarManaAmount,
};
use _np_rules_native::game::artifacts::{ManaColor, ManaCost, ManaOutput};
use serde_json::{Value, json};

pub(super) fn lower_public_board_mana(
    ability: &AbilityIR,
    descriptor: &Value,
    meta: &SourceMeta,
    mana: ManaCost,
) -> LoweringResult<ManaOutput> {
    let (fact, names, selection, raw_colors, domain, rule) = match meta.effect_text.as_str() {
        "Add X mana of any one color, where X is the greatest number of creatures you control that have a creature type in common." => {
            (
                "shared_creature_maximum",
                vec![],
                "choose_one",
                vec!["B", "G", "R", "U", "W"],
                ManaColor::ALL[..5].to_vec(),
                BoardManaAmount::LargestCreatureTypeGroup,
            )
        }
        "Add {G}{G}. If you've completed a dungeon, add six {G} instead." => (
            "completed_dungeon",
            vec![],
            "fixed",
            vec!["G"],
            vec![ManaColor::Green],
            BoardManaAmount::CompletedDungeon,
        ),
        "Add {C}. If you have the initiative, add {C}{C} instead." => (
            "initiative",
            vec![],
            "fixed",
            vec!["C"],
            vec![ManaColor::Colorless],
            BoardManaAmount::HoldsInitiative,
        ),
        "Add {C}. If you control creatures named Mine Worker and Power Plant Worker, add {C}{C}{C} instead." => {
            (
                "named_creatures",
                vec!["mine worker", "power plant worker"],
                "fixed",
                vec!["C"],
                vec![ManaColor::Colorless],
                BoardManaAmount::ControlsNamedCreatures([
                    "mine worker".into(),
                    "power plant worker".into(),
                ]),
            )
        }
        _ => {
            return Err(LoweringError::native(
                "unsupported public board mana clause",
            ));
        }
    };
    let output = json!({
        "kind":"public_quantity_mana", "schema_version":16, "restriction":null,
        "selection":selection, "colors":raw_colors,
        "amount":{"kind":"public_board_mana","fact":fact,"names":names},
    });
    if !ability.has_capability("mana.production.public_board_amount")
        || mana_is_nonzero(mana)
        || meta.cost_text != "{T}"
        || *descriptor != tap_quantity_envelope(meta, mana, output)
    {
        return Err(LoweringError::native(
            "public board mana does not match its exact tap, authority and stock operand",
        ));
    }
    Ok(ManaOutput::Scalar {
        amount: ScalarManaAmount::PublicBoard(rule),
        domain: ManaColorDomain::FixedColors(domain),
        per_unit: 1,
    })
}

pub(super) fn is_four_creature_green_threshold(
    descriptor: &Value,
    meta: &SourceMeta,
    mana: ManaCost,
) -> bool {
    !mana_is_nonzero(mana)
        && meta.cost_text == "{T}"
        && meta.effect_text == "Add {G}. If you control four or more creatures, add {G}{G} instead."
        && *descriptor
            == tap_quantity_envelope(
                meta,
                mana,
                json!({
                    "kind":"public_quantity_mana","schema_version":6,"restriction":null,
                    "selection":"fixed","colors":["G"],
                    "amount":{"kind":"controlled_creature_threshold_mana","minimum_creatures":4},
                }),
            )
}

fn tap_quantity_envelope(meta: &SourceMeta, mana: ManaCost, output: Value) -> Value {
    json!({
        "handler_id":PUBLIC_QUANTITY, "event":"activate","schema_version":1,
        "ability": {
            "costs": {
                "ability_id":meta.ability_id,"line_index":meta.line_index,
                "cost_text":"{T}","oracle_line":meta.oracle_line,"effect_text":meta.effect_text,
                "mana_cost":mana_cost_to_json(mana),"tap_source":true,
                "sacrifice_source":false,"life_payment":0,
                "modes":[{"bundle":{"B":0,"C":0,"G":1,"R":0,"U":0,"W":0}}],
            },
            "output":output,
        },
    })
}

pub(super) fn source_counter_sacrifice_quantity(
    descriptor: &Value,
    meta: &SourceMeta,
    mana: ManaCost,
) -> Option<ManaOutput> {
    use _np_rules_native::game::artifacts::{CounterKind, ObjectPredicate};
    use _np_rules_native::game::artifacts::quantity::{QueryDomain, QueryQuantity, QueryReduction};

    const COST: &str = "{T}, Sacrifice this artifact";
    if mana_is_nonzero(mana) || meta.cost_text != COST {
        return None;
    }
    let (counter, selection, symbols, colors) = match meta.effect_text.as_str() {
        "Add X mana of any one color, where X is the number of stash counters on this artifact." =>
            (CounterKind::Stash, "choose_one", &["B","G","R","U","W"][..], &ManaColor::ALL[..5]),
        "Add X mana of any one color, where X is the number of petal counters on this artifact." =>
            (CounterKind::Petal, "choose_one", &["B","G","R","U","W"][..], &ManaColor::ALL[..5]),
        "Add {C} for each charge counter on this artifact." =>
            (CounterKind::Charge, "fixed", &["C"][..], &[ManaColor::Colorless][..]),
        _ => return None,
    };
    let mut expected = tap_quantity_envelope(
        meta,
        mana,
        json!({
            "kind":"public_quantity_mana","schema_version":1,"restriction":null,
            "selection":selection,"colors":symbols,
            "amount":{"counter_name":counter.name(),"exclude_attached_object":false,"exclude_source":false,
                "query":null,"schema_version":1,"scope":"source_counter"},
        }),
    );
    expected["ability"]["costs"]["cost_text"] = json!(COST);
    expected["ability"]["costs"]["sacrifice_source"] = json!(true);
    (*descriptor == expected).then(|| ManaOutput::Scalar {
        amount: ScalarManaAmount::Quantity { quantity: QueryQuantity {
            domain: QueryDomain::SourceCounter { counter },
            predicate: ObjectPredicate::default(),
            reduction: QueryReduction::Count,
        }},
        domain: ManaColorDomain::FixedColors(colors.to_vec()),
        per_unit: 1,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn board_quantity_and_stock_shapes_require_the_exact_condition_and_cost() {
        let mut meta = SourceMeta {
            ability_id: "ab1".into(),
            line_index: 0,
            oracle_line: "fixture".into(),
            cost_text: "{T}".into(),
            effect_text: "Add {G}{G}. If you've completed a dungeon, add six {G} instead.".into(),
        };
        let mana = ManaCost {
            generic: 0,
            colored: [0; 6],
        };
        let ability = AbilityIR {
            capability_dependencies: vec!["mana.production.public_board_amount".into()],
            ..Default::default()
        };
        let mut wire = tap_quantity_envelope(
            &meta,
            mana,
            json!({
                "kind":"public_quantity_mana","schema_version":16,"restriction":null,
                "selection":"fixed","colors":["G"],
                "amount":{"kind":"public_board_mana","fact":"completed_dungeon","names":[]},
            }),
        );
        assert!(matches!(
            lower_public_board_mana(&ability, &wire, &meta, mana).unwrap(),
            ManaOutput::Scalar {
                amount: ScalarManaAmount::PublicBoard(BoardManaAmount::CompletedDungeon),
                ..
            }
        ));
        wire["ability"]["output"]["amount"]["fact"] = json!("initiative");
        assert!(lower_public_board_mana(&ability, &wire, &meta, mana).is_err());
        meta.effect_text =
            "Add {G}. If you control four or more creatures, add {G}{G} instead.".into();
        let mut threshold = tap_quantity_envelope(
            &meta,
            mana,
            json!({
                "kind":"public_quantity_mana","schema_version":6,"restriction":null,
                "selection":"fixed","colors":["G"],
                "amount":{"kind":"controlled_creature_threshold_mana","minimum_creatures":4},
            }),
        );
        assert!(is_four_creature_green_threshold(&threshold, &meta, mana));
        threshold["ability"]["output"]["amount"]["minimum_creatures"] = json!(3);
        assert!(!is_four_creature_green_threshold(&threshold, &meta, mana));
    }
}
