//! Validate Station threshold grants against the printed activation and modifier.

use super::{AbilityDefinition, CardDefinition, CardType};

pub(crate) fn is_station_activation(ability: &AbilityDefinition) -> bool {
    use np_program_mechanics::artifacts::activation::{
        ActivationAccess, ActivationResult, ActivationTiming, StationCost,
    };
    use np_program_mechanics::artifacts::cost::ObjectCost;
    use np_program_mechanics::artifacts::selected_cost::{PayerAccess, SelectedOperation, SourceRelation};
    use np_program_mechanics::artifacts::{AbilityKind, CostSpec, ObjectPredicate, Operation};
    use np_game_types::object::Zone;

    let AbilityKind::Activated { activation } = &ability.kind else {
        return false;
    };
    let mut base = activation.cost.clone();
    let station = base.station.take();
    if activation.access != ActivationAccess::BattlefieldController
        || activation.timing != ActivationTiming::Sorcery
        || activation.result != ActivationResult::Stack
        || activation.spend_restriction.is_some()
        || !activation.requirements.is_empty()
        || base.reserves_source()
        || base.has_non_mana_payment()
        || base.costs_mana()
        || !ability.targets.is_empty()
        || !ability.target_groups.is_empty()
        || ability.has_mode_shape()
        || ability.instructions != [Operation::Station]
    {
        return false;
    }
    match station {
        Some(StationCost {
            count: 1,
            other_creature: true,
        }) => ability
            .costs
            .as_ref()
            .is_none_or(|cost| cost == &CostSpec::default()),
        None => ability.costs.as_ref().is_some_and(|cost| {
            cost == &(CostSpec {
                objects: cost.objects.clone(),
                ..Default::default()
            }) && matches!(cost.objects.as_slice(), [ObjectCost::Selected { term }]
            if term.operation == SelectedOperation::Tap
                && term.access == PayerAccess::ControlledBattlefield
                && term.source_relation == SourceRelation::Another && term.count == 1
                && term.predicate.as_ref() == Some(&ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature],
                    ..Default::default()
                }))
        }),
        _ => false,
    }
}

/// Match a threshold keyword to its printed row, real self modifier and
/// the immediately preceding, independently represented Station activation.
pub fn station_keyword_members<'a>(
    card: &'a CardDefinition,
    key: &str,
    face: &str,
    line: u32,
    version: u16,
) -> Option<(
    &'a AbilityDefinition,
    u32,
    &'a AbilityDefinition,
    u32,
    &'a np_program_mechanics::artifacts::continuous::StationSymbol,
)> {
    use np_program_mechanics::artifacts::continuous::RecipientBinding;
    use np_program_mechanics::artifacts::{AbilityKind, ObjectPredicate};
    use np_game_types::object::Zone;

    if version != 6
        || face != "front"
        || line == 0
        || card.token
        || card.layout != np_program_mechanics::artifacts::CardLayout::Single
        || card.secondary_face.is_some()
        || !card.has_type(CardType::Artifact)
        || !card.subtypes.iter().any(|name| name == "spacecraft")
        || key != format!("{}:static:front:n{line}", card.id)
        || card.abilities.iter().any(|ability| ability.id == key)
    {
        return None;
    }
    let mut carriers = card
        .abilities
        .iter()
        .flat_map(|owner| {
            let symbols = match &owner.kind {
                AbilityKind::QualifiedContinuous { modifier } => modifier.station_symbols.as_ref(),
                _ => None,
            };
            symbols.into_iter().flat_map(move |symbols| {
                symbols
                    .symbols
                    .iter()
                    .enumerate()
                    .map(move |(index, symbol)| (owner, index, symbol))
            })
        })
        .filter(|(_, _, symbol)| symbol.semantic_keys.iter().any(|part| part == key));
    let (owner, index, symbol) = carriers.next()?;
    if carriers.next().is_some() || symbol.keywords.is_empty() {
        return None;
    }
    let owner_line = line.checked_sub(u32::try_from(index).ok()?)?;
    let activation_line = owner_line.checked_sub(1).filter(|line| *line > 0)?;
    let activation_id = format!("{}:ability:ab{activation_line}", card.id);
    let activation = card
        .abilities
        .iter()
        .find(|ability| ability.id == activation_id)?;
    let AbilityKind::QualifiedContinuous { modifier } = &owner.kind else {
        return None;
    };
    let mut rest = modifier.clone();
    rest.station_symbols = None;
    if owner.id
        != format!(
            "{}:static:front:n{owner_line}:station-symbol-scope",
            card.id
        )
        || !owner.targets.is_empty()
        || !owner.target_groups.is_empty()
        || !owner.instructions.is_empty()
        || owner.costs.is_some()
        || owner.has_mode_shape()
        || !is_station_activation(activation)
        || rest.has_qualifier()
        || !rest.base.modifier.is_empty()
        || !matches!(&rest.base.recipients, RecipientBinding::SourceObject { predicate }
            if predicate == &ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() })
        || modifier.validate(version).is_err()
    {
        return None;
    }
    Some((owner, owner_line, activation, activation_line, symbol))
}
