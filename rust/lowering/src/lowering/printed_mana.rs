//! Exact physical-face prices, independent of the presence of a resolving IR node.

use super::context::{LoweringError, LoweringResult};
use super::costs;
use super::input::{CardProgram, CardRecord};
use _np_rules_native::game::artifacts::cost::ExtendedManaCost;
use _np_rules_native::game::artifacts::{AbilityDefinition, AbilityKind, CostSpec, ManaCost};

#[derive(Clone, Debug, Eq, PartialEq)]
pub(super) struct PrintedSpecialPrice {
    pub face_id: String,
    pub ordinary: ManaCost,
    pub x_units: u16,
    pub extended: ExtendedManaCost,
}

pub(super) fn face_x_units(version: u16, symbols: &[String]) -> LoweringResult<u16> {
    let x: Vec<_> = symbols.iter().filter(|symbol| symbol.as_str() == "X").cloned().collect();
    costs::permanent_printed_x_units(version, &x)
}

fn contains_special(raw: Option<&str>) -> bool {
    raw.is_some_and(|price| price.contains('/')
        || price.as_bytes().windows(3).any(|symbol| symbol.eq_ignore_ascii_case(b"{S}")))
}

/// Correlate every special price to a unique physical printed face. The compact
/// program may omit its price. A supplied program price must agree exactly.
pub(super) fn verified_physical_special_prices(
    record: &CardRecord,
    program: &CardProgram,
    version: u16,
) -> LoweringResult<Vec<PrintedSpecialPrice>> {
    if version < 6 {
        return Ok(Vec::new());
    }
    let invalid = || LoweringError::native("special mana price differs from its exact physical face");
    let mut prices = Vec::new();
    for face in &program.faces {
        let raw_program = face.mana_cost.as_deref().filter(|raw| !raw.trim().is_empty());
        let raw_printed = if record.faces.is_empty() && program.faces.len() == 1 && face.face_id == "front" {
            record.mana_cost.as_deref()
        } else {
            let mut printed = record.faces.iter().filter(|source| {
                (source.face_id.trim().is_empty() || source.face_id == face.face_id)
                    && !face.name.trim().is_empty() && source.name.trim() == face.name.trim()
            });
            let matched = printed.next();
            if printed.next().is_some() {
                return Err(invalid());
            }
            matched.and_then(|source| source.mana_cost.as_deref())
        };
        if !contains_special(raw_printed) && !contains_special(raw_program) {
            continue;
        }
        if record.oracle_id != program.oracle_id || prices.iter().any(|price: &PrintedSpecialPrice| price.face_id == face.face_id) {
            return Err(invalid());
        }
        let (ordinary, symbols) = costs::parse_printed_mana_cost(raw_printed)?;
        let extended = costs::parse_extended_mana_cost(&symbols)?.ok_or_else(invalid)?;
        if let Some(raw) = raw_program
            && costs::parse_printed_mana_cost(Some(raw))? != (ordinary, symbols.clone())
        {
            return Err(invalid());
        }
        prices.push(PrintedSpecialPrice {
            face_id: face.face_id.clone(),
            ordinary,
            x_units: face_x_units(version, &symbols)?,
            extended,
        });
    }
    Ok(prices)
}

/// Bind to the finalized ordinary spell, including inherited targets and
/// supplementary costs. Alternate programs retain their separate prices.
pub(super) fn retain_face_special_price(
    version: u16,
    symbols: &[String],
    abilities: &mut [AbilityDefinition],
) -> LoweringResult<()> {
    if version < 6 {
        return Ok(());
    }
    let Some(extended) = costs::parse_extended_mana_cost(symbols)? else {
        return Ok(());
    };
    let invalid = || LoweringError::native("printed special mana needs the ordinary spell and its exact price");
    let mut spells = abilities.iter_mut().filter(|ability| ability.kind == AbilityKind::Spell);
    let spell = spells.next().ok_or_else(invalid)?;
    if spells.next().is_some() {
        return Err(invalid());
    }
    let price = spell.costs.get_or_insert_with(CostSpec::default);
    if price.x_units != face_x_units(version, symbols)?
        || price.extended_mana.as_ref().is_some_and(|earlier| earlier != &extended)
    {
        return Err(invalid());
    }
    price.extended_mana = Some(extended);
    price.validate().map_err(|error| LoweringError::native(error.to_string()))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lowering::input::FaceIR;
    use _np_rules_native::game::artifacts::cost::SpecialManaSymbol;
    use _np_rules_native::game::artifacts::ManaColor;

    #[test]
    fn compact_face_prices_preserve_physical_symbols_and_independent_x() {
        let physical = |name: &str, price: &str| FaceIR {
            name: name.into(), mana_cost: Some(price.into()), ..Default::default()
        };
        let program_face = |name: &str| FaceIR { face_id: name.into(), name: name.into(), ..Default::default() };
        let record = CardRecord {
            oracle_id: "price".into(), layout: "split".into(),
            faces: vec![physical("Left", "{X}{G/U}{S}"), physical("Right", "{2/B}{B/P}")],
            ..Default::default()
        };
        let mut program = CardProgram {
            oracle_id: "price".into(), faces: vec![program_face("Right"), program_face("Left")],
            ..Default::default()
        };
        let prices = verified_physical_special_prices(&record, &program, 6).unwrap();
        assert_eq!(prices[0].face_id, "Right");
        assert_eq!(prices[0].x_units, 0);
        assert_eq!(prices[0].extended.symbols.len(), 2);
        assert_eq!(prices[1].face_id, "Left");
        assert_eq!(prices[1].x_units, 1);
        assert_eq!(prices[1].extended.symbols, [
            SpecialManaSymbol::Hybrid { left: ManaColor::Green, right: ManaColor::Blue },
            SpecialManaSymbol::Snow { amount: 1 },
        ]);
        assert_eq!(prices[1].extended.x_count, 0);
        program.faces[1].mana_cost = Some("{X}{2/B}{B/P}".into());
        assert!(verified_physical_special_prices(&record, &program, 6).is_err());
    }
}
