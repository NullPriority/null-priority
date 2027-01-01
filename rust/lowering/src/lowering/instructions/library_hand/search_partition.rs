//! Lower a private search that discloses its selected cards for an opponent's choice.

use super::require_ability;
use crate::lowering::context::{LoweringContext, LoweringResult, err, is_spell_source};
use _np_rules_native::game::artifacts::RevealedSearchPartition;
use _np_rules_native::game::artifacts::{LibraryInstruction, Operation, TargetRequirement};
use serde_json::{Map, Value, json};

pub(super) fn lower(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    let descriptor = match map.get("schema_version").and_then(Value::as_u64) {
        Some(31) => (31, 3, 3, RevealedSearchPartition::ThreeChooseOneForHand),
        Some(32) if ctx.has_capability("library.search.distinct_up_to_four_opponent_split") => (
            32,
            0,
            4,
            RevealedSearchPartition::UpToFourDifferentNamesChooseTwoForGraveyard,
        ),
        _ => return Err(err("unsupported public search partition recipe")),
    };
    let (version, min, max, partition) = descriptor;
    let expected = json!({"op":"search","public_search_chooser":"$target.0",
        "schema_version":version,"count":{"minimum":min,"maximum":max},
        "destination":"hand","reveal":true,"selector":{},"shuffle_after":true,"zone":"library",
    });
    let ability = require_ability(ctx)?;
    if ctx.schema_version < 6
        || !is_spell_source(ctx)
        || targets != [TargetRequirement::OpponentPlayer]
        || !ability.modes.is_empty()
        || ctx.current_mode.is_some()
        || ctx.has_instruction_children()
        || expected.as_object() != Some(map)
        || ability.effects != [expected]
        || ![
            "library.search.fixed_counted",
            "library.select.public_piles",
            "target.revalidate_resolution",
            "zone.change.destination_replacement",
        ]
        .iter()
        .all(|capability| ctx.has_capability(capability))
    {
        return Err(err(
            "search and public choice requires the exact revealed opponent partition",
        ));
    }
    Ok(Operation::Library {
        instruction: LibraryInstruction::SearchAndPartition { partition },
    })
}

pub(in crate::lowering::instructions) fn try_lower_optional_pair(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Option<Operation>> {
    let Some([search]) = map
        .get("effects")
        .and_then(Value::as_array)
        .map(Vec::as_slice)
    else {
        return Ok(None);
    };
    if search["destination"] != "revealed_searched_pair" {
        return Ok(None);
    }
    let ability = require_ability(ctx)?;
    // The printed excluded name is attached to this face's authored ability,
    // not to the current characteristics of the permanent resolving it.
    let source_name = ctx
        .face
        .map_or(ctx.record.name.as_str(), |face| face.name.as_str());
    let exact = json!({
        "op":"offer_optional_effect","player":"$controller","effects":[{
            "op":"search","count":{"minimum":2,"maximum":2},
            "destination":"revealed_searched_pair",
            "instruction":"Find exactly two cards with different names, or find none.",
            "optional":true,"reveal":true,"schema_version":77,
            "selector":{"excluded_name":source_name},"shuffle_after":false,"zone":"library"
        }]
    });
    if ctx.schema_version < 6
        || !targets.is_empty()
        || ctx.instruction_child_depth != 0
        || ctx.current_mode.is_some()
        || source_name.is_empty()
        || exact.as_object() != Some(map)
        || ability.effects.as_slice() != std::slice::from_ref(&exact)
        || ability.event != "permanent.enter.self"
        || ability.active_zone != "battlefield"
        || !ability.has_capability("library.search.different_name_pair_opponent_choice")
    {
        return Err(err(
            "public pair search needs the exact optional entry clause and authored excluded name",
        ));
    }
    Ok(Some(Operation::Library {
        instruction: LibraryInstruction::SearchAndPartition {
            partition: RevealedSearchPartition::OptionalTwoOtherNamesChooseOneForHand,
        },
    }))
}
