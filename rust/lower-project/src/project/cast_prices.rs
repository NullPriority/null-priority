//! Bind additional prices to the printed spell and same-face keyword.

use super::{
    AbilityFinding, CardDefinition, CardType, ProjectionInput, artifacts, front_static_source,
    projection,
};

pub(super) fn ravenous_printed_x_entry(card: &CardDefinition, finding: &AbilityFinding) -> bool {
    use np_card_program::event_spec::{
        Cardinality, InterveningCondition, SourceRoster, SubjectRelation, Timing, ZoneTiming,
    };
    use np_game_types::object::Zone;
    use artifacts::quantity::{AmountExpr, BoundAmountRef};
    use artifacts::{
        AbilityKind, CounterKind, EntryRule, ObjectPredicate, Operation, TriggerEvent,
    };

    let Some(line @ 1..) = finding.line else {
        return false;
    };
    if !card.has_type(CardType::Creature)
        || card.aura_enchant.is_some()
        || finding.ability_id != format!("static:front:n{line}")
        || finding.capabilities
            != [
                "counter.producer.dynamic_self_entry",
                "keyword.ravenous.entry_x_and_draw",
            ]
    {
        return false;
    }
    let linked_draw = format!("{}:trigger:front:n{line}", card.id);
    card.abilities.iter().any(|ability| ability.id == finding.key
        && matches!(&ability.kind, AbilityKind::Entry { rule: EntryRule::DynamicCounters {
            counter: CounterKind::PlusOnePlusOne, amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
            coefficient: 1, offset: 0,
        }}))
        && card.abilities.iter().any(|ability| ability.id == linked_draw
            && ability.targets.is_empty() && ability.target_groups.is_empty()
            && ability.costs.is_none() && !ability.has_mode_shape()
            && ability.instructions == [Operation::Draw { amount: 1 }]
            && matches!(&ability.kind, AbilityKind::Triggered {
                event: TriggerEvent::Subscription(sub),
            } if sub.source == SourceRoster::Battlefield && sub.cardinality == Cardinality::EachMember
                && sub.limit.is_none() && sub.intervening == Some(InterveningCondition::RavenousEntry)
                && matches!(&sub.timing, Timing::Zone { transition: ZoneTiming::Enter, subject: SubjectRelation::Source,
                    predicate, token: None, mana_value_at_most: None, equipped: None,
                } if *predicate == (ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() }))))
}

pub(super) fn verified_keyword_cast_price(
    input: &ProjectionInput,
    version: u16,
) -> Option<(
    String,
    u32,
    projection::KeywordCastPrice,
    artifacts::CostSpec,
)> {
    use artifacts::cost::PaidEntryCopyKeyword;
    use projection::KeywordCastPrice;
    let candidate = |template, replicate| {
        let (front, source, line) = front_static_source(input, template, version)?;
        let ctx = np_lowering::lowering::LoweringContext::new(&input.record, &input.program, version)
            .with_face(front);
        let (keyword, printed, addon, replicate, paid_entry_copy) = if replicate {
            let binding = np_lowering::lowering::costs::verified_replicate_addon(&ctx, source).ok()??;
            (
                KeywordCastPrice::Replicate,
                "Replicate ",
                binding.addon,
                Some(binding.spec),
                None,
            )
        } else {
            let binding = np_lowering::lowering::costs::paid_entry_copy_binding(&ctx, source).ok()??;
            let (keyword, printed) = match binding.spec.keyword {
                PaidEntryCopyKeyword::Offspring => (KeywordCastPrice::Offspring, "Offspring "),
                PaidEntryCopyKeyword::Squad => (KeywordCastPrice::Squad, "Squad "),
                PaidEntryCopyKeyword::SquadWithDiscard => return None,
            };
            (keyword, printed, binding.addon, None, Some(binding.spec))
        };
        let text = if front.oracle_text.is_empty() {
            &input.record.oracle_text
        } else {
            &front.oracle_text
        };
        let raw = text
            .lines()
            .nth(usize::try_from(line - 1).ok()?)?
            .strip_prefix(printed)?
            .split_ascii_whitespace()
            .next()?;
        let (price, complex) = np_lowering::lowering::input::parse_printed_mana_cost(Some(raw)).ok()?;
        if !complex.is_empty() || addon.mana != price {
            return None;
        }
        Some((
            source.key.clone(),
            line,
            keyword,
            artifacts::CostSpec {
                addons: vec![addon],
                replicate,
                paid_entry_copy,
                ..Default::default()
            },
        ))
    };
    match (
        candidate("fixed-mana-replicate-v1", true),
        candidate("paid-entry-copy-cost-v1", false),
    ) {
        (Some(binding), None) | (None, Some(binding)) => Some(binding),
        _ => None,
    }
}

pub(super) fn verified_authored_spell_price(
    input: &ProjectionInput,
    version: u16,
) -> Option<(String, u32, artifacts::CostSpec)> {
    for template in [
        "fixed-mana-per-extra-target-v1",
        "single-fixed-nonmana-kicker-v1",
        "single-fixed-mana-kicker-v1",
        "printed-bargain-declaration-v1",
    ] {
        let Some((front, source, line)) = front_static_source(input, template, version) else {
            continue;
        };
        let ctx = np_lowering::lowering::LoweringContext::new(&input.record, &input.program, version)
            .with_face(front);
        let price = match template {
            "fixed-mana-per-extra-target-v1" => artifacts::CostSpec {
                per_target_mana: Some(
                    np_lowering::lowering::costs::per_target_mana_cost(&ctx, source).ok()??,
                ),
                ..Default::default()
            },
            "single-fixed-nonmana-kicker-v1" => {
                match np_lowering::lowering::costs::selected_kicker(&ctx, source).ok()? {
                    Some(price) => price,
                    None => artifacts::CostSpec {
                        kicker_life: Some(
                            np_lowering::lowering::costs::fixed_life_kicker(&ctx, source).ok()??,
                        ),
                        ..Default::default()
                    },
                }
            }
            "single-fixed-mana-kicker-v1" | "printed-bargain-declaration-v1" => {
                let [handler] = source.handlers.as_slice() else {
                    return None;
                };
                if source.event != "cast.cost"
                    || source.active_zone != "all"
                    || source.requires_arbiter
                    || source.trust_level != "trusted"
                    || !source.effects.is_empty()
                    || !source.modes.is_empty()
                    || source.target_schema.is_some()
                    || source.cost_schema.is_some()
                    || source.event_condition.is_some()
                    || source.trigger_limit.is_some()
                    || source.destination.is_some()
                {
                    return None;
                }
                let index = usize::try_from(line - 1).ok()?;
                let printed = front.oracle_text.lines().nth(index)?;
                if input.record.oracle_text.lines().nth(index) != Some(printed) {
                    return None;
                }
                if template == "single-fixed-mana-kicker-v1" {
                    let descriptor = handler.get("kicker")?.as_object()?;
                    let (line, oracle_line) = np_lowering::lowering::cast_permissions::validate_ab_line(
                        descriptor,
                        "Kicker source",
                    )
                    .ok()?;
                    let cost = descriptor["cost_text"].as_str()?;
                    if source.capability_dependencies != ["casting.kicker.fixed_mana"]
                        || oracle_line != printed
                        || !printed
                            .strip_prefix(&format!("Kicker {cost}"))
                            .is_some_and(|tail| {
                                tail.is_empty()
                                    || tail == "."
                                    || (tail.starts_with(" (") && tail.ends_with(')'))
                            })
                    {
                        return None;
                    }
                    np_lowering::lowering::cast_permissions::verify_front_source_line(
                        &ctx,
                        source,
                        line,
                        oracle_line,
                        "Kicker source",
                    )
                    .ok()?;
                    artifacts::CostSpec {
                        kicker: Some(np_lowering::lowering::costs::ordinary_kicker(&ctx, source).ok()??),
                        ..Default::default()
                    }
                } else {
                    let keyword = printed
                        .split_once(" (")
                        .map_or(printed, |(keyword, _)| keyword);
                    if !matches!(keyword, "Bargain" | "Bargain.")
                        || source.capability_dependencies != ["casting.additional_cost.bargain"]
                    {
                        return None;
                    }
                    let bargain = np_lowering::lowering::costs::bargain_cost_spec(&ctx, source).ok()??;
                    if bargain.instance_id != format!("front:bargain:{line}") {
                        return None;
                    }
                    artifacts::CostSpec {
                        bargain: Some(bargain),
                        ..Default::default()
                    }
                }
            }
            _ => unreachable!("only checked templates occur in this loop"),
        };
        price.validate().ok()?;
        return Some((source.key.clone(), line, price));
    }
    None
}
