//! Closed choices and modes that select a public creature set at resolution.
use super::*;
use _np_rules_native::game::artifacts::object_predicate::{ManaValueFilter, ObjectPredicate};

pub(crate) fn lower_parity_exile(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
    _derivatives: &mut Vec<TokenDefinition>,
) -> LoweringResult<Operation> {
    let wire = serde_json::json!({
        "op":"choose_creature_mana_parity_exile","player":"$controller","schema_version":1
    });
    if ctx.schema_version < 6
        || !targets.is_empty()
        || ctx.has_instruction_children()
        || !ctx.has_capability("spell.resolution.choose_parity_exile_creatures")
        || !ctx.has_capability("permanent.exile.effect")
        || !ctx.current_ability.is_some_and(|ability| {
            ability.event == "resolve"
                && ability.active_zone == "stack"
                && ability.target_schema.is_none()
                && ability.effects.as_slice() == [wire.clone()]
                && ability.modes.is_empty()
        })
        || wire.as_object() != Some(map)
    {
        return Err(err(
            "mana parity exile requires its exact nontargeted resolving choice",
        ));
    }
    Ok(Operation::ChooseOption {
        player: RecipientRef::Controller,
        target: None,
        options: [ManaValueFilter::Odd, ManaValueFilter::Even]
            .into_iter()
            .map(|filter| {
                vec![Operation::MovePublicZoneSet {
                    selection: PublicZoneSelection::Filtered {
                        origin: Zone::Battlefield,
                        destination: Zone::Exile,
                        axis: PublicZoneRelationAxis::Controller,
                        scope: PublicZoneSeatScope::Any,
                        exclude_source: false,
                        battlefield_controller: None,
                        battlefield_tapped: false,
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            types_all: vec![_np_rules_native::game::artifacts::CardType::Creature],
                            mana_value: Some(filter),
                            ..Default::default()
                        },
                    },
                }]
            })
            .collect(),
    })
}

pub(crate) fn lower_power_against_hand(
    ctx: &LoweringContext<'_>,
    map: &Map<String, Value>,
    targets: &[TargetRequirement],
) -> LoweringResult<Operation> {
    let fail = || err("hand-size power exile requires its exact nontargeted spell mode");
    let marker = map
        .get("hand_size_power_exile")
        .and_then(Value::as_object)
        .ok_or_else(fail)?;
    let greater = match marker.get("comparison").and_then(Value::as_str) {
        Some("greater_than") => true,
        Some("less_than") => false,
        _ => return Err(fail()),
    };
    let comparison = if greater { "greater_than" } else { "less_than" };
    let wire = serde_json::json!({
        "op":"move_public_zone_set","source":"$source",
        "hand_size_power_exile":{"comparison":comparison,"schema_version":1},
        "set":{"destination":"exile","exclude_source":false,"origin":"battlefield",
            "query":{"colors_all":[],"colors_any":[],"controller":null,"exclude_ref":null,
                "excluded_types":[],"include_phased_out":false,"keywords_all":[],"known_to_actor":null,
                "owner":null,"subtypes_all":[],"supertypes_all":[],"tapped":null,"token":null,
                "types_all":["creature"],"types_any":[],"zones":["battlefield"]},
            "relation_axis":"controller","schema_version":1,"seat_relation":"any","target_seat":null}
    });
    if ctx.schema_version < 6
        || !targets.is_empty()
        || ctx.has_instruction_children()
        || ctx.current_mode.is_none()
        || wire.as_object() != Some(map)
        || ![
            "choice.modal.fixed_one",
            "zone.change.destination_replacement",
            "zone.move.fixed_public_set",
        ]
        .iter()
        .all(|cap| ctx.has_capability(cap))
        || !ctx
            .current_ability
            .is_some_and(|ability| ability.event == "resolve" && ability.active_zone == "stack")
    {
        return Err(fail());
    }
    Ok(Operation::MovePublicZoneSet {
        selection: PublicZoneSelection::BattlefieldCreaturePowerAgainstHandSize { greater },
    })
}
