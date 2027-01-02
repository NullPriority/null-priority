use serde_json::json;

use super::*;
use np_lowering_input::input::{CardProgram, CardRecord, FaceIR};

mod core;
mod modifiers;
mod spell;


fn lower_spell_cost(
    ctx: &LoweringContext<'_>,
    ability: &AbilityIR,
) -> LoweringResult<Option<CostSpec>> {
    super::lower_spell_cost(
        ctx,
        ability,
        &|_, _| unreachable!("lower_targets hook not wired in unit test"),
        &|_, _| unreachable!("alt object cost hook not wired in unit test"),
        &|_, _| unreachable!("conditional flash timing hook not wired in unit test"),
        &|_, _| unreachable!("awaken verify hook not wired in unit test"),
        &|_| false,
        &|_| false,
    )
}

fn mana_json(generic: u16, w: u16, u: u16, b: u16, r: u16, g: u16, c: u16) -> Value {
    json!({
        "GENERIC": generic,
        "W": w,
        "U": u,
        "B": b,
        "R": r,
        "G": g,
        "C": c
    })
}

fn base_record(oracle_id: &str, oracle_text: &str, mana_cost: Option<&str>) -> CardRecord {
    CardRecord {
        oracle_id: oracle_id.to_string(),
        name: "Cost Test".to_string(),
        layout: "normal".to_string(),
        type_line: "Sorcery".to_string(),
        mana_cost: mana_cost.map(str::to_string),
        oracle_text: oracle_text.to_string(),
        ..CardRecord::default()
    }
}

fn base_program(
    oracle_id: &str,
    oracle_text: &str,
    mana_cost: Option<&str>,
    abilities: Vec<AbilityIR>,
) -> CardProgram {
    CardProgram {
        oracle_id: oracle_id.to_string(),
        faces: vec![FaceIR {
            face_id: "front".to_string(),
            name: "Cost Test".to_string(),
            type_line: "Sorcery".to_string(),
            mana_cost: mana_cost.map(str::to_string),
            oracle_text: oracle_text.to_string(),
            ..FaceIR::default()
        }],
        abilities,
        ..CardProgram::default()
    }
}
