//! Schema-v6-gated library search lowering backed by
//! `w8_search_library_ext::parse_search_library_ext`.

use serde_json::{Map, Value};

use _np_rules_native::game::artifacts::action_targets::TargetRequirement;
use _np_rules_native::game::artifacts::instruction::Operation;
use _np_rules_native::game::artifacts::{
    CardType, LibraryCardFilter, LibraryInstruction, LibrarySearchDestination, LibrarySelection,
    TokenDefinition,
};

use crate::lowering::context::{LoweringContext, LoweringResult, card_type_from_name, err};
use crate::lowering::instructions::library_hand::search_search_library_ext::{SearchDestination, SearchLibraryExtSpec, SearchSelectorSpec};

fn map_card_types(names: &[String], label: &str) -> LoweringResult<Vec<CardType>> {
    let mut out = Vec::with_capacity(names.len());
    for name in names {
        let card_type = card_type_from_name(name)
            .ok_or_else(|| err(format!("{label} contains unknown card type `{name}`")))?;
        out.push(card_type);
    }
    Ok(out)
}

/// Schema-v6-gated lowering entrypoint backed by `w8_search_library_ext::parse_search_library_ext`.
///
/// Strictly lossless `Ok(...)` lowering using existing `artifacts/` variants:
/// - `TargetedSiblingLandSearch` with `destination == Battlefield` maps to
///   `Operation::Library { instruction: LibraryInstruction::Selection { selection: LibrarySelection::SearchLibrary { filter, max_count, destination, reveal: false } } }`.
///   `effects/admission.rs` admits `LibrarySelection::SearchLibrary` at `schema_version >= 6`
///   even when sibling effects declare targets, and CR 701.19b permits failing to find on
///   stated-quality hidden-library searches.
///
/// All other `SearchLibraryExtSpec` shapes (and `TargetedSiblingLandSearch` targeting `Hand`
/// without an explicit reveal policy or `Exile` which lacks a `LibrarySearchDestination` variant)
/// fail closed with exact missing-variant diagnostics.
#[allow(dead_code)]
pub(crate) fn lower_search_library_ext_w8(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    _targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    if ctx.schema_version < 6 {
        return Err(err("search_library_ext requires schema_version >= 6"));
    }
    let spec = crate::lowering::instructions::library_hand::search_search_library_ext::parse_search_library_ext(u32::from(ctx.schema_version), map)?;
    match spec {
        SearchLibraryExtSpec::TargetedSiblingLandSearch(s) => {
            if s.count.maximum == 0 {
                return Err(err(
                    "targeted-sibling land search requires count.maximum >= 1 for LibrarySelection::SearchLibrary",
                ));
            }
            let destination = match (s.destination, s.enters_tapped_override) {
                (SearchDestination::Battlefield, true) => {
                    LibrarySearchDestination::BattlefieldTapped
                }
                (SearchDestination::Battlefield, false) => LibrarySearchDestination::Battlefield,
                (SearchDestination::Hand, _) => {
                    return Err(err(
                        "targeted-sibling land search to `hand` lacks an explicit `reveal` flag (CR 701.19b); failing closed",
                    ));
                }
                (SearchDestination::Exile, _) => {
                    return Err(err(
                        "targeted-sibling land search to `exile` has no matching LibrarySearchDestination variant",
                    ));
                }
            };
            let filter = match s.selector {
                SearchSelectorSpec::SupertypesAndTypes(sel) => LibraryCardFilter {
                    supertypes_all: sel.supertypes,
                    types_all: map_card_types(&sel.types, "search.selector.types")?,
                    ..LibraryCardFilter::default()
                },
                SearchSelectorSpec::SubtypesAnyAndTypes(sel) => LibraryCardFilter {
                    subtypes_any: sel.subtypes_any,
                    types_all: map_card_types(&sel.types, "search.selector.types")?,
                    ..LibraryCardFilter::default()
                },
                other => {
                    return Err(err(format!(
                        "targeted-sibling land search selector {other:?} is not admitted on LibraryCardFilter"
                    )));
                }
            };
            Ok(Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary {
                        filter,
                        max_count: s.count.maximum,
                        destination,
                        reveal: false,
                        max_count_expr: None,
                        ordered: false,
                        exile_free_cast_this_turn: false,
                    },
                },
            })
        }
        SearchLibraryExtSpec::PartnerWithEntrySearch(_) => Err(err(
            "partner-with library search (`searching_player: \"$target.0\"`, `selector.names`) requires target-player library-only named search (Operation::SearchNamedLibraryOrGraveyard searches controller library+graveyard)",
        )),
        SearchLibraryExtSpec::TargetedLibraryExile(_) => Err(err(
            "targeted library exile (`library_player: \"$target.0\"`, `destination: \"exile\"`) lacks a matching LibrarySearchDestination/Operation variant",
        )),
        SearchLibraryExtSpec::TargetNameMultizoneExile(_) => Err(err(
            "target-name multizone exile (`name_target: \"$target.0\"`) lacks a matching multizone named-exile Operation variant",
        )),
        SearchLibraryExtSpec::PublicSearchOpponentSplit(_) => Err(err(
            "public library search with opponent split (`public_search_chooser: \"$target.0\"`) lacks a matching Operation variant",
        )),
        SearchLibraryExtSpec::TargetCreatureNameSearch(_) => Err(err(
            "target-creature-name library search (`name_target: \"$target.0\"`) lacks a matching Operation variant",
        )),
        SearchLibraryExtSpec::TargetPlayerBasicLandSearch(_) => Err(err(
            "target-player basic land search (`searching_player: \"$target.0\"`) requires a player-targeted library search variant (LibraryInstruction::SearchTargetControllerBasic binds a permanent's TargetController)",
        )),
        SearchLibraryExtSpec::TargetPairPrivateLibrarySearch(_) => Err(err(
            "paired-player private library search (`targeted_players: \"$targets\"`) lacks a matching Operation variant",
        )),
        SearchLibraryExtSpec::AllPlayerBasicLandSearch(_) => Err(err(
            "all-player basic land search (`all_player_basic_land_search`) lacks a matching Operation variant",
        )),
    }
}


#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    use crate::lowering::input::{AbilityIR, CardProgram, CardRecord};

    fn parse_obj(value: Value) -> Map<String, Value> {
        value.as_object().expect("json object").clone()
    }

    fn make_ability(
        event: &str,
        active_zone: &str,
        coverage: &[&str],
        capabilities: &[&str],
    ) -> AbilityIR {
        serde_json::from_value(json!({
            "ability_id": "ab1",
            "key": "test:ab1",
            "event": event,
            "active_zone": active_zone,
            "coverage": coverage,
            "capability_dependencies": capabilities,
            "effects": []
        }))
        .expect("minimal AbilityIR")
    }

    fn make_record_and_program() -> (CardRecord, CardProgram) {
        let record: CardRecord = serde_json::from_value(json!({
            "oracle_id": "00000000-0000-0000-0000-000000000000",
            "name": "Synthetic Test Card",
            "faces": []
        }))
        .expect("minimal CardRecord");
        let program: CardProgram = serde_json::from_value(json!({
            "faces": [{
                "face_id": "front",
                "name": "Synthetic Test Card",
                "type_line": "Sorcery"
            }],
            "abilities": []
        }))
        .expect("minimal CardProgram");
        (record, program)
    }

    #[test]
    fn wave8m_search_library_ext() {
        let (record, program) = make_record_and_program();
        let ab = make_ability("resolve", "stack", &[], &[]);
        let mut ctx = LoweringContext::new(&record, &program, 6);
        ctx.current_ability = Some(&ab);
        let mut derivs = Vec::new();

        // Strictly lossless: untargeted sibling land search (subtypes_any + battlefield tapped)
        let forest_tapped = parse_obj(json!({
            "op": "search",
            "zone": "library",
            "shuffle_after": true,
            "destination": "battlefield",
            "enters_tapped_override": true,
            "count": {"minimum": 1, "maximum": 1},
            "selector": {"subtypes_any": ["forest"], "types": ["land"]}
        }));
        assert_eq!(
            lower_search_library_ext_w8(&ctx, &forest_tapped, &[], &mut derivs).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary {
                        filter: LibraryCardFilter {
                            subtypes_any: vec!["forest".to_string()],
                            types_all: vec![CardType::Land],
                            ..LibraryCardFilter::default()
                        },
                        max_count: 1,
                        destination: LibrarySearchDestination::BattlefieldTapped,
                        reveal: false,
                        max_count_expr: None,
                        ordered: false,
                        exile_free_cast_this_turn: false,
                    },
                },
            }
        );

        // Strictly lossless: untargeted sibling land search (supertypes + battlefield untapped)
        let basic_untapped = parse_obj(json!({
            "op": "search",
            "zone": "library",
            "shuffle_after": true,
            "destination": "battlefield",
            "enters_tapped_override": false,
            "count": {"minimum": 0, "maximum": 2},
            "selector": {"supertypes": ["basic"], "types": ["land"]}
        }));
        assert_eq!(
            lower_search_library_ext_w8(&ctx, &basic_untapped, &[], &mut derivs).unwrap(),
            Operation::Library {
                instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary {
                        filter: LibraryCardFilter {
                            supertypes_all: vec!["basic".to_string()],
                            types_all: vec![CardType::Land],
                            ..LibraryCardFilter::default()
                        },
                        max_count: 2,
                        destination: LibrarySearchDestination::Battlefield,
                        reveal: false,
                        max_count_expr: None,
                        ordered: false,
                        exile_free_cast_this_turn: false,
                    },
                },
            }
        );

        // Adjacent rejects: hand lacks explicit reveal, exile lacks destination variant, pre-v6
        let to_hand = parse_obj(json!({
            "op": "search",
            "zone": "library",
            "shuffle_after": true,
            "destination": "hand",
            "enters_tapped_override": false,
            "count": {"minimum": 0, "maximum": 1},
            "selector": {"supertypes": ["basic"], "types": ["land"]}
        }));
        assert!(
            lower_search_library_ext_w8(&ctx, &to_hand, &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("reveal")
        );

        let partner = parse_obj(json!({
            "op": "search",
            "zone": "library",
            "shuffle_after": true,
            "destination": "hand",
            "optional": true,
            "searching_player": "$target.0",
            "count": {"minimum": 0, "maximum": 1},
            "selector": {"names": ["Ley Weaver"]}
        }));
        assert!(
            lower_search_library_ext_w8(&ctx, &partner, &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("partner-with")
        );

        let target_player = parse_obj(json!({
            "op": "search",
            "zone": "library",
            "shuffle_after": true,
            "destination": "battlefield",
            "enters_tapped_override": true,
            "reveal": false,
            "schema_version": 21,
            "searching_player": "$target.0",
            "count": {"minimum": 1, "maximum": 1},
            "selector": {"supertypes": ["basic"], "types": ["land"]}
        }));
        assert!(
            lower_search_library_ext_w8(&ctx, &target_player, &[], &mut derivs)
                .unwrap_err()
                .message
                .contains("SearchTargetControllerBasic")
        );

        let mut ctx_v5 = LoweringContext::new(&record, &program, 5);
        ctx_v5.current_ability = Some(&ab);
        assert!(lower_search_library_ext_w8(&ctx_v5, &forest_tapped, &[], &mut derivs).is_err());
    }
}
