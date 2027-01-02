//! Bind a synthesized native Siege pair back to the ordered printed faces.

use super::ProjectionInput;

#[derive(Clone, Debug, Eq, PartialEq)]
pub(super) struct PrintedSiege {
    pub front: String,
    pub reverse: String,
    pub defense: u32,
}

pub(super) fn printed_source(input: &ProjectionInput, version: u16) -> Option<PrintedSiege> {
    if version != 6 || input.record.layout != "transform"
        || input.program.oracle_id != input.record.oracle_id
        || input.program.faces.len() != 2
    {
        return None;
    }
    let [front, reverse] = input.record.faces.as_slice() else { return None; };
    if front.type_line != "Battle — Siege" || front.name.is_empty() || reverse.name.is_empty()
        || front.name == reverse.name
        || reverse.mana_cost.as_deref().is_some_and(|mana| !mana.trim().is_empty())
    {
        return None;
    }
    let match_printed = |printed: &np_lowering::lowering::input::FaceIR| {
        let mut matches = input.program.faces.iter().filter(|face| face.name == printed.name);
        let face = matches.next()?;
        (matches.next().is_none() && !face.face_id.is_empty()
            && (printed.face_id.is_empty() || printed.face_id == face.face_id)
            && printed.type_line == face.type_line).then_some(face)
    };
    let front_program = match_printed(front)?;
    let reverse_program = match_printed(reverse)?;
    let parse = np_lowering::lowering::battles_vehicles::parse_battle_defense;
    let defense = parse(front.defense.as_deref()?).ok()?;
    if front_program.face_id == reverse_program.face_id
        || front_program.defense.as_deref().is_some_and(|amount| parse(amount).ok() != Some(defense))
        || reverse_program.mana_cost.as_deref().is_some_and(|mana| !mana.trim().is_empty())
    {
        return None;
    }
    Some(PrintedSiege { front: front_program.face_id.clone(), reverse: reverse_program.face_id.clone(), defense })
}
