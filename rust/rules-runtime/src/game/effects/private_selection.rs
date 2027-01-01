//! Scope an ordinary authored private choice without mutating game state.

mod arrival_hand;
pub mod hand_inspection;
mod keep_permanent_types;
mod shared_entry_return;
pub mod target_library_inspection;
use keep_permanent_types::KeepPlan;
use super::{effect_error, invalid_state, path};
use crate::game::artifacts::instruction_path::InstructionPath;
use crate::game::artifacts::library::{
    LibraryInstruction, LibrarySelectionMax, RemainderOrder, VariableSelectedDestination,
    VariableSelectionPolicy,
};
use crate::game::artifacts::private_selection::{
    AlternativeDiscardSpec, ApnapAction, ApnapSelection, ApnapZone, HandSelection, LandPlacement,
    LandSearch,
    LandSelector, LibraryCardFilter, LibraryRestDestination, LibrarySearchDestination, LibrarySearchRule,
    LibrarySelection,
};
use crate::game::artifacts::quantity::AmountExpr;
use crate::game::artifacts::{
    CardDefinition, CardType, Catalog, ManaColor, ObjectPredicate, Operation, RecipientRef,
};
use crate::game::scheduler::{StackEntry, replies};
use crate::game::state::{
    ObjectRef, PrivateDomain, PrivateZoneScope, SeatId, StackId, State, Zone,
};
use crate::game::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub(crate) enum PrivateOperand {
    Library(LibrarySelection),
    Hand(HandSelection),
    SearchPartition(super::search_partition::Presentation),
    SearchDepartedName,
    VariableSelection {
        look_count: AmountExpr,
        minimum: u16,
        maximum: LibrarySelectionMax,
        predicate_groups: Vec<Vec<ObjectPredicate>>,
        selection_policy: VariableSelectionPolicy,
        selected_destination: VariableSelectedDestination,
        entry_tapped: bool,
        public_reveal: bool,
        selected_reveal: bool,
        remainder_destination: LibraryRestDestination,
        remainder_order: RemainderOrder,
    },
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct PrivateChoice {
    stack: StackId,
    path: InstructionPath,
    operand: PrivateOperand,
    domain: PrivateDomain,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    resolved_max_count: Option<u16>,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum Placement {
    Hand,
    Battlefield,
    BattlefieldTapped,
    BattlefieldWithLandCounters,
    GraveyardAsDiscard,
    Graveyard,
    Exile,
    LibraryTop,
    LibraryBottom,
    LibraryThird,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct ChosenMove {
    pub object: ObjectRef,
    pub placement: Placement,
    pub reveal: bool,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub(crate) enum AcceptedPrivateChoice {
    OrderedTop(Vec<ObjectRef>),
    SelectTop {
        chosen: Option<ChosenMove>,
        put_bottom: Vec<ObjectRef>,
    },
    SelectTopAndRest {
        chosen: Vec<ChosenMove>,
        keep_top: Vec<ObjectRef>,
        put_bottom: Vec<ObjectRef>,
        put_graveyard: Vec<ChosenMove>,
    },
    Search(Vec<ChosenMove>),
    Hand(Vec<ChosenMove>),
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct ChoiceBounds {
    pub minimum: usize,
    pub maximum: usize,
    pub ordered: bool,
}

fn is_executable_library_selection(selection: &LibrarySelection) -> bool {
    selection.validate().is_ok()
        && (selection.is_closed()
            || matches!(
                selection,
                LibrarySelection::OrderTopByPaidX
                    | LibrarySelection::TopToHandAndRest { .. }
                    | LibrarySelection::TopFilteredToHandAndRest { .. }
                    | LibrarySelection::TopAllMatchingToHandAndRest { .. }
                    | LibrarySelection::TopOptionalSlotsToHandAndRest { .. }
                    | LibrarySelection::TopToHandAndTop { .. }
                    | LibrarySelection::TopLandTapped | LibrarySelection::TopLand
                    | LibrarySelection::TopLandTappedOtherwiseHand | LibrarySelection::TopLandTappedOrBottom
                    | LibrarySelection::RevealTopCreatureToHandOtherwiseMayGraveyard
                    | LibrarySelection::TopOptionalGraveyard { .. }
                    | LibrarySelection::SearchLibrary { .. }
                    | LibrarySelection::SearchTargetedLibrary { .. }
                    | LibrarySelection::SearchLand {
                        search: LandSearch {
                            placement: LandPlacement::HandRevealed,
                            ..
                        },
                    }
            ))
}

fn is_executable_hand_selection(selection: HandSelection) -> bool {
    selection.validate().is_ok()
        && (selection.is_closed()
            || matches!(
                selection,
                HandSelection::DiscardAll | HandSelection::PutCardToLibraryTop { .. }
            ))
}

impl PrivateOperand {
    fn of(operation: &Operation) -> Option<Self> {
        match operation {
            Operation::Library { instruction: instruction @
                LibraryInstruction::RevealedLegendaryWindowWithGraveyardTreasure { look_count, .. } }
                if instruction.clone().validate().is_ok() =>
                Some(Self::VariableSelection {
                    look_count: AmountExpr::Fixed(i32::from(*look_count)), minimum: 0,
                    maximum: LibrarySelectionMax::Fixed(*look_count),
                    predicate_groups: vec![vec![ObjectPredicate {
                        zones: vec![Zone::Library], supertypes_all: vec!["legendary".into()], ..Default::default()
                    }]],
                    selection_policy: VariableSelectionPolicy::UpToMatching,
                    selected_destination: VariableSelectedDestination::Hand, entry_tapped: false,
                    public_reveal: true, selected_reveal: false,
                    remainder_destination: LibraryRestDestination::Graveyard, remainder_order: RemainderOrder::ControllerChosen,
                }),
            Operation::Library { instruction: LibraryInstruction::LookCreatureToHandOrDraw } =>
                Some(Self::VariableSelection {
                    look_count: AmountExpr::Fixed(5), minimum:0, maximum:LibrarySelectionMax::Fixed(1),
                    predicate_groups:vec![vec![ObjectPredicate {
                        zones:vec![Zone::Library], types_all:vec![CardType::Creature], ..Default::default()
                    }]],
                    selection_policy:VariableSelectionPolicy::UpToMatching,
                    selected_destination:VariableSelectedDestination::Hand, entry_tapped:false,
                    public_reveal:false, selected_reveal:true,
                    remainder_destination:LibraryRestDestination::Bottom, remainder_order:RemainderOrder::Random,
                }),
            Operation::Library {
                instruction: LibraryInstruction::Selection { selection },
            } if is_executable_library_selection(selection) => {
                Some(Self::Library(selection.clone()))
            }
            Operation::Library {
                instruction: instruction @ (LibraryInstruction::SearchTargetControllerBasic { .. }
                    | LibraryInstruction::SearchTargetControllerLandWithBasicType { .. }),
            } => instruction.clone().selection().map(Self::Library),
            Operation::Library {
                instruction:
                    instruction @ LibraryInstruction::VariableSelection {
                        look_count,
                        minimum,
                        maximum,
                        predicate_groups,
                        selection_policy,
                        selected_destination,
                        entry_tapped,
                        public_reveal,
                        selected_reveal,
                        remainder_destination,
                        remainder_order,
                    },
            } if instruction.clone().validate().is_ok() => Some(Self::VariableSelection {
                look_count: look_count.clone(),
                minimum: *minimum,
                maximum: *maximum,
                predicate_groups: predicate_groups.clone(),
                selection_policy: *selection_policy,
                selected_destination: *selected_destination,
                entry_tapped: *entry_tapped,
                public_reveal: *public_reveal,
                selected_reveal: *selected_reveal,
                remainder_destination: *remainder_destination,
                remainder_order: *remainder_order,
            }),
            Operation::SelectFromHand { instruction }
                if is_executable_hand_selection(instruction.clone()) =>
            {
                Some(Self::Hand(instruction.clone()))
            }
            _ => None,
        }
    }

    fn scope(&self) -> PrivateZoneScope {
        match self {
            Self::Library(LibrarySelection::OrderTopByPaidX) => PrivateZoneScope::LibraryTop {
                requested: 0,
            },
            Self::Library(LibrarySelection::OrderTop { count }) => PrivateZoneScope::LibraryTop {
                requested: usize::from(*count),
            },
            Self::Library(LibrarySelection::TopToHand { look }) => PrivateZoneScope::LibraryTop {
                requested: usize::from(*look),
            },
            Self::Library(LibrarySelection::TopToHandAndRest { look, .. }) => {
                PrivateZoneScope::LibraryTop {
                    requested: usize::from(*look),
                }
            }
            Self::Library(LibrarySelection::TopFilteredToHandAndRest { look_count, .. }) => {
                PrivateZoneScope::LibraryTop {
                    requested: usize::from(*look_count),
                }
            }
            Self::Library(LibrarySelection::TopAllMatchingToHandAndRest { look_count, .. }) => {
                PrivateZoneScope::LibraryTop {
                    requested: usize::from(*look_count),
                }
            }
            Self::Library(LibrarySelection::TopOptionalSlotsToHandAndRest {
                look_count, ..
            }) => PrivateZoneScope::LibraryTop {
                requested: usize::from(*look_count),
            },
            Self::Library(LibrarySelection::TopToHandAndTop { look, .. }) => {
                PrivateZoneScope::LibraryTop {
                    requested: usize::from(*look),
                }
            }
            Self::Library(LibrarySelection::TopLandTapped | LibrarySelection::TopLand
                | LibrarySelection::TopLandTappedOtherwiseHand | LibrarySelection::TopLandTappedOrBottom
                | LibrarySelection::RevealTopCreatureToHandOtherwiseMayGraveyard) =>
                PrivateZoneScope::LibraryTop { requested: 1 },
            Self::Library(LibrarySelection::TopOptionalGraveyard { look_count, .. }) => {
                PrivateZoneScope::LibraryTop {
                    requested: usize::from(*look_count),
                }
            }
            Self::Library(
                LibrarySelection::SearchLand { .. }
                | LibrarySelection::SearchLibrary { .. }
                | LibrarySelection::SearchTargetedLibrary { .. },
            ) => PrivateZoneScope::Library,
            Self::Hand(_) => PrivateZoneScope::Hand,
            Self::VariableSelection { .. } => PrivateZoneScope::LibraryTop { requested: 0 },
            Self::SearchPartition(_) | Self::SearchDepartedName => PrivateZoneScope::Library,

        }
    }

    fn bounds(&self, eligible: usize) -> ChoiceBounds {
        self.bounds_with_max(eligible, None)
    }

    fn bounds_with_max(&self, eligible: usize, resolved_max: Option<u16>) -> ChoiceBounds {
        let (minimum, maximum, ordered) = match self {
            // CR 701.19b: only a restricted search may fail to find.
            Self::Library(LibrarySelection::SearchLibrary {
                filter,
                max_count,
                ordered,
                ..
            }) => {
                let cap = resolved_max.unwrap_or(*max_count);
                let maximum = eligible.min(usize::from(cap));
                let minimum = if filter.is_empty() || matches!(filter.search_rule,
                    Some(LibrarySearchRule::UnrestrictedFindBeforeRandomDiscard))
                {
                    maximum
                } else { 0 };
                (minimum, maximum, *ordered)
            }
            Self::Library(LibrarySelection::SearchTargetedLibrary {
                filter,
                min_count,
                max_count,
                name_target_slot,
                ..
            }) => {
                let maximum = eligible.min(usize::from(*max_count));
                let minimum = if filter.is_empty() && name_target_slot.is_none() {
                    maximum
                } else {
                    usize::from(*min_count).min(maximum)
                };
                (minimum, maximum, false)
            }
            Self::SearchPartition(_) | Self::SearchDepartedName => (0, 0, false),
            Self::Library(selection) => selection.selection_bounds(eligible),
            Self::Hand(selection) => selection.selection_bounds(eligible),
            Self::VariableSelection {
                minimum,
                maximum,
                selection_policy,
                ..
            } => {
                let max_cap = match maximum {
                    LibrarySelectionMax::Fixed(m) => usize::from(*m).min(eligible),
                    LibrarySelectionMax::AllLooked => eligible,
                };
                match selection_policy {
                    VariableSelectionPolicy::AllMatching => (max_cap, max_cap, false),
                    VariableSelectionPolicy::RandomMatching => {
                        let count = usize::from(max_cap != 0);
                        (count, count, false)
                    },
                    VariableSelectionPolicy::FixedAny
                    | VariableSelectionPolicy::UpToAny
                    | VariableSelectionPolicy::UpToMatching
                    | VariableSelectionPolicy::UpToMatchingControlledLands
                    | VariableSelectionPolicy::UpToSourceChosenCreatureType { .. }
                    | VariableSelectionPolicy::UpToMatchingOrDoubleFaced
                    | VariableSelectionPolicy::UpToMatchingWithEntryCounters { .. }
                    | VariableSelectionPolicy::OptionalSlots => {
                        (usize::from(*minimum).min(max_cap), max_cap, false)
                    }
                }
            }
        };
        ChoiceBounds {
            minimum,
            maximum,
            ordered,
        }
    }
}

fn filter_uses_announced_x(filter: &LibraryCardFilter) -> bool {
    filter.mana_value_at_most_announced_x || filter.any_of.iter().any(filter_uses_announced_x)
}

fn filter_uses_discarded_source_mana_value(filter: &LibraryCardFilter) -> bool {
    filter.mana_value_equal_discarded_source
        || filter
            .any_of
            .iter()
            .any(filter_uses_discarded_source_mana_value)
}

fn resolve_discarded_source_mana_value(
    state: &State,
    entry: &StackEntry,
) -> Result<Option<u32>, Error> {
    let source = entry.object.source.ok_or_else(|| {
        invalid_state("discarded-source mana value filter requires a source object")
    })?;
    let paid = entry.paid_cost.as_ref().ok_or_else(|| {
        invalid_state("discarded-source mana value filter requires a paid cost receipt")
    })?;
    let payment = paid.departure_for_source().ok_or_else(|| {
        invalid_state("discarded-source mana value filter requires a paid source departure")
    })?;
    if payment.object != source {
        return Err(invalid_state(
            "discarded-source mana value receipt names a different object",
        ));
    }
    let receipt = crate::game::events::paid_departure(
        state,
        source,
        payment.departure_event,
        paid.payer,
        &paid.ability,
        payment.slot,
        crate::game::events::PaidDepartureKind::Discard,
    )
    .map_err(|error| effect_error(entry, error))?;
    // CR 701.9c: if an unrevealed discard was redirected to a hidden zone
    // (or arrived face down without being revealed to all active seats), its
    // characteristics are undefined.
    let arrival_card = state.object(receipt.arrival).ok();
    let revealed_to_all = arrival_card.is_some_and(|card| {
        state
            .players()
            .iter()
            .filter(|player| player.in_game)
            .all(|player| card.revealed_to.contains(&player.id))
    });
    let face_down = arrival_card.is_some_and(|card| card.face_down);
    let public_arrival = crate::game::state::zone_is_public(receipt.destination) && !face_down;
    if !public_arrival && !revealed_to_all {
        return Ok(None);
    }
    receipt
        .effective()
        .and_then(|facts| facts.mana_value)
        .map(Some)
        .ok_or_else(|| {
            invalid_state("discarded-source departure receipt is missing its mana value")
        })
}

fn matches_supertype(definition: &CardDefinition, supertype: &str) -> bool {
    if supertype.eq_ignore_ascii_case("legendary") {
        definition.legendary
    } else if supertype.eq_ignore_ascii_case("basic") {
        definition.basic
    } else if supertype.eq_ignore_ascii_case("snow") {
        definition.snow
    } else if supertype.eq_ignore_ascii_case("world") {
        definition.world
    } else {
        false
    }
}

pub(super) fn matches_library_card_filter(
    definition: &CardDefinition,
    filter: &LibraryCardFilter,
    announced_x: Option<u32>,
    discarded_mana_value: Option<u32>,
) -> bool {
    if filter.minimum_color_count.is_some_and(|minimum| {
        let colors: BTreeSet<_> = definition.colors.iter().copied()
            .filter(|color| *color != crate::game::artifacts::ManaColor::Colorless)
            .collect();
        colors.len() < usize::from(minimum)
    }) {
        return false;
    }
    if !filter
        .types_all
        .iter()
        .all(|card_type| definition.has_type(*card_type))
    {
        return false;
    }
    if !filter.types_any.is_empty()
        && !filter
            .types_any
            .iter()
            .any(|card_type| definition.has_type(*card_type))
    {
        return false;
    }
    if !filter.subtypes_all.iter().all(|wanted| {
        definition
            .subtypes
            .iter()
            .any(|actual| actual.eq_ignore_ascii_case(wanted))
    }) {
        return false;
    }
    if !filter.subtypes_any.is_empty()
        && !filter.subtypes_any.iter().any(|wanted| {
            definition
                .subtypes
                .iter()
                .any(|actual| actual.eq_ignore_ascii_case(wanted))
        })
    {
        return false;
    }
    if !filter
        .supertypes_all
        .iter()
        .all(|supertype| matches_supertype(definition, supertype))
    {
        return false;
    }
    if filter
        .excluded_types
        .iter()
        .any(|card_type| definition.has_type(*card_type))
    {
        return false;
    }
    if filter
        .excluded_supertypes
        .iter()
        .any(|supertype| matches_supertype(definition, supertype))
    {
        return false;
    }
    if !filter.keywords_all.iter().all(|wanted| {
        definition
            .keywords
            .iter()
            .any(|actual| actual.label().eq_ignore_ascii_case(wanted))
    }) {
        return false;
    }
    if !filter.keywords_any.is_empty()
        && !filter.keywords_any.iter().any(|wanted| {
            definition
                .keywords
                .iter()
                .any(|actual| actual.label().eq_ignore_ascii_case(wanted))
        })
    {
        return false;
    }
    if !filter.colors_any.is_empty()
        && !filter
            .colors_any
            .iter()
            .any(|color| definition.colors.contains(color))
    {
        return false;
    }
    if let Some(want_colorless) = filter.colorless
        && definition.colors.is_empty() != want_colorless
    {
        return false;
    }
    if !filter.names.is_empty()
        && !filter
            .names
            .iter()
            .any(|name| definition.name.eq_ignore_ascii_case(name))
    {
        return false;
    }
    let mana_value = definition.mana_cost.map_or(0, |cost| {
        u32::from(cost.generic) + cost.colored.iter().copied().map(u32::from).sum::<u32>()
    });
    if let Some(mv_filter) = filter.mana_value
        && !mv_filter.matches(mana_value)
    {
        return false;
    }
    if filter.mana_value_at_most_announced_x && !announced_x.is_some_and(|x| mana_value <= x) {
        return false;
    }
    if filter.mana_value_equal_discarded_source
        && !discarded_mana_value.is_some_and(|mv| mana_value == mv)
    {
        return false;
    }
    if !filter.any_of.is_empty()
        && !filter.any_of.iter().any(|branch| {
            matches_library_card_filter(definition, branch, announced_x, discarded_mana_value)
        })
    {
        return false;
    }
    true
}

pub(super) fn matches_land_selector(
    definition: &CardDefinition,
    selector: Option<LandSelector>,
) -> bool {
    definition.has_type(CardType::Land)
        && match selector {
            None | Some(LandSelector::AnyLand) => true,
            Some(LandSelector::Basic) => definition.basic,
            Some(LandSelector::HasBasicLandType) => definition.subtypes.iter().any(|subtype|
                matches!(subtype.as_str(), "plains" | "island" | "swamp" | "mountain" | "forest")),
            Some(LandSelector::Forest) => definition
                .subtypes
                .iter()
                .any(|subtype| subtype == "forest"),
            Some(LandSelector::Plains) => definition
                .subtypes
                .iter()
                .any(|subtype| subtype == "plains"),
            Some(LandSelector::Island) => definition
                .subtypes
                .iter()
                .any(|subtype| subtype == "island"),
            Some(LandSelector::Swamp) => definition
                .subtypes
                .iter()
                .any(|subtype| subtype == "swamp"),
            Some(LandSelector::Mountain) => definition
                .subtypes
                .iter()
                .any(|subtype| subtype == "mountain"),
        }
}

fn collect_library_search_permissions(
    state: &State,
    catalog: &Catalog,
) -> Result<Vec<super::static_permissions::StaticPermissionSource>, Error> {
    use super::static_permissions::{StaticActionPermission, StaticPermissionSource};
    let frame = crate::game::layers::CharacteristicRead::new(state, catalog);
    let mut sources = Vec::new();
    for card in state.battlefield() {
        if card.phased_out || card.face_down {
            continue;
        }
        let Some(active) =
            crate::game::layers::active_source_abilities(&frame, card.reference())?
        else {
            continue;
        };
        for program in active.programs {
            if let crate::game::artifacts::AbilityKind::StaticActionPermission {
                permission: permission @ StaticActionPermission::FixedLibrarySearchRule { .. },
            } = program.kind
            {
                sources.push(StaticPermissionSource {
                    source: card.reference(),
                    controller: card.controller,
                    permission,
                });
            }
        }
    }
    Ok(sources)
}

fn is_library_search_operand(operand: &PrivateOperand) -> bool {
    matches!(
        operand,
        PrivateOperand::Library(
            LibrarySelection::SearchLibrary { .. }
            | LibrarySelection::SearchTargetedLibrary { .. }
            | LibrarySelection::SearchLand { .. }
        )
    )
}

fn private_library_owner(
    state: &State,
    entry: &StackEntry,
    actor: SeatId,
    operand: &PrivateOperand,
) -> Result<SeatId, Error> {
    if let PrivateOperand::Library(LibrarySelection::SearchTargetedLibrary {
        library_player_slot: Some(slot),
        ..
    }) = operand
    {
        let owners = super::bindings::bound_player_set(
            state,
            entry,
            &RecipientRef::AnnouncedTarget { slot: *slot },
        )?;
        let [owner] = owners.as_slice() else {
            return Err(invalid_state(
                "targeted library search requires exactly one live target player",
            ));
        };
        return Ok(*owner);
    }
    Ok(actor)
}

pub(super) fn evaluate_search_decision(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    searcher: SeatId,
) -> Result<super::static_permissions::LibrarySearchDecision, Error> {
    let sources = collect_library_search_permissions(state, catalog)?;
    Ok(super::static_permissions::evaluate_library_search_permission(
        state,
        searcher,
        entry.object.controller,
        &sources,
    ))
}

fn effective_scope(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    searcher: SeatId,
    operand: &PrivateOperand,
) -> Result<PrivateZoneScope, Error> {
    if is_library_search_operand(operand) {
        match evaluate_search_decision(state, catalog, entry, searcher)? {
            super::static_permissions::LibrarySearchDecision::Allowed => {
                return Ok(PrivateZoneScope::Library);
            }
            super::static_permissions::LibrarySearchDecision::TopOnly { count } => {
                let requested = usize::try_from(count).map_err(|_| {
                    invalid_state("library search top_count exceeds platform usize")
                })?;
                return Ok(PrivateZoneScope::LibraryTop { requested });
            }
            super::static_permissions::LibrarySearchDecision::Prohibited => {
                return Ok(PrivateZoneScope::LibraryTop { requested: 0 });
            }
        }
    }
    if matches!(operand, PrivateOperand::Library(LibrarySelection::OrderTopByPaidX)) {
        let announced = super::bindings::paid_announced_x(state, catalog, entry)?;
        let requested = usize::try_from(announced)
            .map_err(|_| invalid_state("paid library order count exceeds platform usize"))?;
        return Ok(PrivateZoneScope::LibraryTop { requested });
    }
    if let PrivateOperand::VariableSelection { look_count, .. } = operand {
        let resolved = super::amounts::magnitude(state, catalog, entry, look_count)?;
        let requested = usize::try_from(resolved)
            .map_err(|_| invalid_state("variable library look count exceeds platform usize"))?;
        return Ok(PrivateZoneScope::LibraryTop { requested });
    }
    Ok(operand.scope())
}

fn can_assign_distinct_slots(candidate_slots: &[Vec<usize>]) -> bool {
    fn backtrack(idx: usize, candidate_slots: &[Vec<usize>], used: &mut BTreeSet<usize>) -> bool {
        if idx == candidate_slots.len() {
            return true;
        }
        for &slot in &candidate_slots[idx] {
            if used.insert(slot) {
                if backtrack(idx + 1, candidate_slots, used) {
                    return true;
                }
                used.remove(&slot);
            }
        }
        false
    }
    let mut used = BTreeSet::new();
    backtrack(0, candidate_slots, &mut used)
}

impl PrivateChoice {
    pub(crate) fn begin(
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: InstructionPath,
    ) -> Result<Self, Error> {
        let operand = PrivateOperand::of(private_operation_at(state, catalog, entry, &path)?)
            .ok_or_else(|| invalid_state("private selection has no authored operand"))?;
        if !entry.targets_checked {
            return Err(invalid_state(
                "private selection has not passed resolution preflight",
            ));
        }
        let actor = private_actor(state, catalog, entry, &path)?
            .ok_or_else(|| invalid_state("private selection has no live authorized viewer"))?;
        let owner = private_library_owner(state, entry, actor, &operand)?;
        let scope = effective_scope(state, catalog, entry, actor, &operand)?;
        let resolved_max_count = match &operand {
            PrivateOperand::Library(LibrarySelection::SearchLibrary {
                max_count_expr: Some(expr),
                ..
            }) => {
                let raw = super::amounts::magnitude(state, catalog, entry, expr)?;
                Some(u16::try_from(raw).unwrap_or(u16::MAX))
            }
            _ => None,
        };
        let domain = Self::inspect(state, entry, &operand, actor, owner, scope)?;
        Ok(Self {
            stack: entry.id,
            path,
            operand,
            domain,
            resolved_max_count,
        })
    }

    fn inspect(
        state: &State, entry: &StackEntry, operand: &PrivateOperand,
        actor: SeatId, owner: SeatId, scope: PrivateZoneScope,
    ) -> Result<PrivateDomain, Error> {
        if matches!(operand, PrivateOperand::Library(selection) if selection.is_opponent_battlefield_search()) {
            if actor != entry.object.controller || actor == owner || !entry.targets_checked
                || private_library_owner(state, entry, actor, operand)? != owner
            {
                return Err(invalid_state("opponent search lost the resolving controller or target"));
            }
            // A whole-library search can use the same authenticated prefix receipt.
            // It never exposes the library's original order to the searcher.
            let requested = match scope {
                PrivateZoneScope::Library => state.objects_in(owner, Zone::Library).len(),
                PrivateZoneScope::LibraryTop { requested } => requested,
                PrivateZoneScope::Hand => return Err(invalid_state("library search cannot inspect a hand")),
            };
            return state.inspect_cross_seat_library_top(actor, owner, requested)
                .map_err(|error| effect_error(entry, error));
        }
        state.inspect_private_domain(actor, owner, scope).map_err(|error| effect_error(entry, error))
    }

    fn check_subjects(&self, state: &State, entry: &StackEntry, selected: &[ObjectRef]) -> Result<(), Error> {
        if matches!(&self.operand, PrivateOperand::Library(selection) if selection.is_opponent_battlefield_search()) {
            state.validate_cross_seat_library_selection(&self.domain, selected)
        } else {
            state.validate_private_selection(&self.domain, selected)
        }.map_err(|error| effect_error(entry, error))
    }

    pub(crate) fn actor(&self) -> SeatId {
        self.domain.actor()
    }

    pub(crate) fn path(&self) -> &InstructionPath {
        &self.path
    }

    pub(super) fn validate(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        let actual = PrivateOperand::of(private_operation_at(state, catalog, entry, &self.path)?);
        let scope_ok = if self.orders_bottom() || matches!(&self.operand, PrivateOperand::VariableSelection {
            selection_policy: VariableSelectionPolicy::UpToMatchingControlledLands
                | VariableSelectionPolicy::UpToSourceChosenCreatureType { .. }
                | VariableSelectionPolicy::RandomMatching
                | VariableSelectionPolicy::UpToMatchingOrDoubleFaced
                | VariableSelectionPolicy::UpToMatchingWithEntryCounters { .. }, ..
        }) {
            self.domain.scope() == effective_scope(state, catalog, entry, self.actor(), &self.operand)?
        } else if matches!(&self.operand, PrivateOperand::VariableSelection { .. }) {
            // The dynamic look count is frozen at resolution begin time; keep
            // the captured LibraryTop window unchanged across resume/replay.
            matches!(self.domain.scope(), PrivateZoneScope::LibraryTop { .. })
        } else {
            let expected_scope =
                effective_scope(state, catalog, entry, self.actor(), &self.operand)?;
            if matches!(&self.operand, PrivateOperand::Library(selection) if selection.is_opponent_battlefield_search()) {
                self.domain == Self::inspect(
                    state, entry, &self.operand, self.actor(), self.domain.owner(), expected_scope,
                )?
            } else {
                self.domain.scope() == expected_scope
            }
        };
        let expected_owner = private_library_owner(state, entry, self.domain.actor(), &self.operand)?;
        let resolved_max_ok = match &self.operand {
            PrivateOperand::Library(LibrarySelection::SearchLibrary {
                max_count_expr: Some(expr),
                ..
            }) => {
                // No actions may intervene in a pending search. Restore must
                // authenticate the derived bound, including a legitimate zero.
                let raw = super::amounts::magnitude(state, catalog, entry, expr)?;
                self.resolved_max_count == Some(u16::try_from(raw).unwrap_or(u16::MAX))
            }
            _ => self.resolved_max_count.is_none(),
        };
        if !entry.targets_checked
            || actual.as_ref() != Some(&self.operand)
            || entry.id != self.stack
            || Some(self.domain.actor()) != private_actor(state, catalog, entry, &self.path)?
            || self.domain.owner() != expected_owner
            || !scope_ok
            || !resolved_max_ok
        {
            return Err(invalid_state(
                "private selection changed its source, actor, or authored scope",
            ));
        }
        if matches!(&self.operand, PrivateOperand::Library(LibrarySelection::RevealTopCreatureToHandOtherwiseMayGraveyard))
            && let [top] = self.domain.subjects()
        {
            let found = crate::game::events::journal(state).iter().any(|row| {
                row.cause == super::cause(entry) && matches!(row.kind, crate::game::events::EventKind::LibraryTopRevealed {
                    owner, object, ..
                } if owner == self.domain.owner() && object == *top)
            });
            if !found {
                return Err(invalid_state("optional graveyard lost the exact public reveal receipt"));
            }
        }
        self.check_subjects(state, entry, &[])
    }

    /// Scope matching is separate from the legality of picking a candidate.
    /// The full-search projection deliberately loses original library order.
    pub(crate) fn authorized_inspection(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        viewer: SeatId,
    ) -> Result<Vec<ObjectRef>, Error> {
        if viewer != self.actor() {
            return Err(Error::new(
                ErrorCode::ForeignPilot,
                "private inspection belongs to another pilot",
            ));
        }
        self.validate(state, catalog, entry)?;
        Ok(self.presentation_subjects())
    }

    fn presentation_subjects(&self) -> Vec<ObjectRef> {
        let mut subjects = self.domain.subjects().to_vec();
        if self.domain.scope() == PrivateZoneScope::Library || self.actor() != self.domain.owner() {
            subjects.sort_unstable();
        }
        subjects
    }

    fn collection_types(
        state: &State,
        catalog: &Catalog,
        reference: ObjectRef,
    ) -> Result<(bool, bool), Error> {
        let facts = crate::game::layers::current_characteristics(state, catalog, reference)?
            .ok_or_else(|| invalid_state("hand entry lacks current card characteristics"))?;
        Ok((facts.has_type(CardType::Creature), facts.has_type(CardType::Land)))
    }

    fn search_rule(&self) -> Option<&LibrarySearchRule> {
        match &self.operand {
            PrivateOperand::Library(LibrarySelection::SearchLibrary { filter, .. }) => filter.search_rule.as_ref(),
            _ => None,
        }
    }

    fn validate_collection(
        &self,
        state: &State,
        catalog: &Catalog,
        selected: &[ObjectRef],
    ) -> Result<(), Error> {
        if self.search_rule().is_some_and(LibrarySearchRule::distinct) {
            let mut names = BTreeSet::new();
            for &reference in selected {
                let facts = crate::game::layers::current_characteristics(state, catalog, reference)?
                    .ok_or_else(|| invalid_state("library result lacks current name"))?;
                if !insert_distinct_name(&mut names, &facts.name) {
                    return Err(Error::new(ErrorCode::InvalidSelection, "library results must have different names"));
                }
            }
        }
        if let Some(rule @ (LibrarySearchRule::PairedForestAndPlains
            | LibrarySearchRule::TwoBasicLandsWithSharedType
            | LibrarySearchRule::CreatureCohortManaValueAtMostSix)) = self.search_rule()
        {
            let facts = selected.iter().map(|&object| {
                crate::game::layers::current_characteristics(state, catalog, object)?
                    .ok_or_else(|| invalid_state("library outcome lacks exact selected characteristics"))
            }).collect::<Result<Vec<_>, Error>>()?;
            let accepted = match rule {
                LibrarySearchRule::PairedForestAndPlains => {
                    crate::paired_land_search::paired_land_search_roles(facts.into_iter().map(|fact| {
                        (fact.reference.id.0.to_string(), fact.subtypes.into_iter()
                            .map(|name| name.to_ascii_lowercase()).collect())
                    }).collect()).1
                }
                LibrarySearchRule::TwoBasicLandsWithSharedType => match facts.as_slice() {
                    [] | [_] => true,
                    [a, b] => crate::game::layers::share_land_type(a, b),
                    _ => false,
                },
                LibrarySearchRule::CreatureCohortManaValueAtMostSix => {
                    facts.iter().try_fold(0u32, |total, fact| total.checked_add(fact.mana_value?))
                        .is_some_and(|total| total <= 6)
                }
                _ => unreachable!("closed search cohort"),
            };
            if !accepted {
                return Err(Error::new(ErrorCode::InvalidSelection, "selected library cards violate the authored cohort constraint"));
            }
        }
        if let PrivateOperand::Hand(hand) = &self.operand
            && hand.is_collection()
        {
            let types = selected.iter()
                .map(|&object| Self::collection_types(state, catalog, object))
                .collect::<Result<Vec<_>, _>>()?;
            if !hand.accepts_collection(&types) {
                return Err(Error::new(ErrorCode::InvalidSelection, "invalid hand entry type combination"));
            }
        }
        Ok(())
    }

    fn eligible(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Vec<ObjectRef>, Error> {
        if matches!(&self.operand, PrivateOperand::Library(LibrarySelection::RevealTopCreatureToHandOtherwiseMayGraveyard)) {
            let [top] = self.domain.subjects() else { return Ok(Vec::new()) };
            let facts = crate::game::layers::current_characteristics(state, catalog, *top)?
                .ok_or_else(|| invalid_state("revealed top card lost its characteristics"))?;
            return Ok(if facts.has_type(CardType::Creature) { Vec::new() } else { vec![*top] });
        }
        if matches!(self.operand, PrivateOperand::Library(LibrarySelection::TopLandTapped
            | LibrarySelection::TopLand | LibrarySelection::TopLandTappedOtherwiseHand | LibrarySelection::TopLandTappedOrBottom)) {
            let mut eligible = Vec::new();
            for reference in self.presentation_subjects() {
                if crate::game::layers::current_characteristics(state, catalog, reference)?
                    .is_some_and(|facts| facts.has_type(CardType::Land))
                {
                    eligible.push(reference);
                }
            }
            return Ok(eligible);
        }
        if let PrivateOperand::Hand(hand) = &self.operand
            && hand.is_collection()
        {
            let mut eligible = Vec::new();
            for reference in self.presentation_subjects() {
                if hand.accepts_collection(&[Self::collection_types(state, catalog, reference)?]) {
                    eligible.push(reference);
                }
            }
            return Ok(eligible);
        }
        if let PrivateOperand::Library(
            LibrarySelection::TopFilteredToHandAndRest { predicate, .. }
            | LibrarySelection::TopAllMatchingToHandAndRest { predicate, .. }
            | LibrarySelection::TopOptionalGraveyard { predicate, .. },
        ) = &self.operand
        {
            let context = crate::game::layers::MatchContext {
                controller: self.actor(),
                source: entry.object.source,
            };
            let mut candidates = Vec::new();
            for reference in self.presentation_subjects() {
                let Some(facts) =
                    crate::game::layers::current_characteristics(state, catalog, reference)?
                else {
                    continue;
                };
                if crate::game::layers::matches(&facts, predicate, context) {
                    candidates.push(reference);
                }
            }
            return Ok(candidates);
        }
        if let PrivateOperand::Library(LibrarySelection::TopOptionalSlotsToHandAndRest {
            slot_predicates,
            ..
        }) = &self.operand
        {
            let context = crate::game::layers::MatchContext {
                controller: self.actor(),
                source: entry.object.source,
            };
            let mut candidates = Vec::new();
            for reference in self.presentation_subjects() {
                let Some(facts) =
                    crate::game::layers::current_characteristics(state, catalog, reference)?
                else {
                    continue;
                };
                if slot_predicates
                    .iter()
                    .any(|predicate| crate::game::layers::matches(&facts, predicate, context))
                {
                    candidates.push(reference);
                }
            }
            return Ok(candidates);
        }
        if let PrivateOperand::VariableSelection {
            predicate_groups,
            selection_policy,
            ..
        } = &self.operand
        {
            if matches!(
                selection_policy,
                VariableSelectionPolicy::FixedAny | VariableSelectionPolicy::UpToAny
            ) || predicate_groups.is_empty()
            {
                return Ok(self.presentation_subjects());
            }
            let context = crate::game::layers::MatchContext {
                controller: self.actor(),
                source: entry.object.source,
            };
            let mana_limit = (*selection_policy == VariableSelectionPolicy::UpToMatchingControlledLands)
                .then(|| arrival_hand::controlled_land_count(state, catalog, self.actor()))
                .transpose()?;
            let mut candidates = Vec::new();
            for reference in self.presentation_subjects() {
                let Some(facts) =
                    crate::game::layers::current_characteristics(state, catalog, reference)?
                else {
                    continue;
                };
                if mana_limit.is_some_and(|limit| !facts.mana_value.is_some_and(|value| value <= limit))
                    || (matches!(selection_policy, VariableSelectionPolicy::UpToSourceChosenCreatureType { .. })
                        && !entry.object.source.is_some_and(|source|
                            crate::game::events::chosen_type::matches(state, source, &facts)))
                {
                    continue;
                }
                if predicate_groups.iter().any(|group| {
                    group
                        .iter()
                        .any(|predicate| crate::game::layers::matches(&facts, predicate, context))
                }) || (*selection_policy == VariableSelectionPolicy::UpToMatchingOrDoubleFaced
                    && state.object(reference).ok().and_then(|card| catalog.card(&card.definition))
                        .is_some_and(|def| matches!(def.layout,
                            crate::game::artifacts::CardLayout::Transform
                            | crate::game::artifacts::CardLayout::ModalDfc)))
                {
                    candidates.push(reference);
                }
            }
            return Ok(candidates);
        }
        if let PrivateOperand::Hand(HandSelection::PutAttacking {filter})=&self.operand {
            return arrival_hand::eligible_attackers(state,catalog,self.actor(),self.presentation_subjects(),filter);
        }
        if matches!(&self.operand, PrivateOperand::Hand(HandSelection::PutCreatureOrSpacecraftWithLandCounters)) {
            let mut result = Vec::new();
            for object in self.presentation_subjects() {
                let card = state.object(object).map_err(|error| effect_error(entry, error))?;
                let definition = catalog.card(&card.definition)
                    .ok_or_else(|| invalid_state("private entry lacks a card definition"))?;
                if definition.has_type(CardType::Creature)
                    || definition.subtypes.iter().any(|name| name.eq_ignore_ascii_case("spacecraft"))
                {
                    result.push(object);
                }
            }
            return Ok(result);
        }
        if let PrivateOperand::Hand(HandSelection::PutFilteredCards { predicate, .. }) = &self.operand {
            let context = crate::game::layers::MatchContext { controller: self.actor(), source: entry.object.source };
            let mut candidates = Vec::new();
            for object in self.presentation_subjects() {
                if state.object(object).is_ok_and(|card| !card.kind.is_token())
                    && crate::game::layers::current_characteristics(state, catalog, object)?
                        .is_some_and(|facts| crate::game::layers::matches(&facts, predicate, context))
                {
                    candidates.push(object);
                }
            }
            return Ok(candidates);
        }
        let land_count_filter = if matches!(self.operand,
            PrivateOperand::Hand(HandSelection::PutLandCountBoundedPermanentTapped))
        {
            Some(arrival_hand::land_count_bounded_permanent_filter(state, catalog, self.actor())?)
        } else {
            None
        };
        let (land_selector, card_filter) = match &self.operand {
            PrivateOperand::Library(LibrarySelection::SearchLand { search }) => {
                (Some(search.selector), None)
            }
            PrivateOperand::Library(LibrarySelection::SearchLibrary { filter, .. })
            | PrivateOperand::Library(LibrarySelection::SearchTargetedLibrary { filter, .. }) => {
                (None, Some(filter))
            }
            PrivateOperand::Hand(HandSelection::PutCard { filter, .. }) => (None, Some(filter)),
            PrivateOperand::Hand(HandSelection::PutLandCountBoundedPermanentTapped) =>
                (None, land_count_filter.as_ref()),
            PrivateOperand::Hand(HandSelection::PutLand | HandSelection::PutLandTapped
                | HandSelection::PutLandWithSubtypeLife { .. }) => {
                (None, None)
            }
            _ => return Ok(self.presentation_subjects()),
        };
        let announced_x = match card_filter {
            Some(filter) if filter_uses_announced_x(filter) => Some(
                super::bindings::paid_announced_x(state, catalog, entry)?,
            ),
            _ => None,
        };
        let discarded_mana_value = match card_filter {
            Some(filter) if filter_uses_discarded_source_mana_value(filter) => {
                resolve_discarded_source_mana_value(state, entry)?
            }
            _ => None,
        };
        let required_name: Option<String> = match &self.operand {
            PrivateOperand::Library(LibrarySelection::SearchTargetedLibrary {
                name_target_slot: Some(slot),
                ..
            }) => match super::bindings::current_bound_target(state, entry, usize::from(*slot))? {
                Some(Target::Object { object }) => {
                    let target_obj = state
                        .object(object)
                        .map_err(|error| effect_error(entry, error))?;
                    let target_def = catalog.card(&target_obj.definition).ok_or_else(|| {
                        invalid_state("target-name search lacks target immutable card facts")
                    })?;
                    Some(target_def.name.clone())
                }
                _ => return Ok(Vec::new()),
            },
            _ => None,
        };
        let public_mana_value_bound = match self.search_rule() {
            Some(LibrarySearchRule::LegendaryPermanentBelowSourcePower) => {
                use crate::game::artifacts::quantity::EffectiveStat;
                use crate::game::events::departures::QuantityDemand;
                let source = entry.object.source.ok_or_else(||
                    invalid_state("legendary permanent search lost its exact source"))?;
                let power = crate::game::layers::read_source_stat(state, catalog, source, EffectiveStat::Power)?
                    .or_else(|| crate::game::events::departure(state, source)
                        .and_then(|receipt| receipt.quantity(&QuantityDemand::SourceStat(EffectiveStat::Power)))
                        .and_then(|seal| seal.value))
                    .unwrap_or(0);
                Some(i64::from(power) - 1)
            }
            Some(LibrarySearchRule::ManaValueByControlledLands) => Some(i64::from(
                crate::game::layers::count_controlled_type(state, catalog, self.actor(), CardType::Land)?
            )),
            Some(LibrarySearchRule::ManaValueByBlackDevotion) => Some(
                crate::game::layers::count_devotion(state, catalog, self.actor(), &[ManaColor::Black])?
                    .ok_or_else(|| invalid_state("devotion search lacks its live controller"))?
            ),
            _ => None,
        };
        let shared_colors = if matches!(self.search_rule(), Some(LibrarySearchRule::ColorSharedWithLegendaryCreature)) {
            let frame = crate::game::layers::CharacteristicRead::new(state, catalog);
            let mut colors = Vec::new();
            for card in state.battlefield().filter(|card| card.controller == self.actor() && !card.phased_out) {
                if let Some(facts) = frame.current(card.reference())?
                    && facts.legendary && facts.has_type(CardType::Creature)
                {
                    colors.extend(facts.colors);
                }
            }
            Some(colors)
        } else {
            None
        };
        let paid_facts = if self.search_rule().is_some_and(|rule| rule.paid_sacrifice_type().is_some()) {
            let (_, receipt) = super::amounts::paid_sacrifice_receipt(
                state, catalog, entry, crate::game::artifacts::cost::CostSlotId(0),
            )?;
            Some(receipt.effective().ok_or_else(|| invalid_state("search lacks authenticated sacrifice characteristics"))?)
        } else {
            None
        };
        let mut candidates = Vec::new();
        for reference in self.presentation_subjects() {
            let card = state
                .object(reference)
                .map_err(|error| effect_error(entry, error))?;
            // A hand-to-battlefield card choice cannot select a token pending SBA cleanup.
            if (matches!(self.operand, PrivateOperand::Hand(HandSelection::PutCard { .. }))
                    && card.kind.is_token())
                || (matches!(self.operand, PrivateOperand::Hand(HandSelection::PutLandCountBoundedPermanentTapped
                    | HandSelection::PutLandWithSubtypeLife { .. }))
                    && !card.kind.is_card())
            {
                continue;
            }
            let definition = catalog.card(&card.definition).ok_or_else(|| {
                invalid_state("private selection lacks its authorized immutable card facts")
            })?;
            if let Some(ref target_name) = required_name {
                if definition.name != *target_name {
                    continue;
                }
            }
            let matches = match card_filter {
                Some(filter) => matches_library_card_filter(
                    definition,
                    filter,
                    announced_x,
                    discarded_mana_value,
                ),
                None => matches_land_selector(definition, land_selector),
            };
            if let Some(rule) = self.search_rule() {
                let dragon = matches!(rule, LibrarySearchRule::DistinctDragonsExcept { .. });
                if !matches && !dragon {
                    continue;
                }
                let facts = crate::game::layers::current_characteristics(state, catalog, reference)?
                    .ok_or_else(|| invalid_state("library candidate lacks current characteristics"))?;
                if public_mana_value_bound.is_some_and(|bound|
                    facts.mana_value.is_none_or(|value| i64::from(value) > bound))
                    || shared_colors.as_ref().is_some_and(|colors|
                        !facts.colors.iter().any(|color| colors.contains(color)))
                {
                    continue;
                }
                if let Some(paid) = paid_facts {
                    let mv = paid.mana_value.ok_or_else(|| invalid_state("search sacrifice lacks sealed mana value"))?;
                    let bound = mv.checked_add(if matches!(rule, LibrarySearchRule::PaidCreatureManaValueAtMostTwoMore) { 2 } else { 1 })
                        .ok_or_else(|| invalid_state("search mana value overflow"))?;
                    let eligible = facts.mana_value.is_some_and(|value| {
                        if matches!(rule, LibrarySearchRule::PaidCreatureManaValueAtMostTwoMore) {
                            value <= bound
                        } else {
                            value == bound
                        }
                    });
                    let shared = !matches!(rule, LibrarySearchRule::PaidCreatureNextManaValue { shared_type:true })
                        || crate::game::layers::share_creature_type(paid, &facts);
                    if matches && eligible && shared {
                        candidates.push(reference);
                    }
                    continue;
                }
                if matches!(rule, LibrarySearchRule::CreatureCohortManaValueAtMostSix)
                    && facts.mana_value.is_none_or(|value| value > 6)
                {
                    continue;
                }
                if (matches || (dragon && facts.all_creature_types))
                    && qualified_library_result(rule, definition, &facts.name, facts.power, facts.toughness)
                {
                    candidates.push(reference);
                }
                continue;
            }
            if matches {
                candidates.push(reference);
            }
        }
        Ok(candidates)
    }

    pub(crate) fn slot(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error> {
        self.validate(state, catalog, entry)?;
        let offered = self.eligible(state, catalog, entry)?;
        if matches!(self.operand, PrivateOperand::Library(LibrarySelection::TopLandTappedOrBottom)) {
            let mut options = vec!["bottom", "keep"];
            if !offered.is_empty() { options.insert(0,"battlefield_tapped"); }
            return Ok(ChoiceSlot { id:replies::SELECTION_CARDS.into(),min:1,max:1,
                options:options.into_iter().map(|id| ChoiceValue::Option { id:id.into() }).collect() });
        }
        let bounds = self.operand.bounds_with_max(offered.len(), self.resolved_max_count);
        let min = u16::try_from(bounds.minimum)
            .map_err(|_| invalid_state("private choice minimum exceeds the wire bound"))?;
        let max = u16::try_from(bounds.maximum)
            .map_err(|_| invalid_state("private choice maximum exceeds the wire bound"))?;
        Ok(ChoiceSlot {
            id: replies::SELECTION_CARDS.into(),
            min,
            max,
            options: offered
                .into_iter()
                .map(|object| ChoiceValue::Target {
                    target: Target::Object { object },
                })
                .collect(),
        })
    }

    fn remainder_order_slot_id(&self) -> Option<&'static str> {
        match self.operand {
            PrivateOperand::VariableSelection {
                remainder_order: RemainderOrder::ControllerChosen,
                remainder_destination, ..
            } => Some(match remainder_destination {
                LibraryRestDestination::Bottom => replies::LIBRARY_BOTTOM_ORDER,
                LibraryRestDestination::Graveyard => replies::LIBRARY_GRAVEYARD_ORDER,
            }),
            _ => None,
        }
    }

    fn orders_bottom(&self) -> bool {
        self.remainder_order_slot_id().is_some()
    }

    pub(super) fn bottom_order_slot(&self, cards: &ChoiceSlot) -> Result<Option<ChoiceSlot>, Error> {
        let Some(id) = self.remainder_order_slot_id() else { return Ok(None); };
        let max = u16::try_from(self.domain.subjects().len())
            .map_err(|_| invalid_state("private library order exceeds its wire bound"))?;
        Ok(Some(ChoiceSlot {
            id: id.into(),
            min: max.saturating_sub(cards.max),
            max,
            options: self.presentation_subjects().into_iter().map(|object| {
                ChoiceValue::Target { target: Target::Object { object } }
            }).collect(),
        }))
    }

    fn placement_zones(&self, state: &State, catalog: &Catalog) -> Result<Vec<Zone>, Error> {
        match self.search_rule() {
            Some(LibrarySearchRule::RevealedCreatureToHandOrGraveyard) => Ok(vec![Zone::Hand, Zone::Graveyard]),
            Some(LibrarySearchRule::PlainsTappedOrHandIfBehind)
                if crate::game::events::subscriptions::opponent_has_more_lands(state, catalog, self.actor())
                    .map_err(|_| invalid_state("library placement lacks current land counts"))? =>
            {
                Ok(vec![Zone::Hand, Zone::Battlefield])
            }
            _ => Ok(Vec::new()),
        }
    }

    pub(super) fn placement_slot(&self, state: &State, catalog: &Catalog) -> Result<Option<ChoiceSlot>, Error> {
        if matches!(self.operand,PrivateOperand::Hand(HandSelection::PutAttacking { .. })) {
            let aims=arrival_hand::candidates(state,catalog,self.actor())?;
            return Ok((aims.len()>1).then(||ChoiceSlot {id:arrival_hand::ATTACK_AIM.into(),min:0,max:1,
                options:aims.into_iter().map(|aim|ChoiceValue::Target {target:arrival_hand::aim_target(aim)}).collect()}));
        }

        let zones = self.placement_zones(state, catalog)?;
        Ok((!zones.is_empty()).then(|| ChoiceSlot {
            id: "library_search_destination".into(), min: 0, max: 1,
            options: zones.into_iter().map(|zone| ChoiceValue::Option {
                id: match zone {
                    Zone::Hand => "hand",
                    Zone::Graveyard => "graveyard",
                    Zone::Battlefield => "battlefield",
                    _ => unreachable!("closed library destination"),
                }.into(),
            }).collect(),
        }))
    }

    fn search_destination(
        &self, state: &State, catalog: &Catalog, count: usize, selection: &Selection,
    ) -> Result<Option<Zone>, Error> {
        let zones = self.placement_zones(state, catalog)?;
        let input = selection.choices.iter()
            .find(|input| input.slot == "library_search_destination");
        if count == 0 || zones.is_empty() {
            return if input.is_none() { Ok(None) } else {
                Err(invalid_state("search destination has no eligible selected card"))
            };
        }
        if count != 1 {
            return Err(invalid_state("search placement choice requires exactly one card"));
        }
        let Some([ChoiceValue::Option { id }]) = input.map(|input| input.values.as_slice()) else {
            return Err(Error::new(ErrorCode::InvalidSelection, "Choose the selected card's destination"));
        };
        let zone = match id.as_str() {
            "hand" => Zone::Hand,
            "graveyard" => Zone::Graveyard,
            "battlefield" => Zone::Battlefield,
            _ => return Err(Error::new(ErrorCode::InvalidSelection, "Invalid search destination")),
        };
        if !zones.contains(&zone) {
            return Err(Error::new(ErrorCode::InvalidSelection, "Search destination was not offered"));
        }
        Ok(Some(zone))
    }

    fn apply_search_destination(plan: &mut AcceptedPrivateChoice, zone: Zone) -> Result<(), Error> {
        let AcceptedPrivateChoice::Search(moves) = plan else {
            return Err(invalid_state("search destination requires its committed search choice"));
        };
        let [movement] = moves.as_mut_slice() else {
            return Err(invalid_state("search destination requires exactly one move"));
        };
        movement.placement = match zone {
            Zone::Hand => Placement::Hand,
            Zone::Graveyard => Placement::Graveyard,
            // Only the conditional Plains route offers battlefield.
            Zone::Battlefield => Placement::BattlefieldTapped,
            _ => return Err(invalid_state("search destination escaped the closed placement")),
        };
        Ok(())
    }

    pub(crate) fn read_selection(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
    ) -> Result<Vec<ObjectRef>, Error> {
        self.validate(state, catalog, entry)?;
        let offered = self.eligible(state, catalog, entry)?;
        let bounds = self.operand.bounds_with_max(offered.len(), self.resolved_max_count);
        let selected =
            replies::decode_selection_cards(selection, &offered, bounds.minimum, bounds.maximum)?;
        if let PrivateOperand::Library(LibrarySelection::TopOptionalSlotsToHandAndRest {
            slot_predicates,
            ..
        }) = &self.operand
            && !selected.is_empty()
        {
            let context = crate::game::layers::MatchContext {
                controller: self.actor(),
                source: entry.object.source,
            };
            let mut candidate_slots = Vec::with_capacity(selected.len());
            for &reference in &selected {
                let Some(facts) =
                    crate::game::layers::current_characteristics(state, catalog, reference)?
                else {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "selected slot card has no live characteristics",
                    ));
                };
                let matching: Vec<usize> = slot_predicates
                    .iter()
                    .enumerate()
                    .filter_map(|(idx, predicate)| {
                        crate::game::layers::matches(&facts, predicate, context).then_some(idx)
                    })
                    .collect();
                if matching.is_empty() {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "selected card does not match any authored slot predicate",
                    ));
                }
                candidate_slots.push(matching);
            }
            if !can_assign_distinct_slots(&candidate_slots) {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "selected cards cannot be assigned to distinct authored slots",
                ));
            }
        }
        if let PrivateOperand::VariableSelection {
            predicate_groups,
            selection_policy: VariableSelectionPolicy::OptionalSlots,
            ..
        } = &self.operand
            && !selected.is_empty()
            && !predicate_groups.is_empty()
        {
            let context = crate::game::layers::MatchContext {
                controller: self.actor(),
                source: entry.object.source,
            };
            let mut candidate_slots = Vec::with_capacity(selected.len());
            for &reference in &selected {
                let Some(facts) =
                    crate::game::layers::current_characteristics(state, catalog, reference)?
                else {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "selected slot card has no live characteristics",
                    ));
                };
                let matching: Vec<usize> = predicate_groups
                    .iter()
                    .enumerate()
                    .filter_map(|(idx, group)| {
                        group
                            .iter()
                            .any(|predicate| crate::game::layers::matches(&facts, predicate, context))
                            .then_some(idx)
                    })
                    .collect();
                if matching.is_empty() {
                    return Err(Error::new(
                        ErrorCode::InvalidSelection,
                        "selected card does not match any authored slot predicate",
                    ));
                }
                candidate_slots.push(matching);
            }
            if !can_assign_distinct_slots(&candidate_slots) {
                return Err(Error::new(
                    ErrorCode::InvalidSelection,
                    "selected cards cannot be assigned to distinct authored slots",
                ));
            }
        }
        self.validate_collection(state, catalog, &selected)?;
        self.check_subjects(state, entry, &selected)?;
        Ok(selected)
    }

    /// The same state-dependent move plan is recomputed for a held replacement.
    fn checked_plan(
        &self, state: &State, catalog: &Catalog, selected: Vec<ObjectRef>,
    ) -> Result<AcceptedPrivateChoice, Error> {
        if matches!(&self.operand, PrivateOperand::Library(LibrarySelection::RevealTopCreatureToHandOtherwiseMayGraveyard)) {
            let [top] = self.domain.subjects() else {
                return Err(invalid_state("top creature choice requires one revealed card"));
            };
            let facts = crate::game::layers::current_characteristics(state, catalog, *top)?
                .ok_or_else(|| invalid_state("top creature choice lost its revealed card"))?;
            let placement = match (facts.has_type(CardType::Creature), selected.as_slice()) {
                (true, []) => Some(Placement::Hand),
                (false, []) => None,
                (false, [card]) if card == top => Some(Placement::Graveyard),
                _ => return Err(Error::new(ErrorCode::InvalidSelection, "only the revealed noncreature may go to the graveyard")),
            };
            return Ok(AcceptedPrivateChoice::SelectTop {
                chosen: placement.map(|placement| ChosenMove { object: *top, placement, reveal: false }),
                put_bottom: Vec::new(),
            });
        }
        let mut plan = self.plan(selected)?;
        let Some(rule @ (LibrarySearchRule::LandTappedOtherwiseCreatureToHand
            | LibrarySearchRule::BasicPlainsTappedIfBehind
            | LibrarySearchRule::SmallArtifactToBattlefield)) = self.search_rule()
        else { return Ok(plan) };
        let AcceptedPrivateChoice::Search(moves) = &mut plan else {
            return Err(invalid_state("conditional placement requires a library search"));
        };
        for movement in moves {
            let facts = crate::game::layers::current_characteristics(state, catalog, movement.object)?
                .ok_or_else(|| invalid_state("conditional library result lacks characteristics"))?;
            let behind = matches!(rule, LibrarySearchRule::BasicPlainsTappedIfBehind)
                && crate::game::events::subscriptions::opponent_has_more_lands(state, catalog, self.actor())
                    .map_err(|_| invalid_state("library placement lacks current land counts"))?;
            movement.placement = conditional_placement(rule, facts.has_type(CardType::Land), facts.mana_value, behind)?;
        }
        Ok(plan)
    }

    fn plan(&self, selected: Vec<ObjectRef>) -> Result<AcceptedPrivateChoice, Error> {
        let chosen = |object, placement, reveal| ChosenMove {
            object,
            placement,
            reveal,
        };
        match &self.operand {
            PrivateOperand::SearchPartition(_) | PrivateOperand::SearchDepartedName =>
                Err(invalid_state("public search partitions require their own staged choice")),
            PrivateOperand::Library(LibrarySelection::OrderTop { .. } | LibrarySelection::OrderTopByPaidX) => {
                Ok(AcceptedPrivateChoice::OrderedTop(selected))
            }
            PrivateOperand::Library(LibrarySelection::TopToHand { look }) => {
                let first = selected.first().copied();
                let put_bottom = if *look == 3 {
                    selected.into_iter().skip(1).collect()
                } else {
                    self.domain
                        .subjects()
                        .iter()
                        .copied()
                        .filter(|object| Some(*object) != first)
                        .collect()
                };
                Ok(AcceptedPrivateChoice::SelectTop {
                    chosen: first.map(|object| chosen(object, Placement::Hand, false)),
                    put_bottom,
                })
            }
            PrivateOperand::Library(LibrarySelection::TopToHandAndRest { take, rest, .. }) => {
                let planned = crate::game::artifacts::private_selection::plan_top_to_hand_and_rest(
                    self.domain.subjects(),
                    &selected,
                    *take,
                    *rest,
                )?;
                let chosen_moves = planned
                    .to_hand
                    .into_iter()
                    .map(|object| chosen(object, Placement::Hand, false))
                    .collect();
                let (put_bottom, put_graveyard) = match planned.rest_destination {
                    LibraryRestDestination::Bottom => (planned.rest, Vec::new()),
                    LibraryRestDestination::Graveyard => (
                        Vec::new(),
                        planned
                            .rest
                            .into_iter()
                            .map(|object| chosen(object, Placement::Graveyard, false))
                            .collect(),
                    ),
                };
                Ok(AcceptedPrivateChoice::SelectTopAndRest {
                    chosen: chosen_moves,
                    keep_top: Vec::new(),
                    put_bottom,
                    put_graveyard,
                })
            }
            PrivateOperand::Library(LibrarySelection::TopFilteredToHandAndRest {
                rest,
                selected_reveal,
                public_reveal,
                ..
            }) => {
                let mut seen = BTreeSet::new();
                for &object in &selected {
                    if !self.domain.subjects().contains(&object) || !seen.insert(object) {
                        return Err(Error::new(
                            ErrorCode::InvalidSelection,
                            "selected filtered library card is duplicate or outside inspected domain",
                        ));
                    }
                }
                let chosen_moves = selected
                    .iter()
                    .copied()
                    .map(|object| {
                        chosen(object, Placement::Hand, *selected_reveal && !*public_reveal)
                    })
                    .collect();
                let remaining: Vec<ObjectRef> = self
                    .domain
                    .subjects()
                    .iter()
                    .copied()
                    .filter(|object| !seen.contains(object))
                    .collect();
                let (put_bottom, put_graveyard) = match *rest {
                    LibraryRestDestination::Bottom => (remaining, Vec::new()),
                    LibraryRestDestination::Graveyard => (
                        Vec::new(),
                        remaining
                            .into_iter()
                            .map(|object| chosen(object, Placement::Graveyard, false))
                            .collect(),
                    ),
                };
                Ok(AcceptedPrivateChoice::SelectTopAndRest {
                    chosen: chosen_moves,
                    keep_top: Vec::new(),
                    put_bottom,
                    put_graveyard,
                })
            }
            PrivateOperand::Library(LibrarySelection::TopAllMatchingToHandAndRest {
                rest, ..
            }) => {
                let mut seen = BTreeSet::new();
                for &object in &selected {
                    if !self.domain.subjects().contains(&object) || !seen.insert(object) {
                        return Err(Error::new(
                            ErrorCode::InvalidSelection,
                            "selected matching library card is duplicate or outside inspected domain",
                        ));
                    }
                }
                let chosen_moves = selected
                    .iter()
                    .copied()
                    .map(|object| chosen(object, Placement::Hand, false))
                    .collect();
                let remaining: Vec<ObjectRef> = self
                    .domain
                    .subjects()
                    .iter()
                    .copied()
                    .filter(|object| !seen.contains(object))
                    .collect();
                let (put_bottom, put_graveyard) = match *rest {
                    LibraryRestDestination::Bottom => (remaining, Vec::new()),
                    LibraryRestDestination::Graveyard => (
                        Vec::new(),
                        remaining
                            .into_iter()
                            .map(|object| chosen(object, Placement::Graveyard, false))
                            .collect(),
                    ),
                };
                Ok(AcceptedPrivateChoice::SelectTopAndRest {
                    chosen: chosen_moves,
                    keep_top: Vec::new(),
                    put_bottom,
                    put_graveyard,
                })
            }
            PrivateOperand::Library(LibrarySelection::TopOptionalSlotsToHandAndRest {
                rest,
                selected_reveal,
                public_reveal,
                ..
            }) => {
                let mut seen = BTreeSet::new();
                for &object in &selected {
                    if !self.domain.subjects().contains(&object) || !seen.insert(object) {
                        return Err(Error::new(
                            ErrorCode::InvalidSelection,
                            "selected slot library card is duplicate or outside inspected domain",
                        ));
                    }
                }
                let chosen_moves = selected
                    .iter()
                    .copied()
                    .map(|object| {
                        chosen(object, Placement::Hand, *selected_reveal && !*public_reveal)
                    })
                    .collect();
                let remaining: Vec<ObjectRef> = self
                    .domain
                    .subjects()
                    .iter()
                    .copied()
                    .filter(|object| !seen.contains(object))
                    .collect();
                let (put_bottom, put_graveyard) = match *rest {
                    LibraryRestDestination::Bottom => (remaining, Vec::new()),
                    LibraryRestDestination::Graveyard => (
                        Vec::new(),
                        remaining
                            .into_iter()
                            .map(|object| chosen(object, Placement::Graveyard, false))
                            .collect(),
                    ),
                };
                Ok(AcceptedPrivateChoice::SelectTopAndRest {
                    chosen: chosen_moves,
                    keep_top: Vec::new(),
                    put_bottom,
                    put_graveyard,
                })
            }
            PrivateOperand::Library(LibrarySelection::TopToHandAndTop {
                take_hand, rest, ..
            }) => {
                let mut seen = BTreeSet::new();
                for &object in &selected {
                    if !self.domain.subjects().contains(&object) || !seen.insert(object) {
                        return Err(Error::new(
                            ErrorCode::InvalidSelection,
                            "selected library card is duplicate or outside inspected domain",
                        ));
                    }
                }
                let hand_count = selected.len().min(usize::from(*take_hand));
                let chosen_moves = selected[..hand_count]
                    .iter()
                    .copied()
                    .map(|object| chosen(object, Placement::Hand, false))
                    .collect();
                let keep_top = selected[hand_count..].to_vec();
                let remaining: Vec<ObjectRef> = self
                    .domain
                    .subjects()
                    .iter()
                    .copied()
                    .filter(|object| !seen.contains(object))
                    .collect();
                let (put_bottom, put_graveyard) = match *rest {
                    LibraryRestDestination::Bottom => (remaining, Vec::new()),
                    LibraryRestDestination::Graveyard => (
                        Vec::new(),
                        remaining
                            .into_iter()
                            .map(|object| chosen(object, Placement::Graveyard, false))
                            .collect(),
                    ),
                };
                Ok(AcceptedPrivateChoice::SelectTopAndRest {
                    chosen: chosen_moves,
                    keep_top,
                    put_bottom,
                    put_graveyard,
                })
            }
            PrivateOperand::Library(LibrarySelection::RevealTopCreatureToHandOtherwiseMayGraveyard) =>
                Err(invalid_state("public top creature plan requires current characteristics")),
            PrivateOperand::Library(LibrarySelection::TopLandTappedOtherwiseHand) => {
                let [top] = self.domain.subjects() else {
                    return Err(invalid_state("top land choice has lost its exact single-card window"));
                };
                let move_card = match selected.as_slice() {
                    [] => chosen(*top, Placement::Hand, false),
                    [reference] if reference == top => chosen(*top, Placement::BattlefieldTapped, false),
                    _ => return Err(Error::new(ErrorCode::InvalidSelection, "top land selection is outside its look")),
                };
                Ok(AcceptedPrivateChoice::SelectTop { chosen: Some(move_card), put_bottom: Vec::new() })
            }
            PrivateOperand::Library(LibrarySelection::TopLandTapped | LibrarySelection::TopLand
                | LibrarySelection::TopLandTappedOrBottom) => {
                if selected.len() > 1 || selected.iter().any(|card| !self.domain.subjects().contains(card)) {
                    return Err(Error::new(ErrorCode::InvalidSelection, "land outside inspected top"));
                }
                Ok(AcceptedPrivateChoice::SelectTopAndRest {
                    chosen: selected.into_iter().map(|card| chosen(card, if matches!(
                        self.operand, PrivateOperand::Library(LibrarySelection::TopLand)
                    ) { Placement::Battlefield } else { Placement::BattlefieldTapped }, false)).collect(),
                    keep_top: Vec::new(),
                    put_bottom: Vec::new(),
                    put_graveyard: Vec::new(),
                })
            }
            PrivateOperand::Library(LibrarySelection::TopOptionalGraveyard {
                selected_reveal,
                ..
            }) => {
                let mut seen = BTreeSet::new();
                for &object in &selected {
                    if !self.domain.subjects().contains(&object) || !seen.insert(object) {
                        return Err(Error::new(
                            ErrorCode::InvalidSelection,
                            "selected graveyard library card is duplicate or outside inspected domain",
                        ));
                    }
                }
                let put_graveyard = selected
                    .iter()
                    .copied()
                    .map(|object| chosen(object, Placement::Graveyard, *selected_reveal))
                    .collect();
                let keep_top = self
                    .domain
                    .subjects()
                    .iter()
                    .copied()
                    .filter(|object| !seen.contains(object))
                    .collect();
                Ok(AcceptedPrivateChoice::SelectTopAndRest {
                    chosen: Vec::new(),
                    keep_top,
                    put_bottom: Vec::new(),
                    put_graveyard,
                })
            }
            PrivateOperand::Library(LibrarySelection::SearchLand { search }) => {
                let moves = selected
                    .into_iter()
                    .enumerate()
                    .map(|(index, object)| search_move(object, search.placement, index))
                    .collect();
                Ok(AcceptedPrivateChoice::Search(moves))
            }
            PrivateOperand::Library(LibrarySelection::SearchLibrary {
                destination,
                reveal,
                ordered,
                ..
            }) => {
                // Ordered LibraryTop is committed in place before planning.
                // Split searches instead move each selection in its authored role.
                if *ordered != destination.is_split() {
                    return Err(invalid_state("zone search ordering must match a split destination"));
                }
                let moves = selected
                    .into_iter()
                    .enumerate()
                    .map(|(index, object)| {
                        let placement = search_destination_placement(destination.for_ordinal(index));
                        chosen(object, placement, *reveal)
                    })
                    .collect();
                Ok(AcceptedPrivateChoice::Search(moves))
            }
            PrivateOperand::Library(LibrarySelection::SearchTargetedLibrary {
                destination,
                reveal,
                ..
            }) => {
                let placement = search_destination_placement(*destination);
                let moves = selected
                    .into_iter()
                    .map(|object| chosen(object, placement, *reveal))
                    .collect();
                Ok(AcceptedPrivateChoice::Search(moves))
            }
            PrivateOperand::Hand(HandSelection::RecruitDiscard { .. })
            | PrivateOperand::Hand(HandSelection::Discard { .. }) => Ok(AcceptedPrivateChoice::Hand(
                selected
                    .into_iter()
                    .map(|object| chosen(object, Placement::GraveyardAsDiscard, false))
                    .collect(),
            )),
            PrivateOperand::Hand(HandSelection::DiscardAll) => {
                let cards = crate::game::artifacts::private_selection::plan_discard_all(
                    self.domain.subjects(),
                    &selected,
                )?;
                Ok(AcceptedPrivateChoice::Hand(
                    cards
                        .into_iter()
                        .map(|object| chosen(object, Placement::GraveyardAsDiscard, false))
                        .collect(),
                ))
            }
            PrivateOperand::Hand(HandSelection::PutLandTapped
                | HandSelection::PutLandCountBoundedPermanentTapped) => Ok(AcceptedPrivateChoice::Hand(
                selected
                    .into_iter()
                    .map(|object| chosen(object, Placement::BattlefieldTapped, false))
                    .collect(),
            )),
            PrivateOperand::Hand(HandSelection::PutLand
                | HandSelection::PutLandWithSubtypeLife { .. }) => Ok(AcceptedPrivateChoice::Hand(
                selected
                    .into_iter()
                    .map(|object| chosen(object, Placement::Battlefield, false))
                    .collect(),
            )),
            PrivateOperand::Hand(
                hand @ (HandSelection::PutCreatures { .. }
                    | HandSelection::PutCreatureAndLand
                    | HandSelection::PutUpToTwoLandsTapped),
            ) => {
                let placement = if matches!(hand, HandSelection::PutUpToTwoLandsTapped) {
                    Placement::BattlefieldTapped
                } else {
                    Placement::Battlefield
                };
                Ok(AcceptedPrivateChoice::Hand(
                    selected.into_iter().map(|object| chosen(object, placement, false)).collect(),
                ))
            }
            PrivateOperand::Hand(HandSelection::PutCreatureOrSpacecraftWithLandCounters) => {
                Ok(AcceptedPrivateChoice::Hand(selected.into_iter()
                    .map(|object| chosen(object, Placement::BattlefieldWithLandCounters, false))
                    .collect()))
            }
            PrivateOperand::Hand(HandSelection::PutCard { tapped, .. }
                | HandSelection::PutFilteredCards { tapped, .. }) => {
                let placement = if *tapped {
                    Placement::BattlefieldTapped
                } else {
                    Placement::Battlefield
                };
                Ok(AcceptedPrivateChoice::Hand(
                    selected
                        .into_iter()
                        .map(|object| chosen(object, placement, false))
                        .collect(),
                ))
            }
            PrivateOperand::Hand(HandSelection::PutAttacking { .. }) =>
                Ok(AcceptedPrivateChoice::Hand(selected.into_iter().map(|object|
                    chosen(object,Placement::BattlefieldTapped,false)).collect())),
            PrivateOperand::Hand(HandSelection::ShuffleSelectedThenDraw) =>
                Ok(AcceptedPrivateChoice::Hand(selected.into_iter()
                    .map(|object| chosen(object, Placement::LibraryTop, false)).collect())),
            PrivateOperand::Hand(HandSelection::BottomThenDraw { .. }) => {
                Ok(AcceptedPrivateChoice::Hand(selected.into_iter().rev()
                    .map(|object| chosen(object, Placement::LibraryBottom, false))
                    .collect()))
            }
            PrivateOperand::Hand(HandSelection::PutCardBack { count, shuffle }) => {
                let cards = crate::game::artifacts::private_selection::plan_put_to_library_top(
                    self.domain.subjects(), &selected, *count,
                )?;
                // The first selected card is nearest the bottom edge. Each
                // bottom insertion occurs at index zero, so propose it last.
                let placement = if *shuffle { Placement::LibraryTop } else { Placement::LibraryBottom };
                Ok(AcceptedPrivateChoice::Hand(cards.into_iter().rev()
                    .map(|object| chosen(object, placement, false)).collect()))
            }
            PrivateOperand::Hand(HandSelection::PutCardToLibraryTop { count }) => {
                let cards = crate::game::artifacts::private_selection::plan_put_to_library_top(
                    self.domain.subjects(),
                    &selected,
                    *count,
                )?;
                // `selected[0]` is drawn first (top of library), and zone moves
                // push into `library` in order, so reverse before proposing.
                Ok(AcceptedPrivateChoice::Hand(
                    cards
                        .into_iter()
                        .rev()
                        .map(|object| chosen(object, Placement::LibraryTop, false))
                        .collect(),
                ))
            }
            PrivateOperand::VariableSelection {
                selected_destination,
                entry_tapped,
                public_reveal,
                selected_reveal,
                remainder_destination,
                selection_policy,
                ..
            } => {
                let mut seen = BTreeSet::new();
                for &object in &selected {
                    if !self.domain.subjects().contains(&object) || !seen.insert(object) {
                        return Err(Error::new(
                            ErrorCode::InvalidSelection,
                            "selected variable library card is duplicate or outside frozen window",
                        ));
                    }
                }
                let reveal_selected = *selected_reveal && !*public_reveal;
                let (chosen_moves, keep_top) = match selected_destination {
                    VariableSelectedDestination::LibraryTop => (Vec::new(), selected),
                    VariableSelectedDestination::Hand => (
                        selected
                            .into_iter()
                            .map(|object| chosen(object, Placement::Hand, reveal_selected))
                            .collect(),
                        Vec::new(),
                    ),
                    VariableSelectedDestination::Battlefield => {
                        let placement = if *entry_tapped {
                            Placement::BattlefieldTapped
                        } else {
                            Placement::Battlefield
                        };
                        (
                            selected
                                .into_iter()
                                .map(|object| chosen(object, placement, reveal_selected))
                                .collect(),
                            Vec::new(),
                        )
                    }
                };
                let remaining: Vec<ObjectRef> = self
                    .domain
                    .subjects()
                    .iter()
                    .copied()
                    .filter(|object| !seen.contains(object))
                    .collect();
                if matches!(selection_policy,
                    VariableSelectionPolicy::UpToSourceChosenCreatureType { keep_remainder_top: true })
                {
                    return Ok(AcceptedPrivateChoice::SelectTopAndRest {
                        chosen: chosen_moves, keep_top: remaining,
                        put_bottom: Vec::new(), put_graveyard: Vec::new(),
                    });
                }
                let (put_bottom, put_graveyard) = match remainder_destination {
                    LibraryRestDestination::Bottom => (remaining, Vec::new()),
                    LibraryRestDestination::Graveyard => (
                        Vec::new(),
                        remaining
                            .into_iter()
                            .map(|object| chosen(object, Placement::Graveyard, false))
                            .collect(),
                    ),
                };
                Ok(AcceptedPrivateChoice::SelectTopAndRest {
                    chosen: chosen_moves,
                    keep_top,
                    put_bottom,
                    put_graveyard,
                })
            }
        }
    }
}

fn shuffle_objects(
    state: &mut State,
    entry: &StackEntry,
    stream: &str,
    objects: &mut [ObjectRef],
) -> Result<(), Error> {
    if objects.len() <= 1 {
        return Ok(());
    }
    for i in (1..objects.len()).rev() {
        let upper = u64::try_from(i + 1)
            .map_err(|_| invalid_state("library remainder shuffle range exceeds u64"))?;
        let j = state
            .random_below(Some(stream), upper)
            .map_err(|error| effect_error(entry, error))?;
        let j = usize::try_from(j)
            .map_err(|_| invalid_state("library remainder shuffle index exceeds usize"))?;
        objects.swap(i, j);
    }
    Ok(())
}

pub(super) fn insert_distinct_name(names: &mut BTreeSet<String>, name: &str) -> bool {
    let parts = name.split(" // ").map(str::to_lowercase).collect::<Vec<_>>();
    if parts.iter().any(|part| names.contains(part)) {
        return false;
    }
    names.extend(parts);
    true
}

fn qualified_library_result(
    rule: &LibrarySearchRule, definition: &CardDefinition, name: &str,
    power: Option<i32>, toughness: Option<i32>,
) -> bool {
    use crate::game::artifacts::{AbilityKind, ActivationResult};
    match rule {
        LibrarySearchRule::DistinctDragonsExcept { name: excluded } =>
            !name.split(" // ").any(|part| part.eq_ignore_ascii_case(excluded)),
        LibrarySearchRule::CreaturePowerAtMostTwo => power.is_some_and(|n| n <= 2),
        LibrarySearchRule::CreatureToughnessAtMostTwo => toughness.is_some_and(|n| n <= 2),
        LibrarySearchRule::CreaturePowerOrToughnessAtLeastSix =>
            power.is_some_and(|n| n >= 6) || toughness.is_some_and(|n| n >= 6),
        LibrarySearchRule::ManaArtifactOrBasicLand =>
            (definition.basic && definition.has_type(CardType::Land))
                || (definition.has_type(CardType::Artifact) && definition.abilities.iter().any(|a| match &a.kind {
                    AbilityKind::Activated { activation } => matches!(activation.result, ActivationResult::Mana(_)),
                    AbilityKind::ImmediateManaRider { .. } => true,
                    _ => false,
                })),
        _ => true,
    }
}

fn conditional_placement(
    rule: &LibrarySearchRule, land: bool, mana_value: Option<u32>, behind: bool,
) -> Result<Placement, Error> {
    let battlefield = match rule {
        LibrarySearchRule::LandTappedOtherwiseCreatureToHand => land,
        LibrarySearchRule::BasicPlainsTappedIfBehind => behind,
        LibrarySearchRule::SmallArtifactToBattlefield => {
            return Ok(if mana_value.ok_or_else(|| invalid_state("missing artifact mana value"))? <= 2 {
                Placement::Battlefield
            } else { Placement::Hand });
        }
        _ => return Err(invalid_state("unexpected conditional placement rule")),
    };
    Ok(if battlefield { Placement::BattlefieldTapped } else { Placement::Hand })
}

fn search_destination_placement(destination: LibrarySearchDestination) -> Placement {
    match destination {
        LibrarySearchDestination::FirstTappedRestHand
        | LibrarySearchDestination::FirstTwoTappedRestHand
        | LibrarySearchDestination::FirstHandRestGraveyard => unreachable!("split search requires ordinal"),
        LibrarySearchDestination::Hand => Placement::Hand,
        LibrarySearchDestination::Battlefield => Placement::Battlefield,
        LibrarySearchDestination::BattlefieldTapped => Placement::BattlefieldTapped,
        LibrarySearchDestination::Graveyard => Placement::Graveyard,
        LibrarySearchDestination::Exile => Placement::Exile,
        LibrarySearchDestination::LibraryTop => Placement::LibraryTop,
        LibrarySearchDestination::LibraryThird => Placement::LibraryThird,
    }
}

fn search_move(object: ObjectRef, placement: LandPlacement, ordinal: usize) -> ChosenMove {
    let (zone, enters_tapped, reveal) = placement.destination_for_ordinal(ordinal);
    let placement = match (zone, enters_tapped) {
        (Zone::Battlefield, true) => Placement::BattlefieldTapped,
        (Zone::Battlefield, false) => Placement::Battlefield,
        (Zone::Hand, false) => Placement::Hand,
        _ => unreachable!("LandPlacement::destination_for_ordinal only returns Hand or Battlefield"),
    };
    ChosenMove {
        object,
        placement,
        reveal,
    }
}

impl Placement {
    pub(crate) fn zone(self) -> Zone {
        match self {
            Self::Hand => Zone::Hand,
            Self::Battlefield | Self::BattlefieldTapped | Self::BattlefieldWithLandCounters => Zone::Battlefield,
            Self::GraveyardAsDiscard | Self::Graveyard => Zone::Graveyard,
            Self::Exile => Zone::Exile,
            Self::LibraryTop | Self::LibraryThird | Self::LibraryBottom => Zone::Library,
        }
    }
}

pub(crate) struct AuthorizedPrivatePrompt {
    pub owner: SeatId,
    pub operand: PrivateOperand,
    pub ordered: bool,
    pub observed: Vec<ObjectRef>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct PrivateMove {
    request: PrivateChoice,
    selected: Vec<ObjectRef>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    bottom_order: Vec<ObjectRef>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    approval: Option<crate::game::scheduler::NativeDecisionReceipt>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    search_placement: Option<crate::game::events::EventId>,
    continuation: crate::game::events::ZoneContinuation,
}

impl PrivateChoice {
    pub(super) fn prompt(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        viewer: SeatId,
    ) -> Result<AuthorizedPrivatePrompt, Error> {
        let observed = self.authorized_inspection(state, catalog, entry, viewer)?;
        Ok(AuthorizedPrivatePrompt {
            owner: self.domain.owner(),
            operand: self.operand.clone(),
            ordered: self
                .operand
                .bounds_with_max(
                    self.eligible(state, catalog, entry)?.len(),
                    self.resolved_max_count,
                )
                .ordered,
            observed,
        })
    }

    pub(super) fn expose_look(&self, state: &mut State, entry: &StackEntry) -> Result<(), Error> {
        if matches!(&self.operand, PrivateOperand::Library(LibrarySelection::RevealTopCreatureToHandOtherwiseMayGraveyard)) {
            let revealed = crate::game::events::reveal_public_library_top_caused(
                state, self.domain.owner(), super::cause(entry),
            ).map_err(|error| effect_error(entry, error))?;
            if revealed.as_ref().map(|receipt| receipt.object()) != self.domain.subjects().first().copied() {
                return Err(invalid_state("revealed card differs from the inspected top"));
            }
            return Ok(());
        }
        if !is_library_search_operand(&self.operand)
            && let PrivateZoneScope::LibraryTop { requested } = self.domain.scope()
        {
            state
                .begin_scry_knowledge(self.actor(), requested, self.domain.subjects())
                .map_err(|error| effect_error(entry, error))?;
        }
        if matches!(
            &self.operand,
            PrivateOperand::Library(
                LibrarySelection::TopFilteredToHandAndRest {
                    public_reveal: true,
                    ..
                } | LibrarySelection::TopAllMatchingToHandAndRest {
                    public_reveal: true,
                    ..
                } | LibrarySelection::TopOptionalSlotsToHandAndRest {
                    public_reveal: true,
                    ..
                }
            ) | PrivateOperand::VariableSelection {
                public_reveal: true,
                ..
            }
        ) {
            crate::game::events::publish_selected_library_reveal(
                state,
                self.domain.owner(),
                self.domain.subjects(),
                super::cause(entry),
            )
            .map_err(|error| effect_error(entry, error))?;
        }
        Ok(())
    }

    pub(super) fn needs_choice(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<bool, Error> {
        if is_library_search_operand(&self.operand) {
            return Ok(
                evaluate_search_decision(state, catalog, entry, self.actor())?
                    != super::static_permissions::LibrarySearchDecision::Prohibited,
            );
        }
        if matches!(self.operand, PrivateOperand::Library(LibrarySelection::TopLandTappedOrBottom)) {
            return Ok(!self.domain.subjects().is_empty());
        }
        if self.uses_random_match() {
            return Ok(false);
        }
        let options = self.eligible(state, catalog, entry)?;
        Ok(!options.is_empty()
            || self.domain.scope() == PrivateZoneScope::Library
            || (self.orders_bottom() && !self.domain.subjects().is_empty()))
    }

    /// These mandatory searches carry a separate shuffle instruction even
    /// when a restriction prevents looking at the library altogether.
    pub(super) fn requires_prohibited_shuffle(&self) -> bool {
        if let PrivateOperand::Library(selection) = &self.operand {
            if self.search_rule().is_some_and(|rule| rule.paid_sacrifice_type().is_some()
                || matches!(rule, LibrarySearchRule::BasicLandTappedThenUntapIfFour
                    | LibrarySearchRule::PairedForestAndPlains | LibrarySearchRule::TwoBasicLandsWithSharedType
                    | LibrarySearchRule::CreatureCohortManaValueAtMostSix
                    | LibrarySearchRule::ManaValueByControlledLands | LibrarySearchRule::ManaValueByBlackDevotion
                    | LibrarySearchRule::LegendaryPermanentBelowSourcePower
                    | LibrarySearchRule::PermanentSubtypeToGraveyardThenSourceCopies { .. }
                    | LibrarySearchRule::ColorSharedWithLegendaryCreature
                    | LibrarySearchRule::RevealedCreatureToHandOrGraveyard
                    | LibrarySearchRule::PlainsTappedOrHandIfBehind))
            {
                return true;
            }
            if selection.is_opponent_battlefield_search() || matches!(selection,
                LibrarySelection::SearchTargetedLibrary { destination: LibrarySearchDestination::LibraryTop, .. }
            ) || matches!(selection,
                LibrarySelection::SearchLibrary { filter, max_count, destination, .. }
                    if filter.mana_value_at_most_announced_x
                        || (*max_count == u16::MAX && *destination == LibrarySearchDestination::Exile)
            ) {
                return true;
            }
        }
        matches!(&self.operand, PrivateOperand::Library(
            LibrarySelection::SearchLibrary { max_count_expr: Some(_), .. }
            | LibrarySelection::SearchLibrary { ordered: true, .. }
            | LibrarySelection::SearchLibrary { exile_free_cast_this_turn: true, .. }
        ))
    }

    pub(super) fn commit_prohibited_shuffle(
        &self, state: &mut State, catalog: &Catalog, entry: &StackEntry,
    ) -> Result<super::EffectProgress, Error> {
        use crate::game::events;
        self.validate(state, catalog, entry)?;
        if (!self.requires_prohibited_shuffle()
            && !super::source_sacrifice_search_payload(state, catalog, entry)?)
            || self.needs_choice(state, catalog, entry)?
            || !self.domain.subjects().is_empty()
        {
            return Err(invalid_state("shuffle-only search requires a prohibited search"));
        }
        let owner = self.domain.owner();
        let cause = super::cause(entry);
        events::shuffle_library_for_effect(state, owner, cause)
            .map_err(|error| effect_error(entry, error))?;
        events::publish_library_result(state, catalog, events::CommittedLibraryAction {
            actor: self.actor(), library_owner: owner,
            kind: events::LibraryActionKind::Search { searched: false, moved: 0, shuffled: true },
            cause,
        }).map_err(|error| effect_error(entry, error))?;
        Ok(super::completed(true))
    }

    pub(super) fn has_nonempty_variable_window(&self) -> bool {
        matches!(self.operand,
            PrivateOperand::VariableSelection { .. }
            | PrivateOperand::Library(LibrarySelection::TopLandTappedOtherwiseHand
                | LibrarySelection::RevealTopCreatureToHandOtherwiseMayGraveyard))
            && !self.domain.subjects().is_empty()
    }

    fn uses_random_match(&self) -> bool {
        matches!(self.operand, PrivateOperand::VariableSelection {
            selection_policy: VariableSelectionPolicy::RandomMatching, ..
        })
    }

    fn random_match_stream(&self) -> String {
        format!("random-library-window:{}", self.stack.0)
    }

    fn validate_random_match(
        &self, state: &State, catalog: &Catalog, entry: &StackEntry, selected: &[ObjectRef],
    ) -> Result<(), Error> {
        let offered = self.eligible(state, catalog, entry)?;
        let stream = self.random_match_stream();
        if offered.is_empty() {
            if selected.is_empty() && state.rng_position(Some(&stream)) == 0 {
                return Ok(());
            }
        } else {
            let (index, position) = state.first_random_draw_for_stream(&stream, offered.len() as u64)
                .map_err(|error| effect_error(entry, error))?;
            if selected == [offered[index as usize]] && state.rng_position(Some(&stream)) == position {
                return Ok(());
            }
        }
        Err(invalid_state("held random library selection differs from its authored draw"))
    }

    /// Resolve a random or unmatched window without a player selection.
    pub(super) fn commit_empty_remainder(
        self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<super::EffectProgress, Error> {
        use crate::game::events;
        self.validate(state, catalog, entry)?;
        let offered = self.eligible(state, catalog, entry)?;
        if !self.has_nonempty_variable_window() || self.orders_bottom()
            || (!offered.is_empty() && !self.uses_random_match())
        {
            return Err(invalid_state("automatic remainder needs its unmatched or random window"));
        }
        let selected = if offered.is_empty() {
            Vec::new()
        } else {
            let stream = self.random_match_stream();
            if state.rng_position(Some(&stream)) != 0 {
                return Err(invalid_state("random window already committed its choice"));
            }
            let index = state.random_below(Some(&stream), offered.len() as u64)
                .map_err(|error| effect_error(entry, error))?;
            vec![offered[index as usize]]
        };
        let plan = self.checked_plan(state, catalog, selected.clone())?;
        let (proposals, options, revealed) = self.checked_zone_proposals(state, catalog, entry, &plan)?;
        events::publish_selected_library_reveal(
            state,
            self.domain.owner(),
            &revealed,
            super::cause(entry),
        )
        .map_err(|error| effect_error(entry, error))?;
        let progress = events::prepare_zone_with_options(state, catalog, proposals, options)
            .map_err(|error| effect_error(entry, error))?;
        self.complete_move(state, catalog, entry, selected, plan, progress, None, None)
    }

    pub(super) fn commit_reply(
        self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        grant: crate::game::scheduler::NativeDecisionReceipt,
    ) -> Result<super::EffectProgress, Error> {
        use crate::game::events;
        if is_library_search_operand(&self.operand)
            && evaluate_search_decision(state, catalog, entry, self.actor())?
                == super::static_permissions::LibrarySearchDecision::Prohibited
        {
            return Ok(super::completed(false));
        }
        let cards = Selection {
            choices: selection.choices.iter()
                .filter(|input| input.slot != "library_search_destination"
                    && self.remainder_order_slot_id() != Some(input.slot.as_str())
                    && input.slot != arrival_hand::ATTACK_AIM).cloned().collect(),
        };
        let selected = if matches!(self.operand, PrivateOperand::Library(LibrarySelection::TopLandTappedOrBottom)) {
            self.validate(state,catalog,entry)?;
            let [top] = self.domain.subjects() else { return Err(invalid_state("private land look lost its top")); };
            let [input] = selection.choices.as_slice() else { return Err(Error::new(ErrorCode::InvalidSelection,"choose one top-card destination")); };
            let [ChoiceValue::Option { id }] = input.values.as_slice() else {
                return Err(Error::new(ErrorCode::InvalidSelection,"choose a destination for the inspected top"));
            };
            let slot = self.slot(state,catalog,entry)?;
            if input.slot != slot.id || !slot.options.iter().any(|value| value == &input.values[0]) {
                return Err(Error::new(ErrorCode::InvalidSelection,"the inspected top cannot use that destination"));
            }
            match id.as_str() {
                "bottom" => {
                    state.finish_scry(self.actor(),1,self.domain.subjects(),&[],&[*top])
                        .map_err(|error| effect_error(entry,error))?;
                    return Ok(super::completed(true));
                }
                "keep" => return Ok(super::completed(false)),
                "battlefield_tapped" => vec![*top],
                _ => return Err(invalid_state("private land choice has an unknown destination")),
            }
        } else {
            self.read_selection(state, catalog, entry, &cards)?
        };
        let mut attack_slots=selection.choices.iter().filter(|input| input.slot==arrival_hand::ATTACK_AIM);
        let attack=attack_slots.next();
        if attack_slots.next().is_some() { return Err(Error::new(ErrorCode::InvalidSelection,"duplicate attack aim")); }
        if matches!(self.operand, PrivateOperand::Hand(HandSelection::PutAttacking { .. })) {
            arrival_hand::capture_aim(state,catalog,entry,&selected,attack)?;
            if selected.is_empty() {return Ok(super::completed(false));}
        } else if attack.is_some() {return Err(Error::new(ErrorCode::InvalidSelection,"unexpected entry aim"));}
        let search_destination = self.search_destination(state, catalog, selected.len(), selection)?;
        if selected.is_empty() && matches!(&self.operand,PrivateOperand::Hand(HandSelection::ShuffleSelectedThenDraw)) {
            events::shuffle_library_for_effect(state,self.actor(),super::cause(entry))
                .map_err(|error|effect_error(entry,error))?;
            return Ok(super::completed(true));
        }
        if selected.is_empty()
            && matches!(&self.operand, PrivateOperand::Library(LibrarySelection::RevealTopCreatureToHandOtherwiseMayGraveyard))
            && !self.eligible(state, catalog, entry)?.is_empty()
        {
            // The noncreature was publicly revealed already. Declining keeps it
            // as the same top object and creates no zone or ordering event.
            return Ok(super::completed(false));
        }
        if selected.is_empty()
            && let PrivateOperand::Hand(HandSelection::BottomThenDraw { draw_offset, .. }) = self.operand
        {
            return super::draws::start(state, catalog, entry, self.actor(), u32::from(draw_offset));
        }
        if let PrivateOperand::Library(
            LibrarySelection::SearchLibrary {
                destination: LibrarySearchDestination::LibraryTop, ordered: true, reveal, ..
            } | LibrarySelection::SearchTargetedLibrary {
                destination: LibrarySearchDestination::LibraryTop, reveal, ..
            },
        ) = &self.operand
        {
            let owner = self.domain.owner();
            let cause = super::cause(entry);
            if *reveal {
                // The chosen order remains private. Publish the set in stable
                // object order before the shuffle, not the submitted draw order.
                let mut visible = selected.clone();
                visible.sort_unstable();
                events::publish_selected_library_reveal(state, owner, &visible, cause)
                    .map_err(|error| effect_error(entry, error))?;
            }
            events::shuffle_library_below_selection(state, owner, cause, &selected)
                .map_err(|error| effect_error(entry, error))?;
            events::publish_library_result(state, catalog, events::CommittedLibraryAction {
                actor: self.actor(),
                library_owner: owner,
                kind: events::LibraryActionKind::Search {
                    searched: true,
                    moved: u32::try_from(selected.len())
                        .map_err(|_| invalid_state("ordered search exceeds its checked bound"))?,
                    shuffled: true,
                },
                cause,
            }).map_err(|error| effect_error(entry, error))?;
            return Ok(super::completed(true));
        }
        if selected.is_empty() && matches!(self.operand, PrivateOperand::Library(LibrarySelection::TopLandTapped | LibrarySelection::TopLand)) {
            // The look has been recorded. Declining leaves the same incarnation on top.
            return Ok(super::completed(false));
        }
        if selected.is_empty()
            && matches!(&self.operand, PrivateOperand::Hand(hand)
                if hand.is_collection() || matches!(hand, HandSelection::PutFilteredCards { .. }))
        {
            return Ok(super::completed(false));
        }
        let mut plan = self.checked_plan(state, catalog, selected.clone())?;
        let mut accepted_objects = selected.clone();
        if let Some(slot) = self.remainder_order_slot_id() {
            let remainder = Selection {
                choices: selection.choices.iter()
                    .filter(|input| input.slot == slot).cloned().collect(),
            };
            let candidates = self.remainder_objects(&plan)?;
            let order = replies::decode_library_remainder_order(&remainder, slot, &candidates)?;
            accepted_objects.extend_from_slice(&order);
            self.apply_remainder_order(&mut plan, &order)?;
        }
        if let Some(destination) = search_destination {
            Self::apply_search_destination(&mut plan, destination)?;
        }
        if let AcceptedPrivateChoice::OrderedTop(order) = plan {
            let PrivateZoneScope::LibraryTop { requested } = self.domain.scope() else {
                return Err(invalid_state("ordered response has lost its looked prefix"));
            };
            state
                .finish_scry(self.actor(), requested, self.domain.subjects(), &order, &[])
                .map_err(|error| effect_error(entry, error))?;
            return Ok(super::completed(true));
        }
        let shuffle_before_placement = matches!(
            &self.operand,
            PrivateOperand::Library(LibrarySelection::SearchLibrary { destination, .. })
                if destination.shuffles_before_placement()
        );
        if shuffle_before_placement {
            if catalog.schema_version() >= 5 {
                events::shuffle_library_for_effect(state, self.domain.owner(), super::cause(entry))
                    .map_err(|error| effect_error(entry, error))?;
            } else {
                state
                    .shuffle_library(self.domain.owner())
                    .map_err(|error| effect_error(entry, error))?;
            }
        }
        let (proposals, options, mut revealed) = self.checked_zone_proposals(state, catalog, entry, &plan)?;
        if matches!(self.operand, PrivateOperand::VariableSelection {
            selected_destination: VariableSelectedDestination::LibraryTop,
            selected_reveal: true, public_reveal: false, ..
        }) {
            // A selected card kept on top has no zone proposal of its own.
            revealed.extend_from_slice(&selected);
        }
        events::publish_selected_library_reveal(
            state,
            self.domain.owner(),
            &revealed,
            super::cause(entry),
        )
        .map_err(|error| effect_error(entry, error))?;
        let progress = events::prepare_zone_with_options(state, catalog, proposals, options)
            .map_err(|error| effect_error(entry, error))?;
        let approval = if self.orders_bottom() || search_destination.is_some()
            || matches!(progress, events::ZoneProgress::Awaiting(_))
        {
            Some(grant.seal_effect_objects(state, entry, &self.path, &accepted_objects)?)
        } else {
            None
        };
        let search_placement = if let Some(destination) = search_destination {
            let approval = approval.as_ref().ok_or_else(|| invalid_state("search placement lacks its selected card reply"))?;
            let cause = approval.committed_effect_objects_event(state, entry, &self.path, &selected)?;
            Some(events::emit_caused(state, cause, events::EventKind::Scheduler(
                crate::game::scheduler::SchedulerEvent::LibrarySearchPlacementAccepted {
                    object: selected[0], destination,
                },
            ))?)
        } else {
            None
        };
        self.complete_move(state, catalog, entry, selected, plan, progress, approval, search_placement)
    }

    fn remainder_objects(&self, plan: &AcceptedPrivateChoice) -> Result<Vec<ObjectRef>, Error> {
        let AcceptedPrivateChoice::SelectTopAndRest { put_bottom, put_graveyard, .. } = plan else {
            return Err(invalid_state("ordered library window lost its remainder"));
        };
        if self.remainder_order_slot_id() == Some(replies::LIBRARY_GRAVEYARD_ORDER) {
            Ok(put_graveyard.iter().map(|card| card.object).collect())
        } else {
            Ok(put_bottom.clone())
        }
    }

    fn apply_remainder_order(&self, plan: &mut AcceptedPrivateChoice, order: &[ObjectRef]) -> Result<(), Error> {
        let remaining = self.remainder_objects(plan)?;
        if order.len() != remaining.len() || order.iter().copied().collect::<BTreeSet<_>>()
            != remaining.iter().copied().collect::<BTreeSet<_>>()
        {
            return Err(invalid_state("ordered library window changed its remainder identities"));
        }
        let AcceptedPrivateChoice::SelectTopAndRest { put_bottom, put_graveyard, .. } = plan else {
            return Err(invalid_state("ordered library window lost its remainder plan"));
        };
        if self.remainder_order_slot_id() == Some(replies::LIBRARY_GRAVEYARD_ORDER) {
            put_graveyard.sort_by_key(|card| order.iter().position(|object| *object == card.object));
        } else {
            put_bottom.clear();
            put_bottom.extend_from_slice(order);
        }
        Ok(())
    }

    fn checked_zone_proposals(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        plan: &AcceptedPrivateChoice,
    ) -> Result<(Vec<crate::game::events::ZoneProposal>, crate::game::events::ZoneOptions, Vec<ObjectRef>), Error> {
        let (proposals, mut options, revealed) =
            plan.zone_proposals(state, entry, self.domain.owner(), self.actor())?;
        if matches!(self.operand,PrivateOperand::Hand(HandSelection::PutAttacking { .. }))
            && let [proposal]=proposals.as_slice()
        {
            options.attacking_hand_entry=arrival_hand::checked_aim(state,catalog,entry,proposal.object)?;
        }
        if matches!(self.search_rule(), Some(LibrarySearchRule::PaidCreatureNextManaValueWithCounter)) {
            options.entry_counters.extend(proposals.iter().map(|proposal| crate::game::events::ConditionalEntryCounter {
                object: proposal.object,
                kind: crate::game::artifacts::CounterKind::PlusOnePlusOne,
                count: 1,
                required_type: None, required_subtype: None,
            }));
        }
        if let PrivateOperand::VariableSelection {
            selection_policy: VariableSelectionPolicy::UpToMatchingWithEntryCounters { mana_value_max, count }, ..
        } = self.operand
        {
            for proposal in &proposals {
                let facts = crate::game::layers::current_characteristics(state, catalog, proposal.object)?
                    .ok_or_else(|| invalid_state("selected library entry lacks its prior characteristics"))?;
                if facts.mana_value.is_some_and(|value| value <= u32::from(mana_value_max)) {
                    options.entry_counters.push(crate::game::events::ConditionalEntryCounter {
                        object: proposal.object,
                        kind: crate::game::artifacts::CounterKind::PlusOnePlusOne,
                        count: u32::from(count),
                        required_type: None,
                        required_subtype: None,
                    });
                }
            }
        }
        Ok((proposals, options, revealed))
    }

    fn complete_move(
        self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selected: Vec<ObjectRef>,
        plan: AcceptedPrivateChoice,
        progress: crate::game::events::ZoneProgress,
        approval: Option<crate::game::scheduler::NativeDecisionReceipt>,
        search_placement: Option<crate::game::events::EventId>,
    ) -> Result<super::EffectProgress, Error> {
        use crate::game::events::{self, ZoneProgress};
        let draft = match progress {
            ZoneProgress::Complete(draft) => draft,
            ZoneProgress::Awaiting(continuation) => {
                let resolved_approval = match approval {
                    Some(receipt) => Some(receipt),
                    None if self.uses_random_match() => {
                        self.validate_random_match(state, catalog, entry, &selected)?;
                        None
                    }
                    None if selected.is_empty()
                        && self.has_nonempty_variable_window() =>
                    {
                        None
                    }
                    None => {
                        return Err(invalid_state(
                            "held movement has no consumed private selection",
                        ));
                    }
                };
                let bottom_order = if self.orders_bottom() {
                    self.remainder_objects(&plan)?
                } else {
                    Vec::new()
                };
                return Ok(super::pending_effect(
                    entry,
                    super::PendingInstruction::PrivateMove {
                        request: PrivateMove {
                            request: self,
                            selected,
                            bottom_order,
                            approval: resolved_approval,
                            search_placement,
                            continuation,
                        },
                    },
                ));
            }
        };
        let owner = self.domain.owner();
        let random_remainder = matches!(
            &self.operand,
            PrivateOperand::Library(
                LibrarySelection::TopFilteredToHandAndRest {
                    random_remainder: true,
                    ..
                } | LibrarySelection::TopOptionalSlotsToHandAndRest {
                    random_remainder: true,
                    ..
                }
            ) | PrivateOperand::VariableSelection {
                remainder_order: RemainderOrder::Random,
                ..
            }
        );
        let parcel = match &plan {
            AcceptedPrivateChoice::SelectTop { chosen, put_bottom } => {
                let removals = chosen
                    .iter()
                    .map(|move_card| move_card.object)
                    .collect::<Vec<_>>();
                Some(
                    state
                        .prepare_library_parcel(&self.domain, &removals, &[], put_bottom)
                        .map_err(|error| effect_error(entry, error))?,
                )
            }
            AcceptedPrivateChoice::SelectTopAndRest {
                chosen,
                keep_top,
                put_bottom,
                put_graveyard,
            } => {
                let removals = chosen
                    .iter()
                    .chain(put_graveyard.iter())
                    .map(|move_card| move_card.object)
                    .collect::<Vec<_>>();
                let mut bottom = put_bottom.clone();
                if random_remainder && bottom.len() > 1 {
                    let stream = format!("library-bottom-order:{}", owner.0);
                    shuffle_objects(state, entry, &stream, &mut bottom)?;
                }
                if !keep_top.is_empty() || !bottom.is_empty() {
                    Some(
                        state
                            .prepare_library_parcel(&self.domain, &removals, keep_top, &bottom)
                            .map_err(|error| effect_error(entry, error))?,
                    )
                } else {
                    None
                }
            }
            _ => None,
        };
        let recruit = if let PrivateOperand::Hand(HandSelection::RecruitDiscard { token }) = &self.operand {
            let [object] = selected.as_slice() else {
                return Err(invalid_state("recruit requires one selected hand object"));
            };
            let (_, land) = Self::collection_types(state, catalog, *object)?;
            Some((token.clone(), *object, !land))
        } else {
            None
        };
        let is_discard = matches!(
            self.operand,
            PrivateOperand::Hand(HandSelection::Discard { .. } | HandSelection::DiscardAll | HandSelection::RecruitDiscard { .. })
        );
        let demands = if is_discard {
            selected
                .iter()
                .map(|&object| (object, events::DepartureDemand::default()))
                .collect()
        } else {
            std::collections::BTreeMap::new()
        };
        let arrivals = events::commit_zone_change_with_demands(state, catalog, draft, demands)
            .map_err(|error| effect_error(entry, error))?;
        if matches!(
            &self.operand,
            PrivateOperand::Library(LibrarySelection::SearchLibrary {
                exile_free_cast_this_turn: true,
                ..
            })
        ) {
            let exiled: Vec<_> = arrivals
                .iter()
                .filter(|arrival| arrival.destination == Zone::Exile)
                .cloned()
                .collect();
            if !exiled.is_empty() {
                let proof = events::publish_face_up_exile_with_duration(
                    state,
                    self.actor(),
                    &exiled,
                    super::cause(entry),
                    crate::game::state::PermittedPlayPrice::WithoutBaseManaCostOnly,
                    crate::game::state::PlayPermissionDuration::ThisTurn,
                )
                .map_err(|error| effect_error(entry, error))?;
                if !proof.arrivals().is_empty() {
                    state
                        .bank_play_permissions(&proof)
                        .map_err(|error| effect_error(entry, error))?;
                }
            }
        }
        if let PrivateOperand::Hand(HandSelection::PutLandWithSubtypeLife { subtype, amount }) = &self.operand {
            arrival_hand::apply_put_land_life(state, catalog, entry, self.actor(), subtype, *amount, &arrivals)?;
        }
        if self.remainder_order_slot_id() == Some(replies::LIBRARY_GRAVEYARD_ORDER)
            && let Operation::Library { instruction: LibraryInstruction::RevealedLegendaryWindowWithGraveyardTreasure {
                treasure_token, ..
            }} = path::operation_at(catalog, entry, &self.path)?
            && let AcceptedPrivateChoice::SelectTopAndRest { put_graveyard, .. } = &plan
        {
            let count = arrivals.iter().filter(|arrival| arrival.departure.origin == Zone::Library
                && arrival.destination == Zone::Graveyard
                && put_graveyard.iter().any(|expected| expected.object == arrival.previous)).count();
            if count != 0 {
                super::tokens::create_predefined_ability_tokens(state, catalog, entry, treasure_token, None,
                    u32::try_from(count).map_err(|_| invalid_state("graveyard reward count overflow"))?)?;
            }
        }
        if let Some(parcel) = parcel {
            let actual = arrivals
                .iter()
                .map(|arrival| arrival.object)
                .collect::<Vec<_>>();
            state
                .finish_library_parcel(parcel, &actual)
                .map_err(|error| effect_error(entry, error))?;
        }
        if matches!(&self.operand, PrivateOperand::VariableSelection { .. })
            && matches!(path::operation_at(catalog, entry, &self.path)?,
                Operation::Library { instruction: LibraryInstruction::LookCreatureToHandOrDraw })
        {
            let AcceptedPrivateChoice::SelectTopAndRest { put_bottom, .. } = &plan else {
                return Err(invalid_state("creature window lost its bottom plan"));
            };
            let into_hand = arrivals.iter().any(|arrival|
                arrival.destination == Zone::Hand && selected.contains(&arrival.previous));
            return super::library::finish_creature_window(
                state,catalog,entry,self.domain.subjects().len(),put_bottom.len(),into_hand,
            );
        }
        if matches!(self.operand, PrivateOperand::Hand(HandSelection::PutCardBack { shuffle:true, .. })) {
            events::shuffle_library_for_effect(state, owner, super::cause(entry))
                .map_err(|error| effect_error(entry, error))?;
        }
        if matches!(
            self.operand,
            PrivateOperand::Hand(HandSelection::PutCardToLibraryTop { .. })
        ) {
            // `arrivals` is in push order; reverse so `placed[0]` matches
            // `scry_candidates` top-to-bottom order. `known_to`/`revealed_to`
            // remain empty so opponents learn nothing.
            let placed = arrivals
                .iter()
                .rev()
                .filter(|arrival| arrival.destination == Zone::Library)
                .map(|arrival| arrival.object)
                .collect::<Vec<_>>();
            if !placed.is_empty() {
                state
                    .begin_scry_knowledge(owner, placed.len(), &placed)
                    .map_err(|error| effect_error(entry, error))?;
            }
        }
        if matches!(self.search_rule(), Some(LibrarySearchRule::PermanentSubtypeToGraveyardThenSourceCopies { .. }))
            && let [arrival] = arrivals.as_slice()
            && selected.as_slice() == [arrival.previous]
            && arrival.departure.origin == Zone::Library && arrival.destination == Zone::Graveyard
            && let Some(source) = super::bindings::live_battlefield_source(state, entry)
        {
            let values = crate::game::layers::copy_values_from_object(state, catalog, arrival.object)?
                .ok_or_else(|| invalid_state("searched copy lost its committed model"))?;
            crate::game::layers::add_copy_values_for_duration(
                state, catalog, &[source], values, crate::game::layers::Duration::UntilEndOfTurn,
            )?;
        }
        if matches!(plan, AcceptedPrivateChoice::Search(_)) {
            let defer_shuffle = matches!(self.search_rule(), Some(LibrarySearchRule::UnrestrictedFindBeforeRandomDiscard));
            let shuffle_before_placement = matches!(
                &self.operand,
                PrivateOperand::Library(LibrarySelection::SearchLibrary { destination, .. })
                    if destination.shuffles_before_placement()
            );
            if shuffle_before_placement || defer_shuffle {
                events::publish_library_result(
                    state,
                    catalog,
                    events::CommittedLibraryAction {
                        actor: self.actor(),
                        library_owner: owner,
                        kind: events::LibraryActionKind::Search {
                            searched: true,
                            moved: u32::try_from(arrivals.len()).map_err(|_| {
                                invalid_state("search result exceeds its checked bound")
                            })?,
                            shuffled: !defer_shuffle,
                        },
                        cause: super::cause(entry),
                    },
                )
                .map_err(|error| effect_error(entry, error))?;
            } else {
                super::library::finish_search(
                    state,
                    catalog,
                    entry,
                    self.actor(),
                    owner,
                    arrivals.len(),
                )?;
            }
        }
        if matches!(self.search_rule(), Some(LibrarySearchRule::BasicLandTappedThenUntapIfFour))
            && crate::game::layers::count_controlled_type(state, catalog, self.actor(), CardType::Land)? >= 4
            && let [arrival] = arrivals.as_slice()
            && arrival.destination == Zone::Battlefield
        {
            events::commit_ordinary_tap(state, catalog, arrival.object, false, events::CommittedTapCause::Effect)
                .map_err(|error| effect_error(entry, error))?;
        }
        if is_discard {
            events::publish_effect_discard(
                state,
                catalog,
                self.actor(),
                owner,
                &arrivals,
                super::cause(entry),
            )
            .map_err(|error| effect_error(entry, error))?;
        }
        if matches!(self.operand, PrivateOperand::Hand(HandSelection::ShuffleSelectedThenDraw)) {
            let count = arrivals.iter().filter(|arrival| arrival.destination == Zone::Library).count();
            let count = u32::try_from(count).map_err(|_|invalid_state("hand refill count overflow"))?;
            events::shuffle_library_for_effect(state,owner,super::cause(entry))
                .map_err(|error|effect_error(entry,error))?;
            return super::draws::start(state,catalog,entry,owner,count);
        }
        if let PrivateOperand::Hand(HandSelection::BottomThenDraw { draw_offset, .. }) = self.operand {
            let moved = arrivals.iter().filter(|arrival| arrival.destination == Zone::Library).count();
            let moved = u32::try_from(moved).map_err(|_| invalid_state("hand redraw movement overflow"))?;
            let draws = moved.checked_add(u32::from(draw_offset))
                .ok_or_else(|| invalid_state("hand redraw amount overflow"))?;
            return super::draws::start(state, catalog, entry, owner, draws);
        }
        if let Some((token, previous, nonland)) = recruit {
            let [arrival] = arrivals.as_slice() else {
                return Err(invalid_state("recruit lost its committed discard"));
            };
            if arrival.previous != previous || arrival.departure.discard_actor != Some(owner)
                || arrival.departure.owner != owner || arrival.departure.origin != Zone::Hand
            {
                return Err(invalid_state("recruit discard does not match its selected incarnation"));
            }
            let card = state.object(arrival.object).map_err(|error| effect_error(entry, error))?;
            let defined = (crate::game::state::zone_is_public(card.zone) && !card.face_down)
                || state.players().iter().filter(|p| p.in_game).all(|p| card.revealed_to.contains(&p.id));
            if nonland && defined {
                super::tokens::create(state,catalog,entry,&token,owner,1,false)?;
            }
        }
        Ok(super::completed(true))
    }
}

impl AcceptedPrivateChoice {
    fn zone_proposals(
        &self,
        state: &State,
        entry: &StackEntry,
        owner: SeatId,
        actor: SeatId,
    ) -> Result<
        (
            Vec<crate::game::events::ZoneProposal>,
            crate::game::events::ZoneOptions,
            Vec<ObjectRef>,
        ),
        Error,
    > {
        use crate::game::events::{ZoneOptions, ZoneProposal};
        let moves: Vec<&ChosenMove> = match self {
            Self::OrderedTop(_) => {
                return Err(invalid_state(
                    "ordered library response does not move zones",
                ));
            }
            Self::SelectTop { chosen, .. } => chosen.iter().collect(),
            Self::SelectTopAndRest {
                chosen,
                put_graveyard,
                ..
            } => chosen.iter().chain(put_graveyard.iter()).collect(),
            Self::Search(moves) | Self::Hand(moves) => moves.iter().collect(),
        };
        let mut options = ZoneOptions {
            cause: super::cause(entry),
            ..ZoneOptions::default()
        };
        let mut proposals = Vec::new();
        let mut revealed = Vec::new();
        for selection in moves {
            let destination = selection.placement.zone();
            let controller = (destination == Zone::Battlefield).then_some(
                if matches!(self, Self::Search(_)) { actor } else { owner },
            );
            let mut proposal =
                ZoneProposal::for_object(state, selection.object, destination, controller)
                    .map_err(|error| effect_error(entry, error))?;
            if selection.placement == Placement::GraveyardAsDiscard {
                proposal = proposal
                    .with_discard_actor(actor)
                    .map_err(|error| effect_error(entry, error))?;
            }
            proposals.push(proposal);
            if selection.placement == Placement::BattlefieldWithLandCounters {
                if entry.object.controller != actor || owner != actor
                    || entry.object.kind != crate::game::scheduler::StackKind::ActivatedAbility
                    || options.distinct_land_entry.replace(selection.object).is_some()
                {
                    return Err(invalid_state("distinct-land counters need one controller-owned hand entry"));
                }
            }
            if selection.placement == Placement::BattlefieldTapped {
                options.enters_tapped.push(selection.object);
            }
            if selection.placement == Placement::LibraryBottom {
                options.library_positions.push(crate::game::events::LibraryPlacement {
                    object: selection.object, position: crate::game::state::LibraryPosition::Bottom,
                });
            }
            if selection.placement == Placement::LibraryThird {
                options
                    .library_positions
                    .push(crate::game::events::LibraryPlacement {
                        object: selection.object,
                        position: crate::game::state::LibraryPosition::FromTop(3),
                    });
            }
            if selection.reveal {
                revealed.push(selection.object);
            }
        }
        Ok((proposals, options, revealed))
    }
}

impl PrivateMove {
    fn restored_plan(&self, state: &State, catalog: &Catalog, entry: &StackEntry)
        -> Result<AcceptedPrivateChoice, Error>
    {
        use crate::game::events::{self, EventKind};
        use crate::game::scheduler::SchedulerEvent;
        let mut plan = self.request.checked_plan(state, catalog, self.selected.clone())?;
        if self.request.orders_bottom() {
            self.request.apply_remainder_order(&mut plan, &self.bottom_order)?;
        } else if !self.bottom_order.is_empty() {
            return Err(invalid_state("saved movement carries an unauthored library order"));
        }
        let zones = self.request.placement_zones(state, catalog)?;
        if zones.is_empty() || self.selected.is_empty() {
            if self.search_placement.is_some() {
                return Err(invalid_state("saved search placement is outside its offer"));
            }
            return Ok(plan);
        }
        let approval = self.approval.as_ref().ok_or_else(|| invalid_state("saved search lacks its selected card"))?;
        let cause = approval.committed_effect_objects_event(state, entry, self.request.path(), &self.selected)?;
        let event = self.search_placement.and_then(|id| events::event_at(state, id))
            .ok_or_else(|| invalid_state("saved search lost its accepted destination"))?;
        let EventKind::Scheduler(SchedulerEvent::LibrarySearchPlacementAccepted { object, destination }) =
            &event.kind else { return Err(invalid_state("saved search has the wrong placement receipt")); };
        if event.cause != Some(cause) || cause >= event.id
            || !events::event_time(state, cause)
                .is_some_and(|time| events::event_time(state, event.id) == Some(time))
            || self.selected.as_slice() != [*object] || !zones.contains(destination)
            || events::events_after(state, cause).iter().filter(|row| row.cause == Some(cause)
                && matches!(row.kind, EventKind::Scheduler(SchedulerEvent::LibrarySearchPlacementAccepted { .. })))
                .count() != 1
        {
            return Err(invalid_state("saved search changed its authorized placement"));
        }
        PrivateChoice::apply_search_destination(&mut plan, *destination)?;
        Ok(plan)
    }

    pub(super) fn path(&self) -> &InstructionPath {
        self.request.path()
    }

    pub(super) fn choice(&self) -> &crate::game::events::ZoneChoice {
        self.continuation.choice()
    }

    pub(super) fn validate(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        use crate::game::events;
        self.request.validate(state, catalog, entry)?;
        match &self.approval {
            None if self.request.uses_random_match() =>
                self.request.validate_random_match(state, catalog, entry, &self.selected)?,
            Some(_) if self.request.uses_random_match() =>
                return Err(invalid_state("random library selection cannot carry a player approval")),
            Some(approval) => {
                let mut accepted = self.selected.clone();
                accepted.extend_from_slice(&self.bottom_order);
                approval.validate_effect_objects(state, entry, self.request.path(), &accepted)?;
            }
            None if self.selected.is_empty() && !self.request.orders_bottom()
                && self.request.has_nonempty_variable_window()
                && self.request.eligible(state, catalog, entry)?.is_empty() => {}
            None => {
                return Err(invalid_state(
                    "held private movement has no consumed private selection",
                ));
            }
        }
        let offered = self.request.eligible(state, catalog, entry)?;
        let bounds = self.request.operand.bounds_with_max(offered.len(), self.request.resolved_max_count);
        if !(bounds.minimum..=bounds.maximum).contains(&self.selected.len())
            || self
                .selected
                .iter()
                .any(|reference| !offered.contains(reference))
        {
            return Err(invalid_state(
                "held private movement has an invalid authorized selection",
            ));
        }
        self.request.check_subjects(state, entry, &self.selected)?;
        self.request.validate_collection(state, catalog, &self.selected)?;
        let plan = self.restored_plan(state, catalog, entry)?;
        let (proposals, options, _) = self.request.checked_zone_proposals(state, catalog, entry, &plan)?;
        if proposals != self.continuation.proposals() || &options != self.continuation.options() {
            return Err(invalid_state(
                "held private movement changed its checked proposals or entry mode",
            ));
        }
        events::validate_zone_continuation(state, catalog, &self.continuation)
            .map_err(|error| effect_error(entry, error))
    }

    pub(super) fn resume(
        self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selected: crate::game::events::ZoneSelection,
    ) -> Result<super::EffectProgress, Error> {
        use crate::game::events;
        let plan = self.restored_plan(state, catalog, entry)?;
        let progress = events::resume_zone_change(state, catalog, self.continuation, selected)
            .map_err(|error| effect_error(entry, error))?;
        self.request.complete_move(
            state,
            catalog,
            entry,
            self.selected,
            plan,
            progress,
            self.approval,
            self.search_placement,
        )
    }
}

pub(super) fn hand_redraw_player(
    state: &State, entry: &StackEntry, event_player: bool,
) -> Result<Option<SeatId>, Error> {
    use crate::game::{events, scheduler};

    let seat = if event_player {
        let events::TriggerContext::ActualStep { event, .. } = entry.trigger_context else {
            return Err(invalid_state("hand redraw needs its draw-step occurrence"));
        };
        if !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event) {
            return Err(invalid_state("hand redraw lost its exact draw-step receipt"));
        }
        match events::event_at(state, event).map(|row| &row.kind) {
            Some(events::EventKind::Scheduler(scheduler::SchedulerEvent::StepBegan {
                active, step: scheduler::Step::Draw,
            })) => *active,
            _ => return Err(invalid_state("hand redraw occurrence is not a draw step")),
        }
    } else {
        entry.object.controller
    };
    Ok(state.player(seat)?.in_game.then_some(seat))
}

fn private_operation_at<'a>(
    state: &State,
    catalog: &'a Catalog,
    entry: &'a StackEntry,
    instruction: &InstructionPath,
) -> Result<&'a Operation, Error> {
    if !entry.reflexive_body.is_empty()
        && super::source_sacrifice_search_payload(state, catalog, entry)?
    {
        return super::reflexive_operation_at(entry, instruction);
    }
    path::operation_at(catalog, entry, instruction)
}

fn private_actor(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
) -> Result<Option<SeatId>, Error> {
    match private_operation_at(state, catalog, entry, path)? {
        Operation::SelectFromHand { instruction: HandSelection::BottomThenDraw { event_player, .. } } =>
            return hand_redraw_player(state, entry, *event_player),
        Operation::Library {
            instruction: LibraryInstruction::SearchTargetControllerBasic { slot, .. }
                | LibraryInstruction::SearchTargetControllerLandWithBasicType { slot },
        } => {
            return super::batch::bound_player(
                state,
                catalog,
                entry,
                &crate::game::artifacts::RecipientRef::TargetController { slot: *slot },
            );
        }
        Operation::Library {
            instruction:
                LibraryInstruction::Selection {
                    selection:
                        LibrarySelection::SearchTargetedLibrary {
                            library_player_slot: Some(slot),
                            actor_is_library_player: true,
                            ..
                        },
                },
        } => {
            return super::batch::bound_player(
                state,
                catalog,
                entry,
                &crate::game::artifacts::RecipientRef::AnnouncedTarget { slot: *slot },
            );
        }
        _ => {}
    }
    Ok(Some(entry.object.controller))
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct ApnapSeatChoice {
    pub seat: SeatId,
    pub selected: Vec<ObjectRef>,
}

/// Simultaneous / APNAP per-player selection state (CR 101.4).
///
/// Choices are gathered strictly in live APNAP order. When choices are hidden,
/// no seat's selection is mutated, published, or exposed to another viewer
/// until every participating seat has submitted; all resulting zone moves then
/// commit simultaneously in a single event batch.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct ApnapChoice {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    mana: Option<crate::game::actions::ResolutionManaRequest>,
    stack: StackId,
    path: InstructionPath,
    selection: ApnapSelection,
    order: Vec<SeatId>,
    cursor: usize,
    active: SeatId,
    chosen: Vec<ApnapSeatChoice>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct ApnapMove {
    request: ApnapChoice,
    continuation: crate::game::events::ZoneContinuation,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    sacrifice_receipt: Option<crate::game::events::EventId>,
}

pub(crate) struct AuthorizedApnapPrompt {
    pub owner: SeatId,
    pub zone: ApnapZone,
    pub action: ApnapAction,
    pub hidden: bool,
    pub count: u16,
    pub observed: Vec<ObjectRef>,
}

pub(crate) enum ApnapStep {
    Draw(Box<super::EffectProgress>),
    Complete(bool),
    AwaitingSeat(ApnapChoice),
    AwaitingMove(ApnapMove),
}

fn apnap_choice_actor(entry: &StackEntry, action: ApnapAction, seat: SeatId) -> Result<SeatId, Error> {
    match action {
        ApnapAction::KeepByType { chooser, .. } => keep_permanent_types::chooser(entry, seat, chooser),
        _ => Ok(seat),
    }
}

fn apnap_destination(action: ApnapAction) -> Result<Zone, Error> {
    Ok(match action {
        ApnapAction::Discard
        | ApnapAction::DiscardDrawCount
        | ApnapAction::DiscardGreatestLifeLoss
        | ApnapAction::DiscardCompareTypes { .. }
        | ApnapAction::Sacrifice
        | ApnapAction::SacrificeGreatestPower { .. }
        | ApnapAction::SacrificeGreatestPowerGainLife
        | ApnapAction::DiscardOrLoseLife { .. }
        | ApnapAction::SacrificeOrLoseFour
        | ApnapAction::SacrificeForLife { .. }
        | ApnapAction::KeepThreeSacrificeRest
        | ApnapAction::KeepUpToThenSacrifice
        | ApnapAction::SacrificeLandLeaders
        | ApnapAction::SacrificeForSourceCounters
        | ApnapAction::KeepByType { .. }
        | ApnapAction::SacrificeUnlessPay { .. }
        | ApnapAction::KeepCreaturesByPower { .. }
        | ApnapAction::SacrificeGreatestManaValue
        | ApnapAction::FirstLandSacrificeTopSource => Zone::Graveyard,
        ApnapAction::LibraryTop => Zone::Library,
        ApnapAction::Exile | ApnapAction::ExileGreatestManaValue => Zone::Exile,
        ApnapAction::ReturnToHand | ApnapAction::ReturnSharedEntryType => Zone::Hand,
        ApnapAction::PlaceCounters { .. } | ApnapAction::CounterAttackChoice { .. } => {
            return Err(invalid_state("Counter choice cannot resume as a zone move"));
        }
    })
}

fn ordered_apnap_seats(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    selection: &ApnapSelection,
) -> Result<Vec<SeatId>, Error> {
    let apnap = crate::game::scheduler::apnap_order(state);
    if selection.action == ApnapAction::SacrificeLandLeaders {
        let mut ranked = Vec::new();
        for &seat in &apnap {
            let lands = apnap_eligible_for(state, catalog, entry, selection, seat)?;
            ranked.push((seat, i64::try_from(lands.len())
                .map_err(|_| invalid_state("land count exceeds i64"))?));
        }
        return Ok(greatest_candidates(ranked));
    }
    if selection.is_announced_x_damage_target_discard() {
        use crate::game::wire::Target;
        // The common resolution boundary checked legality before damage.
        // Keep the controller binding if damage removed the planeswalker.
        if !entry.targets_checked {
            return Err(invalid_state("damage discard requires its target-checked spell"));
        }
        let [target] = entry.object.targets.as_slice() else {
            return Err(invalid_state("damage discard requires its original single target"));
        };
        let player = match *target {
            Target::Player { seat } => Some(seat),
            Target::Object { object } => super::bindings::bound_object_controller(state, entry, object)?,
            Target::Stack { .. } => return Err(invalid_state("damage discard cannot bind a stack target")),
        };
        return Ok(apnap.into_iter().filter(|seat| Some(*seat) == player).collect());
    }
    let bound: BTreeSet<SeatId> = match selection.players {
        // The original attack declaration also identifies the defending
        // player when this occurrence is a validated blocking pair.
        crate::game::artifacts::RecipientRef::DeclaredAttack => {
            super::bindings::defending_player_for_trigger(state, entry)?
                .into_iter()
                .collect()
        }
        _ => super::batch::Binding::new(state, catalog, entry)
            .bind_players(&selection.players, "APNAP selection requires player recipients")?
            .into_iter()
            .collect(),
    };
    Ok(apnap.into_iter().filter(|seat| bound.contains(seat)).collect())
}

fn greatest_discard_losses(values: Vec<(SeatId, u32)>) -> Vec<(SeatId, u32)> {
    let greatest = values.iter().map(|(_, value)| *value).max().unwrap_or(0);
    values.into_iter().filter(|(_, value)| greatest > 0 && *value == greatest).collect()
}

fn greatest_candidates<T>(ranked: Vec<(T, i64)>) -> Vec<T> {
    let greatest = ranked.iter().map(|(_, score)| *score).max();
    ranked.into_iter()
        .filter_map(|(value, score)| (Some(score) == greatest).then_some(value))
        .collect()
}

fn validate_kept_power(
    state: &State, catalog: &Catalog, seat: SeatId, action: ApnapAction, kept: &[ObjectRef],
) -> Result<(), Error> {
    let ApnapAction::KeepCreaturesByPower { limit } = action else { return Ok(()); };
    let mut total = 0i64;
    let mut seen = BTreeSet::new();
    for &reference in kept {
        let facts = crate::game::layers::current_characteristics(state, catalog, reference)?
            .ok_or_else(|| invalid_state("kept creature has left play"))?;
        if !seen.insert(reference) || facts.controller != seat || !facts.has_type(CardType::Creature)
            || facts.zone != Zone::Battlefield || state.object(reference)?.phased_out
        {
            return Err(Error::new(ErrorCode::InvalidSelection, "invalid creature to keep"));
        }
        let power = facts.power.ok_or_else(|| invalid_state("kept creature has no power"))?;
        total = total.checked_add(i64::from(power))
            .ok_or_else(|| invalid_state("total creature power overflow"))?;
    }
    // Negative power can make a selection legal. Only the final sum is bounded.
    if total > i64::from(limit) {
        return Err(Error::new(ErrorCode::InvalidSelection, "kept creatures exceed the power limit"));
    }
    Ok(())
}

fn apnap_eligible_for(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    selection: &ApnapSelection,
    seat: SeatId,
) -> Result<Vec<ObjectRef>, Error> {
    if selection.action == ApnapAction::ReturnSharedEntryType {
        return shared_entry_return::eligible(state, catalog, entry, seat);
    }
    if matches!(selection.action,ApnapAction::SacrificeUnlessPay {..}) {
        // The affected player sacrifices a permanent they control, including
        // stolen and face-down permanents, without exposing hidden characteristics.
        return Ok(state.battlefield()
            .filter(|card| !card.phased_out && card.controller == seat)
            .map(|card| card.reference()).collect());
    }
    let zone = selection.zone.as_zone();
    let context = crate::game::layers::MatchContext {
        controller: seat,
        source: entry.object.source,
    };
    if matches!(selection.action, ApnapAction::KeepCreaturesByPower { .. }) {
        let mut eligible = Vec::new();
        for card in state.battlefield().filter(|c| !c.phased_out) {
            if crate::game::layers::current_characteristics(state, catalog, card.reference())?
                .is_some_and(|facts| facts.controller == seat && facts.has_type(CardType::Creature))
            {
                eligible.push(card.reference());
            }
        }
        return Ok(eligible);
    }
    if matches!(
        selection.action,
        ApnapAction::SacrificeGreatestPower { .. } | ApnapAction::SacrificeGreatestPowerGainLife
            | ApnapAction::SacrificeGreatestManaValue
            | ApnapAction::ExileGreatestManaValue | ApnapAction::KeepThreeSacrificeRest
            | ApnapAction::CounterAttackChoice { .. }
    ) {
        use crate::game::artifacts::quantity::{TurnMetric, ZoneScope};
        if matches!(selection.action, ApnapAction::SacrificeGreatestPower { lost_life_only: true })
            && !super::amounts::read_turn_history(
                state,
                seat,
                &TurnMetric::LifeLost { scope: ZoneScope::Controller },
            )?.is_some_and(|lost| lost > 0)
        {
            return Ok(Vec::new());
        }
        // Rank within this player's current control, including control-changing
        // effects. Preserve tied objects in the same deterministic offer order.
        let mut ranked = Vec::new();
        for card in state.battlefield().filter(|card| !card.phased_out) {
            let reference = card.reference();
            let Some(facts) = crate::game::layers::current_characteristics(state, catalog, reference)?
            else {
                continue;
            };
            if facts.controller != seat || !crate::game::layers::matches(&facts, &selection.predicate, context) {
                continue;
            }
            let score = if matches!(selection.action, ApnapAction::KeepThreeSacrificeRest | ApnapAction::CounterAttackChoice { .. }) {
                0
            } else if matches!(selection.action, ApnapAction::SacrificeGreatestManaValue | ApnapAction::ExileGreatestManaValue) {
                i64::from(facts.mana_value.unwrap_or(0))
            } else {
                i64::from(facts.power.ok_or_else(|| invalid_state("ranked creature lacks current power"))?)
            };
            ranked.push((reference, score));
        }
        if matches!(selection.action, ApnapAction::KeepThreeSacrificeRest | ApnapAction::CounterAttackChoice { .. }) {
            return Ok(ranked.into_iter().map(|(reference, _)| reference).collect());
        }
        return Ok(greatest_candidates(ranked));
    }
    if matches!(selection.action, ApnapAction::SacrificeForLife { .. }
        | ApnapAction::SacrificeLandLeaders | ApnapAction::KeepUpToThenSacrifice
        | ApnapAction::SacrificeForSourceCounters)
    {
        let mut eligible = Vec::new();
        for card in state.battlefield().filter(|card| !card.phased_out) {
            let reference = card.reference();
            if crate::game::layers::current_characteristics(state, catalog, reference)?
                .is_some_and(|facts| facts.controller == seat
                    && crate::game::layers::matches(&facts, &selection.predicate, context))
            {
                eligible.push(reference);
            }
        }
        return Ok(eligible);
    }
    if selection.action == ApnapAction::FirstLandSacrificeTopSource {
        let mut eligible = Vec::new();
        for card in state.battlefield().filter(|card| !card.phased_out) {
            let object = card.reference();
            if crate::game::layers::current_characteristics(state, catalog, object)?
                .is_some_and(|facts| facts.controller == seat && facts.has_type(CardType::Land))
            {
                eligible.push(object);
            }
        }
        return Ok(eligible);
    }
    let mut eligible = Vec::new();
    for &id in state.objects_in(seat, zone) {
        let card = state.card(id).ok_or_else(|| {
            invalid_state("APNAP selection zone index names an unknown object")
        })?;
        if card.zone != zone || (zone == Zone::Battlefield && card.phased_out) {
            continue;
        }
        if zone == Zone::Exile && card.face_down {
            continue;
        }
        let reference = card.reference();
        let Some(facts) = crate::game::layers::current_characteristics(state, catalog, reference)?
        else {
            continue;
        };
        if crate::game::layers::matches(&facts, &selection.predicate, context) {
            eligible.push(reference);
        }
    }
    Ok(eligible)
}

fn apnap_alternative_discard_sets(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    selection: &ApnapSelection,
    alt: &AlternativeDiscardSpec,
    seat: SeatId,
) -> Result<(Vec<ObjectRef>, Vec<ObjectRef>, usize), Error> {
    let zone = selection.zone.as_zone();
    let context = crate::game::layers::MatchContext {
        controller: seat,
        source: entry.object.source,
    };
    let mut eligible = Vec::new();
    let mut qualifying = Vec::new();
    for &id in state.objects_in(seat, zone) {
        let card = state.card(id).ok_or_else(|| {
            invalid_state("APNAP selection zone index names an unknown object")
        })?;
        if card.zone != zone || (zone == Zone::Battlefield && card.phased_out) {
            continue;
        }
        if zone == Zone::Exile && card.face_down {
            continue;
        }
        let reference = card.reference();
        let Some(facts) = crate::game::layers::current_characteristics(state, catalog, reference)?
        else {
            continue;
        };
        if !crate::game::layers::matches_with_state(
            state,
            catalog,
            card,
            &facts,
            &selection.predicate,
            context,
        ) {
            continue;
        }
        eligible.push(reference);
        if alt.qualifying_queries.iter().any(|pred| {
            crate::game::layers::matches_with_state(state, catalog, card, &facts, pred, context)
        }) {
            qualifying.push(reference);
        }
    }
    let fallback_count = eligible.len().min(usize::from(alt.fallback_count));
    Ok((eligible, qualifying, fallback_count))
}

fn resolve_apnap_count(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    selection: &ApnapSelection,
) -> Result<usize, Error> {
    match &selection.count_expr {
        Some(expr) => {
            let value = if selection.action == ApnapAction::SacrificeForSourceCounters {
                super::amounts::magnitude_with_source_counter_lki(state, catalog, entry, expr)?
            } else {
                super::amounts::magnitude(state, catalog, entry, expr)?
            };
            usize::try_from(value)
                .map_err(|_| invalid_state("APNAP dynamic count exceeds usize range"))
        }
        None => Ok(usize::from(selection.count)),
    }
}

fn resolve_apnap_count_for(
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    selection: &ApnapSelection,
    eligible_len: usize,
) -> Result<usize, Error> {
    if matches!(selection.action, ApnapAction::KeepCreaturesByPower { .. }) {
        return Ok(eligible_len);
    }
    match &selection.count_expr {
        Some(expr) if super::amounts::contains_fraction_of_subject(expr) => {
            let subject = i32::try_from(eligible_len)
                .map_err(|_| invalid_state("APNAP eligible count exceeds signed i32 range"))?;
            let value =
                super::amounts::magnitude_with_subject(state, catalog, entry, expr, subject)?;
            usize::try_from(value)
                .map_err(|_| invalid_state("APNAP dynamic count exceeds usize range"))
        }
        _ => resolve_apnap_count(state, catalog, entry, selection),
    }
}

fn declined_payment(action: ApnapAction) -> Option<u32> {
    match action {
        ApnapAction::DiscardOrLoseLife { loss } => Some(u32::from(loss)),
        ApnapAction::SacrificeOrLoseFour => Some(4),
        _ => None,
    }
}

fn exact_payment_count(selection: &ApnapSelection, chosen: usize) -> bool {
    declined_payment(selection.action).is_none() || chosen == 0 || chosen == usize::from(selection.count)
}

fn apply_declined_payments(
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    action: ApnapAction,
    seats: impl Iterator<Item = SeatId>,
) -> Result<bool, Error> {
    let Some(amount) = declined_payment(action) else { return Ok(false) };
    let losses: Vec<_> = seats.map(|seat| (seat, amount)).collect();
    if losses.is_empty() { return Ok(false); }
    let source = super::bindings::source_facts(state, catalog, entry)?;
    crate::game::events::apply_life_batch(state, catalog, crate::game::events::LifeBatch {
        source, losses, gain: crate::game::events::LifeGainPlan::None, cause: super::cause(entry),
    }).map_err(|error| effect_error(entry, error))?;
    Ok(true)
}

fn apnap_bounds(selection: &ApnapSelection, count: usize, eligible_len: usize) -> ChoiceBounds {
    if declined_payment(selection.action).is_some() {
        return ChoiceBounds {
            minimum: 0, maximum: if eligible_len >= count { count } else { 0 }, ordered: false,
        };
    }
    let maximum = eligible_len.min(count);
    let minimum = match selection.minimum {
        Some(min) => eligible_len.min(usize::from(min)),
        None => maximum,
    };
    ChoiceBounds {
        minimum,
        maximum,
        ordered: selection.action == ApnapAction::LibraryTop,
    }
}

impl ApnapChoice {
    pub(crate) fn begin_with_payments(
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: InstructionPath,
    ) -> Result<ApnapStep, Error> {
        let progress = Self::begin(state, catalog, entry, path.clone())?;
        if matches!(progress, ApnapStep::Complete(false))
            && let Operation::ChooseCardsApnap { selection } = path::operation_at(catalog, entry, &path)?
            && matches!(selection.action, ApnapAction::KeepByType { .. })
        {
            let order = ordered_apnap_seats(state, catalog, entry, selection)?;
            let Some(&active) = order.last() else { return Ok(progress) };
            let chosen = order.iter().map(|&seat| ApnapSeatChoice { seat, selected: vec![] }).collect();
            let cursor = order.len();
            return Self {
                mana: None, stack: entry.id, path, selection: selection.clone(),
                order, cursor, active, chosen,
            }.finish_commit(state, catalog, entry, None);
        }
        if matches!(progress, ApnapStep::Complete(false))
            && let Operation::ChooseCardsApnap { selection } = path::operation_at(catalog, entry, &path)?
            && declined_payment(selection.action).is_some()
        {
            let order = ordered_apnap_seats(state, catalog, entry, selection)?;
            return Ok(ApnapStep::Complete(apply_declined_payments(
                state, catalog, entry, selection.action, order.into_iter(),
            )?));
        }
        Ok(progress)
    }

    pub(crate) fn mana_request(&self) -> Option<&crate::game::actions::ResolutionManaRequest> {
        self.mana.as_ref()
    }

    fn payment_request(entry:&StackEntry, seat:SeatId, generic:u16)
        -> Result<crate::game::actions::ResolutionManaRequest, Error>
    {
        super::optional::prepare_optional_mana(entry, seat,
            &crate::game::artifacts::ManaCost {generic, colored:[0;6]}, None)
    }

    fn has_paid(&self, state:&State, seat:SeatId, generic:u16) -> Result<bool,Error> {
        let mut paid = false;
        for row in crate::game::events::journal(state) {
            if let crate::game::events::EventKind::ResolutionManaPaid {
                stack, payer, spent, target_spell:None,
            } = &row.kind
                && *stack == self.stack && *payer == seat
            {
                if paid || spent.iter().map(|v| u64::from(*v)).sum::<u64>() != u64::from(generic) {
                    return Err(invalid_state("incorrect or repeated opponent payment receipt"));
                }
                paid = true;
            }
        }
        Ok(paid)
    }


    /// Start an APNAP per-player card selection (`Operation::ChooseCardsApnap`).
    /// Auto-skips seats with zero eligible candidates and commits immediately
    /// without suspending when no seat has a choice to make.
    pub(crate) fn begin(
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: InstructionPath,
    ) -> Result<ApnapStep, Error> {
        if !entry.targets_checked {
            return Err(invalid_state(
                "APNAP selection has not passed resolution preflight",
            ));
        }
        let Operation::ChooseCardsApnap { selection } = path::operation_at(catalog, entry, &path)?
        else {
            return Err(invalid_state("APNAP selection has no authored operand"));
        };
        selection.validate()?;
        if selection.alternative_discard.is_none()
            && !selection
                .count_expr
                .as_ref()
                .is_some_and(super::amounts::contains_fraction_of_subject)
            && resolve_apnap_count(state, catalog, entry, selection)? == 0
        {
            return Ok(ApnapStep::Complete(false));
        }
        let order = ordered_apnap_seats(state, catalog, entry, selection)?;
        if order.is_empty() {
            return Ok(ApnapStep::Complete(false));
        }
        if let ApnapAction::SacrificeUnlessPay {generic} = selection.action {
            let active = order[0];
            return Ok(ApnapStep::AwaitingSeat(Self {
                stack:entry.id, path, selection:selection.clone(), order,
                active, cursor:0, chosen:vec![], mana:Some(Self::payment_request(entry,active,generic)?),
            }));
        }
        let mut cursor = 0;
        let mut chosen = Vec::new();
        while let Some(&seat) = order.get(cursor) {
            let has_choice = if let ApnapAction::KeepByType { mode, .. } = selection.action {
                KeepPlan::read(state, catalog, seat, mode)?.has_choice()
            } else if let Some(alt) = &selection.alternative_discard {
                let (eligible, _, fallback_count) =
                    apnap_alternative_discard_sets(state, catalog, entry, selection, alt, seat)?;
                !eligible.is_empty() && fallback_count > 0
            } else {
                let eligible = apnap_eligible_for(state, catalog, entry, selection, seat)?;
                let count =
                    resolve_apnap_count_for(state, catalog, entry, selection, eligible.len())?;
                apnap_bounds(selection, count, eligible.len()).maximum > 0
            };
            if has_choice {
                break;
            }
            chosen.push(ApnapSeatChoice {
                seat,
                selected: Vec::new(),
            });
            cursor += 1;
        }
        let Some(&seat) = order.get(cursor) else {
            return Ok(ApnapStep::Complete(false));
        };
        let active = apnap_choice_actor(entry, selection.action, seat)?;
        Ok(ApnapStep::AwaitingSeat(Self {
            mana:None,
            stack: entry.id,
            path,
            selection: selection.clone(),
            order,
            cursor,
            active,
            chosen,
        }))
    }

    pub(crate) fn actor(&self) -> SeatId {
        self.active
    }

    pub(crate) fn path(&self) -> &InstructionPath {
        &self.path
    }

    fn validate_anchor(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        if !entry.targets_checked || entry.id != self.stack {
            return Err(invalid_state(
                "APNAP selection no longer matches its active stack entry",
            ));
        }
        let Operation::ChooseCardsApnap { selection } =
            path::operation_at(catalog, entry, &self.path)?
        else {
            return Err(invalid_state(
                "APNAP selection no longer matches its authored operand",
            ));
        };
        if selection != &self.selection {
            return Err(invalid_state(
                "APNAP selection changed its authored operand",
            ));
        }
        self.selection.validate()?;
        if ordered_apnap_seats(state, catalog, entry, &self.selection)? != self.order {
            return Err(invalid_state(
                "APNAP selection seat order differs from live APNAP order",
            ));
        }
        if self.cursor > self.order.len() || self.chosen.len() > self.order.len() {
            return Err(invalid_state(
                "APNAP selection cursor exceeds its seat list",
            ));
        }
        Ok(())
    }

    fn validate_common(&self, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error> {
        self.validate_anchor(state, catalog, entry)?;
        let selection = &self.selection;
        if let ApnapAction::KeepByType { mode, .. } = selection.action {
            let cause = super::cause(entry).ok_or_else(|| invalid_state("typed keep choices lack a resolving announcement"))?;
            let recorded = crate::game::events::events_after(state, cause).iter().filter_map(|event| {
                if event.cause != Some(cause) { return None; }
                match event.kind {
                    crate::game::events::EventKind::PermanentKeptByType { seat, chooser, permanent, role } =>
                        Some((seat, chooser, role, permanent)),
                    _ => None,
                }
            });
            let mut expected = Vec::new();
            for choice in &self.chosen {
                let plan = KeepPlan::read(state, catalog, choice.seat, mode)?;
                let actor = apnap_choice_actor(entry, selection.action, choice.seat)?;
                expected.extend(plan.receipts(&choice.selected)?.into_iter()
                    .map(|(role, permanent)| (choice.seat, actor, role, permanent)));
            }
            if !recorded.eq(expected) {
                return Err(invalid_state("public permanent type choices changed on restore"));
            }
        }
        if matches!(self.selection.action, ApnapAction::KeepCreaturesByPower { .. }) {
            let parent = super::cause(entry).ok_or_else(|| invalid_state("keep choices lack a spell announcement"))?;
            let receipts = crate::game::events::events_after(state, parent).iter().filter_map(|event| {
                if event.cause != Some(parent) { return None; }
                match &event.kind {
                    crate::game::events::EventKind::CreatureKept { seat, creature } => Some((*seat, *creature)),
                    _ => None,
                }
            });
            let selected = self.chosen.iter().flat_map(|record|
                record.selected.iter().map(move |object| (record.seat, *object)));
            if !receipts.eq(selected) {
                return Err(invalid_state("prior public choices changed on restore"));
            }
        }
        if let ApnapAction::SacrificeUnlessPay {generic} = selection.action {
            if self.chosen.len() != self.cursor {
                return Err(invalid_state("opponent sacrifice cursor lost its decisions"));
            }
            for &seat in &self.order[self.cursor..] {
                if self.has_paid(state,seat,generic)? {
                    return Err(invalid_state("pending opponent already paid this trigger"));
                }
            }
            if let Some(mana) = &self.mana {
                if self.cursor >= self.order.len() || *mana != Self::payment_request(entry,self.active,generic)? {
                    return Err(invalid_state("opponent payment lost its actor or price"));
                }
            }
        } else if self.mana.is_some() {
            return Err(invalid_state("ordinary APNAP selection cannot collect mana"));
        }
        for (index, record) in self.chosen.iter().enumerate() {
            let expected_seat = self.order[index];
            if record.seat != expected_seat {
                return Err(invalid_state(
                    "APNAP selection recorded a choice out of APNAP order",
                ));
            }
            if let ApnapAction::SacrificeUnlessPay {generic} = self.selection.action
                && self.has_paid(state, record.seat, generic)?
            {
                if !record.selected.is_empty() {
                    return Err(invalid_state("paying opponent also selected a sacrifice"));
                }
                continue;
            }
            if let ApnapAction::KeepByType { mode, .. } = self.selection.action {
                if !KeepPlan::read(state, catalog, record.seat, mode)?.valid(&record.selected) {
                    return Err(invalid_state("saved permanent choice has an invalid type role"));
                }
                continue;
            }
            if let Some(alt) = &self.selection.alternative_discard {
                let (eligible, qualifying, fallback_count) = apnap_alternative_discard_sets(
                    state,
                    catalog,
                    entry,
                    &self.selection,
                    alt,
                    record.seat,
                )?;
                let valid_len = if eligible.is_empty() {
                    record.selected.is_empty()
                } else {
                    record.selected.len() == fallback_count
                        || (record.selected.len() == 1 && qualifying.contains(&record.selected[0]))
                };
                if !valid_len {
                    return Err(invalid_state(
                        "APNAP selection recorded an invalid alternative discard subset",
                    ));
                }
                let mut seen = BTreeSet::new();
                for &object in &record.selected {
                    if !eligible.contains(&object) || !seen.insert(object) {
                        return Err(invalid_state(
                            "APNAP selection recorded a duplicate or ineligible card",
                        ));
                    }
                }
            } else {
                let eligible =
                    apnap_eligible_for(state, catalog, entry, &self.selection, record.seat)?;
                let count = resolve_apnap_count_for(
                    state,
                    catalog,
                    entry,
                    &self.selection,
                    eligible.len(),
                )?;
                validate_kept_power(state, catalog, record.seat, self.selection.action, &record.selected)
                    .map_err(|_| invalid_state("recorded APNAP keep exceeds the power limit"))?;
                let bounds = apnap_bounds(&self.selection, count, eligible.len());
                if !exact_payment_count(&self.selection, record.selected.len())
                    || !(bounds.minimum..=bounds.maximum).contains(&record.selected.len()) {
                    return Err(invalid_state(
                        "APNAP selection recorded an out-of-bounds choice count",
                    ));
                }
                let mut seen = BTreeSet::new();
                for &object in &record.selected {
                    if !eligible.contains(&object) || !seen.insert(object) {
                        return Err(invalid_state(
                            "APNAP selection recorded a duplicate or ineligible card",
                        ));
                    }
                }
            }
        }
        Ok(())
    }

    pub(crate) fn validate(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        self.validate_common(state, catalog, entry)?;
        let expected_active = self.order.get(self.cursor).copied().ok_or_else(|| {
            invalid_state("APNAP selection cursor is past the ordered seat list")
        })?;
        if self.active != apnap_choice_actor(entry, self.selection.action, expected_active)?
            || self.chosen.len() != self.cursor
            || (self.selection.action == ApnapAction::FirstLandSacrificeTopSource
                && self.chosen.iter().any(|choice| !choice.selected.is_empty()))
        {
            return Err(invalid_state(
                "APNAP selection active seat does not match its pending cursor",
            ));
        }
        Ok(())
    }

    /// Viewer-scoped inspection for the single active seat. Prior seats'
    /// selections are never included here, preserving CR 101.4 secrecy.
    pub(crate) fn prompt(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        viewer: SeatId,
    ) -> Result<AuthorizedApnapPrompt, Error> {
        if viewer != self.active {
            return Err(Error::new(
                ErrorCode::ForeignPilot,
                "APNAP selection belongs to another pilot",
            ));
        }
        self.validate(state, catalog, entry)?;
        if let ApnapAction::KeepByType { mode, .. } = self.selection.action {
            let seat = self.order[self.cursor];
            let (observed, count) = KeepPlan::read(state, catalog, seat, mode)?.offered();
            return Ok(AuthorizedApnapPrompt {
                owner: seat, zone: self.selection.zone, action: self.selection.action,
                hidden: false, count, observed,
            });
        }
        let (observed, count) = if let Some(alt) = &self.selection.alternative_discard {
            let (eligible, _, fallback_count) = apnap_alternative_discard_sets(
                state,
                catalog,
                entry,
                &self.selection,
                alt,
                viewer,
            )?;
            let count = u16::try_from(fallback_count)
                .map_err(|_| invalid_state("APNAP dynamic count exceeds the wire bound"))?;
            (eligible, count)
        } else {
            let observed = apnap_eligible_for(state, catalog, entry, &self.selection, viewer)?;
            let count = u16::try_from(resolve_apnap_count_for(
                state,
                catalog,
                entry,
                &self.selection,
                observed.len(),
            )?)
            .map_err(|_| invalid_state("APNAP dynamic count exceeds the wire bound"))?;
            (observed, count)
        };
        Ok(AuthorizedApnapPrompt {
            owner: viewer,
            zone: self.selection.zone,
            action: self.selection.action,
            hidden: self.selection.hidden,
            count,
            observed,
        })
    }

    pub(crate) fn slots(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Vec<ChoiceSlot>, Error> {
        self.validate(state, catalog, entry)?;
        if let Some(mana) = &self.mana {
            return crate::game::actions::resolution_mana_slots(state,catalog,mana);
        }
        if let ApnapAction::KeepByType { mode, .. } = self.selection.action {
            return Ok(KeepPlan::read(state, catalog, self.order[self.cursor], mode)?.slots());
        }
        if let Some(alt) = &self.selection.alternative_discard {
            let (eligible, qualifying, fallback_count) = apnap_alternative_discard_sets(
                state,
                catalog,
                entry,
                &self.selection,
                alt,
                self.active,
            )?;
            let fallback_max = u16::try_from(fallback_count)
                .map_err(|_| invalid_state("APNAP choice maximum exceeds the wire bound"))?;
            let eligible_options: Vec<ChoiceValue> = eligible
                .into_iter()
                .map(|object| ChoiceValue::Target {
                    target: Target::Object { object },
                })
                .collect();
            if !qualifying.is_empty() && fallback_count > 1 {
                let qualifying_options: Vec<ChoiceValue> = qualifying
                    .into_iter()
                    .map(|object| ChoiceValue::Target {
                        target: Target::Object { object },
                    })
                    .collect();
                return Ok(vec![
                    ChoiceSlot {
                        id: replies::ALTERNATIVE_DISCARD_QUALIFYING.into(),
                        min: 0,
                        max: 1,
                        options: qualifying_options,
                    },
                    ChoiceSlot {
                        id: replies::SELECTION_CARDS.into(),
                        min: 0,
                        max: fallback_max,
                        options: eligible_options,
                    },
                ]);
            }
            return Ok(vec![ChoiceSlot {
                id: replies::SELECTION_CARDS.into(),
                min: fallback_max,
                max: fallback_max,
                options: eligible_options,
            }]);
        }
        let offered = apnap_eligible_for(state, catalog, entry, &self.selection, self.active)?;
        let count =
            resolve_apnap_count_for(state, catalog, entry, &self.selection, offered.len())?;
        let bounds = apnap_bounds(&self.selection, count, offered.len());
        let min = u16::try_from(bounds.minimum)
            .map_err(|_| invalid_state("APNAP choice minimum exceeds the wire bound"))?;
        let max = u16::try_from(bounds.maximum)
            .map_err(|_| invalid_state("APNAP choice maximum exceeds the wire bound"))?;
        Ok(vec![ChoiceSlot {
            id: replies::SELECTION_CARDS.into(),
            min,
            max,
            options: offered
                .into_iter()
                .map(|object| ChoiceValue::Target {
                    target: Target::Object { object },
                })
                .collect(),
        }])
    }

    pub(crate) fn slot(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error> {
        let mut slots = self.slots(state, catalog, entry)?;
        if slots.len() == 1 {
            Ok(slots.remove(0))
        } else {
            Err(invalid_state(
                "APNAP alternative discard offers multiple choice slots",
            ))
        }
    }

    /// Accept the active seat's choice without emitting or leaking it. When the
    /// final eligible seat responds, all choices commit simultaneously.
    pub(crate) fn commit_reply(
        mut self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        grant: crate::game::scheduler::NativeDecisionReceipt,
    ) -> Result<ApnapStep, Error> {
        if grant.actor() != self.active {
            return Err(Error::new(
                ErrorCode::ForeignPilot,
                "APNAP selection belongs to another pilot",
            ));
        }
        self.validate(state, catalog, entry)?;
        let selected = if let Some(mana) = self.mana.take() {
            use crate::game::actions::{commit_resolution_mana, ResolutionPaymentAnswer};
            match commit_resolution_mana(state,catalog,&mana,selection)? {
                ResolutionPaymentAnswer::Paid(spent) => {
                    crate::game::events::publish_resolution_mana_paid_with_catalog(
                        state,catalog,entry.id,self.active,spent,super::cause(entry),None,
                    ).map_err(|error| effect_error(entry,error))?;
                }
                ResolutionPaymentAnswer::Declined => {
                    if !apnap_eligible_for(state,catalog,entry,&self.selection,self.active)?.is_empty() {
                        return Ok(ApnapStep::AwaitingSeat(self));
                    }
                }
            }
            vec![]
        } else if let ApnapAction::KeepByType { mode, .. } = self.selection.action {
            KeepPlan::read(state, catalog, self.order[self.cursor], mode)?.decode(selection)?
        } else if let Some(alt) = &self.selection.alternative_discard {
            let (eligible, qualifying, fallback_count) = apnap_alternative_discard_sets(
                state,
                catalog,
                entry,
                &self.selection,
                alt,
                self.active,
            )?;
            if !qualifying.is_empty() && fallback_count > 1 {
                replies::decode_alternative_discard(
                    selection,
                    &qualifying,
                    &eligible,
                    fallback_count,
                )?
            } else {
                replies::decode_selection_cards(
                    selection,
                    &eligible,
                    fallback_count,
                    fallback_count,
                )?
            }
        } else {
            let offered =
                apnap_eligible_for(state, catalog, entry, &self.selection, self.active)?;
            let count =
                resolve_apnap_count_for(state, catalog, entry, &self.selection, offered.len())?;
            let bounds = apnap_bounds(&self.selection, count, offered.len());
            replies::decode_selection_cards(selection, &offered, bounds.minimum, bounds.maximum)?
        };
        if !exact_payment_count(&self.selection, selected.len()) {
            return Err(Error::new(ErrorCode::InvalidSelection, "pay the full card count or decline"));
        }
        validate_kept_power(state, catalog, self.active, self.selection.action, &selected)?;
        let subject = self.order[self.cursor];
        if let ApnapAction::KeepByType { mode, .. } = self.selection.action {
            let cause = super::cause(entry).ok_or_else(|| invalid_state("typed keep choices lack a resolving announcement"))?;
            let plan = KeepPlan::read(state, catalog, subject, mode)?;
            for (role, permanent) in plan.receipts(&selected)? {
                crate::game::events::emit_caused(
                    state, cause, crate::game::events::EventKind::PermanentKeptByType {
                        seat: subject, chooser: self.active, permanent, role,
                    },
                ).map_err(|err| effect_error(entry, err))?;
            }
        }
        if matches!(self.selection.action, ApnapAction::KeepCreaturesByPower { .. }) {
            // Unlike hidden hand choices these battlefield decisions are public (CR 101.4).
            for &creature in &selected {
                let kind = crate::game::events::EventKind::CreatureKept { seat: self.active, creature };
                if let Some(cause) = super::cause(entry) {
                    crate::game::events::emit_caused(state, cause, kind)
                } else {
                    crate::game::events::emit(state, kind)
                }.map_err(|e| effect_error(entry, e))?;
            }
        }
        self.chosen.push(ApnapSeatChoice { seat: subject, selected });
        self.cursor += 1;
        if self.first_land_sacrificer().is_some() {
            return self.finish_commit(state, catalog, entry, None);
        }
        if let ApnapAction::SacrificeUnlessPay {generic} = self.selection.action
            && let Some(&next) = self.order.get(self.cursor)
        {
            self.active = next;
            self.mana = Some(Self::payment_request(entry,next,generic)?);
            return Ok(ApnapStep::AwaitingSeat(self));
        }
        while let Some(&next_seat) = self.order.get(self.cursor) {
            let has_choice = if let ApnapAction::KeepByType { mode, .. } = self.selection.action {
                KeepPlan::read(state, catalog, next_seat, mode)?.has_choice()
            } else if let Some(alt) = &self.selection.alternative_discard {
                let (eligible, _, fallback_count) = apnap_alternative_discard_sets(
                    state,
                    catalog,
                    entry,
                    &self.selection,
                    alt,
                    next_seat,
                )?;
                !eligible.is_empty() && fallback_count > 0
            } else {
                let eligible =
                    apnap_eligible_for(state, catalog, entry, &self.selection, next_seat)?;
                let next_count = resolve_apnap_count_for(
                    state,
                    catalog,
                    entry,
                    &self.selection,
                    eligible.len(),
                )?;
                apnap_bounds(&self.selection, next_count, eligible.len()).maximum > 0
            };
            if has_choice {
                self.active = apnap_choice_actor(entry, self.selection.action, next_seat)?;
                return Ok(ApnapStep::AwaitingSeat(self));
            }
            self.chosen.push(ApnapSeatChoice {
                seat: next_seat,
                selected: Vec::new(),
            });
            self.cursor += 1;
        }
        self.finish_commit(state, catalog, entry, None)
    }

    fn first_land_sacrificer(&self) -> Option<(SeatId, ObjectRef)> {
        if self.selection.action != ApnapAction::FirstLandSacrificeTopSource
            || self.cursor != self.chosen.len() || self.mana.is_some()
        {
            return None;
        }
        let (last, declined) = self.chosen.split_last()?;
        let [land] = last.selected.as_slice() else { return None };
        (self.order.get(self.cursor - 1) == Some(&last.seat)
            && self.active == last.seat
            && self.order.iter().zip(declined).all(|(seat, choice)| {
                *seat == choice.seat && choice.selected.is_empty()
            })).then_some((last.seat, *land))
    }

    fn source_top_proposal(
        state: &State,
        entry: &StackEntry,
    ) -> Result<Option<(crate::game::events::ZoneProposal, crate::game::events::ZoneOptions)>, Error> {
        use crate::game::events::{LibraryPlacement, ZoneOptions, ZoneProposal};
        use crate::game::state::LibraryPosition;
        let Some(object) = super::bindings::live_battlefield_source(state, entry) else {
            return Ok(None);
        };
        let proposal = ZoneProposal::for_object(state, object, Zone::Library, None)
            .map_err(|error| effect_error(entry, error))?;
        let options = ZoneOptions {
            library_positions: vec![LibraryPlacement { object, position: LibraryPosition::Top }],
            cause: entry.public_announcement,
            ..ZoneOptions::default()
        };
        Ok(Some((proposal, options)))
    }

    fn finish_source_top(
        self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        receipt: crate::game::events::EventId,
        progress: crate::game::events::ZoneProgress,
    ) -> Result<ApnapStep, Error> {
        use crate::game::events::{self, ZoneProgress};
        match progress {
            ZoneProgress::Complete(draft) => {
                events::commit_zone_change_with_demands(state, catalog, draft, std::collections::BTreeMap::new())
                    .map_err(|error| effect_error(entry, error))?;
                Ok(ApnapStep::Complete(true))
            }
            ZoneProgress::Awaiting(continuation) => Ok(ApnapStep::AwaitingMove(ApnapMove {
                request: self,
                continuation,
                sacrifice_receipt: Some(receipt),
            })),
        }
    }

    fn build_commit_batch(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<
        (
            Vec<crate::game::events::ZoneProposal>,
            Vec<SeatId>,
            crate::game::events::ZoneOptions,
            std::collections::BTreeMap<ObjectRef, crate::game::events::DepartureDemand>,
        ),
        Error,
    > {
        use crate::game::events::{DepartureDemand, ZoneOptions, ZoneProposal};
        let destination = apnap_destination(self.selection.action)?;
        let actor = entry.object.controller;
        let retain_demands = matches!(
            self.selection.action,
            ApnapAction::Discard
                | ApnapAction::DiscardCompareTypes { .. }
                | ApnapAction::Sacrifice
                | ApnapAction::DiscardOrLoseLife { .. }
                | ApnapAction::SacrificeOrLoseFour
                | ApnapAction::SacrificeGreatestPower { .. }
        | ApnapAction::SacrificeGreatestPowerGainLife
                | ApnapAction::KeepCreaturesByPower { .. }
                | ApnapAction::SacrificeGreatestManaValue
                | ApnapAction::ExileGreatestManaValue
                | ApnapAction::KeepThreeSacrificeRest
                | ApnapAction::KeepUpToThenSacrifice
                | ApnapAction::SacrificeLandLeaders
                | ApnapAction::SacrificeForSourceCounters
                | ApnapAction::KeepByType { .. }
                | ApnapAction::SacrificeUnlessPay { .. }
                | ApnapAction::FirstLandSacrificeTopSource
                | ApnapAction::Exile
        );
        let mut proposals = Vec::new();
        let mut owners = Vec::new();
        let mut demands = std::collections::BTreeMap::new();
        for record in &self.chosen {
            // The reply gives the first card to draw first. Library arrivals push
            // onto the top, so reverse only this player's ordered reply.
            let unchosen;
            let sacrificed;
            let mut selected = if let ApnapAction::KeepByType { mode, .. } = self.selection.action {
                unchosen = KeepPlan::read(state, catalog, record.seat, mode)?.sacrifice(&record.selected)?;
                unchosen.iter()
            } else if matches!(self.selection.action, ApnapAction::KeepThreeSacrificeRest
                | ApnapAction::KeepUpToThenSacrifice)
            {
                let domain = apnap_eligible_for(state, catalog, entry, &self.selection, record.seat)?;
                let kept: BTreeSet<_> = record.selected.iter().copied().collect();
                let count = resolve_apnap_count_for(state, catalog, entry, &self.selection, domain.len())?;
                let bounds = apnap_bounds(&self.selection, count, domain.len());
                if !(bounds.minimum..=bounds.maximum).contains(&kept.len())
                    || kept.len() != record.selected.len()
                    || !kept.iter().all(|object| domain.contains(object))
                {
                    return Err(invalid_state("kept permanent selection changed before sacrifice"));
                }
                unchosen = domain.into_iter().filter(|object| !kept.contains(object)).collect::<Vec<_>>();
                unchosen.iter()
            } else if matches!(self.selection.action, ApnapAction::KeepCreaturesByPower { .. }) {
                validate_kept_power(state, catalog, record.seat, self.selection.action, &record.selected)?;
                let keep: BTreeSet<_> = record.selected.iter().copied().collect();
                sacrificed = apnap_eligible_for(state, catalog, entry, &self.selection, record.seat)?
                    .into_iter().filter(|object| !keep.contains(object)).collect::<Vec<_>>();
                sacrificed.iter()
            } else {
                record.selected.iter()
            };
            while let Some(&object) = if self.selection.action == ApnapAction::LibraryTop {
                selected.next_back()
            } else {
                selected.next()
            } {
                let mut proposal = ZoneProposal::for_object(state, object, destination, None)
                    .map_err(|error| effect_error(entry, error))?;
                if matches!(self.selection.action, ApnapAction::Discard | ApnapAction::DiscardDrawCount | ApnapAction::DiscardGreatestLifeLoss | ApnapAction::DiscardCompareTypes { .. } | ApnapAction::DiscardOrLoseLife { .. }) {
                    proposal = proposal
                        .with_discard_actor(actor)
                        .map_err(|error| effect_error(entry, error))?;
                }
                proposals.push(proposal);
                owners.push(record.seat);
                if matches!(self.selection.action,
                    ApnapAction::SacrificeForLife { .. } | ApnapAction::SacrificeGreatestPowerGainLife)
                {
                    demands.insert(object, DepartureDemand { effective: true, ..DepartureDemand::default() });
                } else if retain_demands {
                    demands.insert(object, DepartureDemand::default());
                }
            }
        }
        let cause = if self.selection.action == ApnapAction::FirstLandSacrificeTopSource {
            Some(entry.public_announcement.ok_or_else(|| invalid_state("land sacrifice lacks its trigger placement"))?)
        } else {
            super::cause(entry)
        };
        let options = ZoneOptions { cause, ..ZoneOptions::default() };
        Ok((proposals, owners, options, demands))
    }

    fn finish_commit(
        self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        resumed: Option<crate::game::events::ZoneProgress>,
    ) -> Result<ApnapStep, Error> {
        use crate::game::events::{self, ZoneProgress};
        if let ApnapAction::CounterAttackChoice { goad } = self.selection.action {
            self.selection.validate()?;
            if resumed.is_some() || self.chosen.len() != self.order.len()
                || ordered_apnap_seats(state, catalog, entry, &self.selection)? != self.order
            {
                return Err(invalid_state("optional counters lost a player or cannot resume a zone move"));
            }
            let mut choices = Vec::new();
            for (&seat, record) in self.order.iter().zip(&self.chosen) {
                if record.seat != seat || record.selected.len() > 1 {
                    return Err(invalid_state("counter choices changed APNAP order or count"));
                }
                if let Some(&object) = record.selected.first() {
                    if !apnap_eligible_for(state, catalog, entry, &self.selection, seat)?.contains(&object) {
                        return Err(invalid_state("chosen creature no longer belongs to the player"));
                    }
                    choices.push((seat, object));
                }
            }
            if choices.is_empty() { return Ok(ApnapStep::Complete(false)); }
            let prepared = events::prepare_player_counter_choices(state, &choices, super::cause(entry))
                .map_err(|error| effect_error(entry, error))?;
            let receipts = events::commit_counters_with_catalog(state, catalog, prepared)
                .map_err(|error| effect_error(entry, error))?;
            if goad {
                let changed: Vec<_> = receipts.iter()
                    .filter(|receipt| receipt.update.after > receipt.update.before)
                    .map(|receipt| receipt.update.object).collect();
                super::goad::execute_goad_many(state, catalog, entry, &changed, false)?;
            } else {
                let protected = entry.object.controller;
                let player = state.player_mut(protected).map_err(|error| effect_error(entry, error))?;
                player.attack_truces.extend(choices.iter().map(|&(seat, _)| seat).filter(|&seat| seat != protected));
            }
            return Ok(ApnapStep::Complete(true));
        }
        if let ApnapAction::PlaceCounters { kind, amount } = self.selection.action {
            self.selection.validate()?;
            let [choice] = self.chosen.as_slice() else {
                return Err(invalid_state("Counter placement requires one chooser"));
            };
            if resumed.is_some()
                || ordered_apnap_seats(state, catalog, entry, &self.selection)? != [choice.seat]
            {
                return Err(invalid_state("Counter placement lost its chooser"));
            }
            let eligible = apnap_eligible_for(state, catalog, entry, &self.selection, choice.seat)?;
            let bounds = apnap_bounds(&self.selection, 1, eligible.len());
            if !(bounds.minimum..=bounds.maximum).contains(&choice.selected.len()) {
                return Err(invalid_state("Counter placement violates its choice bounds"));
            }
            let Some(&object) = choice.selected.first() else {
                return Ok(ApnapStep::Complete(false));
            };
            if !eligible.contains(&object) {
                return Err(invalid_state("Counter recipient changed before placement"));
            }
            let prepared = events::prepare_resolved_counters_with_actor(
                state,
                vec![events::ResolvedCounterLeg {
                    object,
                    counter: kind,
                    direction: events::CounterDirection::Place,
                    amount,
                    cause: super::cause(entry),
                }],
                Some(choice.seat),
            ).map_err(|error| effect_error(entry, error))?;
            let receipts = events::commit_counters_with_catalog(state, catalog, prepared)
                .map_err(|error| effect_error(entry, error))?;
            return Ok(ApnapStep::Complete(!receipts.is_empty()));
        }
        let (proposals, proposal_owners, options, demands) = self.build_commit_batch(state, catalog, entry)?;
        if resumed.is_none() && matches!(self.selection.action, ApnapAction::DiscardCompareTypes { .. }) {
            // All choices are locked before any card is revealed. The resulting
            // zone batch and its replacement continuations retain those choices.
            for choice in &self.chosen {
                if let [object] = choice.selected.as_slice() {
                    let card = state.object(*object)?;
                    if card.zone != Zone::Hand || card.owner != choice.seat {
                        return Err(invalid_state("shared-type discard lost its chosen hand card"));
                    }
                    let face = events::ExileFace { object: *object, definition: card.definition.clone() };
                    events::publish_hand_disclosure(state, super::cause(entry), events::EventKind::HandRevealed {
                        owner: choice.seat, contents: vec![face],
                    }).map_err(|error| effect_error(entry, error))?;
                }
            }
        }
        if proposals.is_empty() {
            if let ApnapAction::SacrificeUnlessPay {generic} = self.selection.action {
                for record in &self.chosen {
                    if self.has_paid(state,record.seat,generic)? {
                        return Ok(ApnapStep::Complete(true));
                    }
                }
            }
            return Ok(ApnapStep::Complete(apply_declined_payments(
                state, catalog, entry, self.selection.action,
                self.chosen.iter().filter(|choice| choice.selected.is_empty()).map(|choice| choice.seat),
            )?));
        }
        let progress = match resumed {
            Some(progress) => progress,
            None => events::prepare_zone_with_options(state, catalog, proposals, options)
                .map_err(|error| effect_error(entry, error))?,
        };
        let mut draft = match progress {
            ZoneProgress::Complete(draft) => draft,
            ZoneProgress::Awaiting(continuation) => {
                return Ok(ApnapStep::AwaitingMove(ApnapMove {
                    request: self,
                    continuation,
                    sacrifice_receipt: None,
                }));
            }
        };
        let mut draft = if matches!(self.selection.action, ApnapAction::KeepCreaturesByPower { .. }) {
            draft.as_effect_sacrifice().map_err(|e| effect_error(entry, e))?
        } else {
            draft
        };
        if matches!(self.selection.action,ApnapAction::SacrificeUnlessPay {..}) {
            draft.mark_opponent_sacrifices(state,&proposal_owners)
                .map_err(|error| effect_error(entry,error))?;
        }
        let arrivals = if matches!(self.selection.action,
            ApnapAction::KeepThreeSacrificeRest | ApnapAction::KeepByType { .. }
                | ApnapAction::KeepUpToThenSacrifice | ApnapAction::SacrificeLandLeaders
                | ApnapAction::SacrificeForSourceCounters | ApnapAction::Sacrifice | ApnapAction::SacrificeOrLoseFour | ApnapAction::SacrificeGreatestPower { .. }
                | ApnapAction::SacrificeGreatestManaValue | ApnapAction::SacrificeForLife { .. }
                | ApnapAction::SacrificeGreatestPowerGainLife
                | ApnapAction::FirstLandSacrificeTopSource)
        {
            events::commit_effect_sacrifices(state, catalog, draft, demands)
        } else {
            events::commit_zone_change_with_demands(state, catalog, draft, demands)
        }.map_err(|error| effect_error(entry, error))?;
        if self.selection.action == ApnapAction::FirstLandSacrificeTopSource {
            let [arrival] = arrivals.as_slice() else {
                return Err(invalid_state("first sacrifice requires one committed land move"));
            };
            let Some((proposal, options)) = Self::source_top_proposal(state, entry)? else {
                return Ok(ApnapStep::Complete(true));
            };
            let progress = events::prepare_zone_with_options(state, catalog, vec![proposal], options)
                .map_err(|error| effect_error(entry, error))?;
            return self.finish_source_top(state, catalog, entry, arrival.event, progress);
        }
        if matches!(self.selection.action,
            ApnapAction::SacrificeForLife { .. } | ApnapAction::SacrificeGreatestPowerGainLife)
        {
            let ([arrival], [choice]) = (arrivals.as_slice(), self.chosen.as_slice()) else {
                return Err(invalid_state("sacrifice life requires one committed departure"));
            };
            if choice.selected.as_slice() != [arrival.previous]
                || !matches!(events::event_at(state, arrival.event).map(|row| &row.kind),
                    Some(events::EventKind::ZoneChanged { from: Some(prior), details: Some(details), .. })
                        if *prior == arrival.previous && details.sacrificed)
            {
                return Err(invalid_state("life gain lost the committed sacrifice"));
            }
            let facts = events::departure(state, arrival.previous)
                .and_then(|receipt| receipt.effective())
                .ok_or_else(|| invalid_state("sacrifice missing its prior characteristics"))?;
            if facts.controller != choice.seat || !facts.has_type(CardType::Creature) {
                return Err(invalid_state("sacrifice did not belong to the chooser"));
            }
            let amount = if self.selection.action == ApnapAction::SacrificeGreatestPowerGainLife {
                facts.power
            } else {
                facts.toughness
            }.ok_or_else(|| invalid_state("sacrifice lacks its committed characteristic"))?;
            if amount > 0 {
                let beneficiary = if matches!(self.selection.action, ApnapAction::SacrificeForLife {
                    target_gains: true, ..
                }) { choice.seat } else { entry.object.controller };
                let source = super::bindings::source_facts(state, catalog, entry)?;
                events::apply_life_gain(state, catalog, beneficiary, amount as u32, source)
                    .map_err(|error| effect_error(entry, error))?;
            }
        }
        if matches!(self.selection.action, ApnapAction::Discard | ApnapAction::DiscardDrawCount | ApnapAction::DiscardGreatestLifeLoss | ApnapAction::DiscardCompareTypes { .. } | ApnapAction::DiscardOrLoseLife { .. }) {
            if arrivals.len() != proposal_owners.len() {
                return Err(invalid_state(
                    "APNAP discard commit returned a mismatched arrival count",
                ));
            }
            let actor = entry.object.controller;
            for &seat in &self.order {
                let seat_arrivals: Vec<_> = arrivals
                    .iter()
                    .zip(&proposal_owners)
                    .filter(|(_, owner)| **owner == seat)
                    .map(|(arrival, _)| arrival.clone())
                    .collect();
                if !seat_arrivals.is_empty() {
                    events::publish_effect_discard(
                        state,
                        catalog,
                        actor,
                        seat,
                        &seat_arrivals,
                        super::cause(entry),
                    )
                    .map_err(|error| effect_error(entry, error))?;
                }
            }
        }
        apply_declined_payments(
            state, catalog, entry, self.selection.action,
            self.chosen.iter().filter(|choice| choice.selected.is_empty()).map(|choice| choice.seat),
        )?;
        if let ApnapAction::DiscardCompareTypes { loss } = self.selection.action {
            let mut discarded = Vec::new();
            for arrival in &arrivals {
                let def = catalog.card(&arrival.departure.definition)
                    .ok_or_else(|| invalid_state("discarded card lacks its definition"))?;
                discarded.push((arrival.departure.owner, def.card_types.as_slice()));
            }
            let losses = shared_type_losses(&discarded, entry.object.controller, loss);
            if !losses.is_empty() {
                events::lose_life_batch(state, catalog, &losses, None, super::cause(entry))
                    .map_err(|error| effect_error(entry, error))?;
            }
        }
        Ok(ApnapStep::Complete(true))
    }
}

fn shared_type_losses(cards: &[(SeatId, &[CardType])], controller: SeatId, amount: u32) -> Vec<(SeatId, u32)> {
    let Some((_, own)) = cards.iter().find(|(seat, _)| *seat == controller) else {
        return Vec::new();
    };
    cards.iter().filter_map(|(seat, types)| {
        (*seat != controller && types.iter().any(|kind| own.contains(kind))).then_some((*seat, amount))
    }).collect()
}

impl ApnapMove {
    pub(crate) fn actor(&self) -> SeatId {
        self.continuation.choice().actor
    }

    pub(crate) fn path(&self) -> &InstructionPath {
        self.request.path()
    }

    pub(crate) fn choice(&self) -> &crate::game::events::ZoneChoice {
        self.continuation.choice()
    }

    pub(crate) fn validate(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        use crate::game::events::{self, EventKind};
        let (proposals, options) = if let Some(receipt) = self.sacrifice_receipt {
            self.request.validate_anchor(state, catalog, entry)?;
            let (actor, land) = self.request.first_land_sacrificer()
                .ok_or_else(|| invalid_state("source move lacks the first accepting player"))?;
            let event = events::event_at(state, receipt)
                .ok_or_else(|| invalid_state("source move lacks its sacrifice event"))?;
            if entry.public_announcement.is_none_or(|cause| cause >= receipt || event.cause != Some(cause))
                || !matches!(&event.kind, EventKind::ZoneChanged {
                    from: Some(from), origin: Zone::Battlefield, details: Some(details), ..
                } if *from == land && details.sacrificed && details.before.as_ref().is_some_and(
                    |facts| facts.controller == actor && facts.has_type(CardType::Land)
                ))
            {
                return Err(invalid_state("source move changed its sacrifice receipt"));
            }
            let (proposal, options) = ApnapChoice::source_top_proposal(state, entry)?
                .ok_or_else(|| invalid_state("source move lost its original battlefield object"))?;
            (vec![proposal], options)
        } else {
            self.request.validate_common(state, catalog, entry)?;
            let ready = if self.request.selection.action == ApnapAction::FirstLandSacrificeTopSource {
                self.request.first_land_sacrificer().is_some()
            } else {
                self.request.cursor == self.request.order.len()
                    && self.request.chosen.len() == self.request.order.len()
            };
            if !ready {
                return Err(invalid_state("held APNAP movement has not collected the required choices"));
            }
            let (proposals, _, options, _) = self.request.build_commit_batch(state, catalog, entry)?;
            (proposals, options)
        };
        if proposals != self.continuation.proposals() || &options != self.continuation.options() {
            return Err(invalid_state(
                "held APNAP movement changed its checked proposals or options",
            ));
        }
        crate::game::events::validate_zone_continuation(state, catalog, &self.continuation)
            .map_err(|error| effect_error(entry, error))
    }

    pub(crate) fn resume(
        self,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selected: crate::game::events::ZoneSelection,
    ) -> Result<ApnapStep, Error> {
        self.validate(state, catalog, entry)?;
        let progress =
            crate::game::events::resume_zone_change(state, catalog, self.continuation, selected)
                .map_err(|error| effect_error(entry, error))?;
        if let Some(receipt) = self.sacrifice_receipt {
            self.request.finish_source_top(state, catalog, entry, receipt, progress)
        } else {
            self.request.finish_commit(state, catalog, entry, Some(progress))
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::artifacts::{
        ActivationAccess, ActivationCost, ActivationResult, ActivationSpec, ActivationTiming,
        ManaCost, ManaOutput,
    };
    use crate::game::state::ObjectId;

    #[test]
    fn fixed_hand_putback_bounds_clip_to_hand_and_preserve_order() {
        let operand = PrivateOperand::Hand(HandSelection::PutCardBack { count:2, shuffle:false });
        for (available, required, ordered) in [(0,0,false),(1,1,false),(2,2,true),(5,2,true)] {
            assert_eq!(operand.bounds(available), ChoiceBounds { minimum:required, maximum:required, ordered });
        }
        assert!(HandSelection::PutCardBack { count:2, shuffle:true }.validate().is_err());
        assert!(HandSelection::PutCardBack { count:0, shuffle:false }.validate().is_err());
    }

    #[test]
    fn short_mandatory_hand_choice_counts_exact_available_cards() {
        let discard = PrivateOperand::Hand(HandSelection::Discard { count: 2 });
        assert_eq!(
            discard.bounds(1),
            ChoiceBounds {
                minimum: 1,
                maximum: 1,
                ordered: false
            }
        );
        assert_eq!(
            discard.bounds(0),
            ChoiceBounds {
                minimum: 0,
                maximum: 0,
                ordered: false
            }
        );
    }

    #[test]
    fn search_rules_roundtrip_reject_forgery_and_preserve_placement() {
        use LibrarySearchRule::*;
        for rule in [
            DistinctCreatures, DistinctBasicLandsOrTowns, DistinctAuras,
            DistinctDragonsExcept { name: "Excluded".into() },
            CreaturePowerAtMostTwo, CreatureToughnessAtMostTwo, CreaturePowerOrToughnessAtLeastSix,
            ManaArtifactOrBasicLand, BasicPlainsTappedIfBehind,
            SmallArtifactToBattlefield, LandTappedOtherwiseCreatureToHand,
        ] {
            let mut selection = rule.selection();
            selection.validate().unwrap();
            let restored: LibrarySelection = serde_json::from_slice(&serde_json::to_vec(&selection).unwrap()).unwrap();
            assert_eq!(restored, selection);
            if let LibrarySelection::SearchLibrary { filter, reveal, .. } = &mut selection {
                assert!(!filter.is_empty());
                assert!(filter.validate().is_err());
                *reveal = !*reveal;
            }
            assert!(selection.validate().is_err());
        }
        let mut seen = BTreeSet::new();
        assert!(insert_distinct_name(&mut seen, "One // Two"));
        assert!(!insert_distinct_name(&mut seen, "two"));
        assert!(insert_distinct_name(&mut seen, "Three"));
        for (rule, land, mv, behind, want) in [
            (LandTappedOtherwiseCreatureToHand, true, 0, false, Placement::BattlefieldTapped),
            (LandTappedOtherwiseCreatureToHand, false, 0, true, Placement::Hand),
            (SmallArtifactToBattlefield, false, 2, false, Placement::Battlefield),
            (SmallArtifactToBattlefield, false, 3, true, Placement::Hand),
            (BasicPlainsTappedIfBehind, true, 0, false, Placement::Hand),
            (BasicPlainsTappedIfBehind, true, 0, true, Placement::BattlefieldTapped),
        ] {
            assert_eq!(conditional_placement(&rule, land, Some(mv), behind).unwrap(), want);
        }
        assert!(conditional_placement(&SmallArtifactToBattlefield, false, None, true).is_err());
    }

    #[test]
    fn ordered_split_selection_preserves_ordinals_and_unrestricted_minimum() {
        use LibrarySearchDestination::*;
        assert_eq!([0, 1, 2].map(|i| FirstTwoTappedRestHand.for_ordinal(i)), [BattlefieldTapped, BattlefieldTapped, Hand]);
        assert_eq!([0, 1, 2].map(|i| FirstTappedRestHand.for_ordinal(i)), [BattlefieldTapped, Hand, Hand]);
        assert_eq!([0, 1].map(|i| FirstHandRestGraveyard.for_ordinal(i)), [Hand, Graveyard]);
        let selection = |ordered, reveal| LibrarySelection::SearchLibrary {
            filter: LibraryCardFilter::default(),
            max_count: 2,
            max_count_expr: None,
            destination: FirstHandRestGraveyard,
            ordered,
            reveal,
            exile_free_cast_this_turn: false,
        };
        assert!(selection(false, false).validate().is_err());
        assert!(selection(true, true).validate().is_err());
        let mandatory = selection(true, false);
        mandatory.validate().unwrap();
        assert_eq!(mandatory.selection_bounds(1), (1, 1, true));
        assert_eq!(mandatory.selection_bounds(3), (2, 2, true));
        let operand = PrivateOperand::Library(mandatory);
        for n in 0..=3 {
            let bounds = operand.bounds(n);
            assert_eq!((bounds.minimum, bounds.maximum, bounds.ordered), (n.min(2), n.min(2), true));
        }
    }

    #[test]
    fn split_search_preserves_authored_first_role_and_reveals_only_chosen_rows() {
        let object = ObjectRef {
            id: ObjectId(11),
            incarnation: 3,
        };
        let first = search_move(object, LandPlacement::FirstTappedSecondToHand, 0);
        let second = search_move(object, LandPlacement::FirstTappedSecondToHand, 1);
        assert_eq!(
            first,
            ChosenMove {
                object,
                placement: Placement::BattlefieldTapped,
                reveal: true
            }
        );
        assert_eq!(
            second,
            ChosenMove {
                object,
                placement: Placement::Hand,
                reveal: true
            }
        );
        assert!(!search_move(object, LandPlacement::Battlefield, 0).reveal);
    }

    #[test]
    fn discard_plan_attaches_actor_and_leaves_non_discard_untagged() {
        use crate::game::artifacts::{
            AbilityDefinition, AbilityKind, CardProvenance, ManaColor, ManaCost,
            fixture_catalog_with_tokens,
        };
        use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

        let pin = "1".repeat(64);
        let card_id = "20000000-0000-0000-0000-000000000001";
        let def = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: card_id.into(),
            name: "Hand Card".into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: Some(2),
            toughness: Some(2),
            keywords: vec![],
            colors: vec![ManaColor::Green],
            color_identity: vec![ManaColor::Green],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{card_id}:spell"),
                kind: AbilityKind::Spell,
                targets: vec![],
                instructions: vec![],
                costs: None,
                modes: vec![],
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: vec![],
            }],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
                saga_final_chapter: None,
        };
        let catalog = fixture_catalog_with_tokens(vec![def], vec![]).unwrap();
        let owner = SeatId(0);
        let opponent = SeatId(1);
        let state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "private-discard-actor".into(),
                seed: 1,
                first_player: owner,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![FixtureCard {
                    definition: card_id.into(),
                    owner,
                    controller: owner,
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .unwrap();
        let card = state
            .card(state.objects_in(owner, Zone::Hand)[0])
            .unwrap()
            .reference();
        let entry = StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            previous_effect_result: None,
            action_announcement: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                controller: opponent,
                kind: StackKind::Spell,
                source: None,
                program: ProgramRef {
                    card: card_id.into(),
                    ability: Some(format!("{card_id}:spell")),
                },
                targets: vec![],
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        };

        let discard = AcceptedPrivateChoice::Hand(vec![ChosenMove {
            object: card,
            placement: Placement::GraveyardAsDiscard,
            reveal: false,
        }]);
        let (self_proposals, _, _) = discard.zone_proposals(&state, &entry, owner, owner).unwrap();
        assert_eq!(self_proposals[0].discard_actor, Some(owner));
        assert!(!self_proposals[0].is_opponent_discard());

        let (opp_proposals, _, _) = discard
            .zone_proposals(&state, &entry, owner, opponent)
            .unwrap();
        assert_eq!(opp_proposals[0].discard_actor, Some(opponent));
        assert!(opp_proposals[0].is_opponent_discard());

        let put_land = AcceptedPrivateChoice::Hand(vec![ChosenMove {
            object: card,
            placement: Placement::Battlefield,
            reveal: false,
        }]);
        let (land_proposals, _, _) = put_land
            .zone_proposals(&state, &entry, owner, opponent)
            .unwrap();
        assert_eq!(land_proposals[0].discard_actor, None);

        let top_rest_graveyard = AcceptedPrivateChoice::SelectTopAndRest {
            chosen: Vec::new(),
            keep_top: Vec::new(),
            put_bottom: Vec::new(),
            put_graveyard: vec![ChosenMove {
                object: card,
                placement: Placement::Graveyard,
                reveal: false,
            }],
        };
        let (rest_proposals, _, rest_revealed) = top_rest_graveyard
            .zone_proposals(&state, &entry, owner, opponent)
            .unwrap();
        assert_eq!(rest_proposals[0].discard_actor, None);
        assert!(rest_revealed.is_empty());

        let to_top = AcceptedPrivateChoice::Hand(vec![ChosenMove {
            object: card,
            placement: Placement::LibraryTop,
            reveal: false,
        }]);
        let (top_proposals, _, top_revealed) = to_top
            .zone_proposals(&state, &entry, owner, opponent)
            .unwrap();
        assert_eq!(top_proposals[0].destination, Zone::Library);
        assert_eq!(top_proposals[0].discard_actor, None);
        assert!(top_revealed.is_empty());

        let bottom = AcceptedPrivateChoice::Hand(vec![ChosenMove {
            object:card, placement:Placement::LibraryBottom, reveal:false,
        }]);
        let (proposals, options, reveals) = bottom.zone_proposals(&state,&entry,owner,opponent).unwrap();
        assert!(reveals.is_empty());
        assert_eq!(proposals[0].discard_actor,None);
        assert_eq!(options.library_positions[0].position,crate::game::state::LibraryPosition::Bottom);
        let hand_revealed = search_move(card, LandPlacement::HandRevealed, 0);
        assert_eq!(
            hand_revealed,
            ChosenMove {
                object: card,
                placement: Placement::Hand,
                reveal: true,
            }
        );

        let apnap_discard = ApnapChoice {
            mana:None,
            stack: entry.id,
            path: InstructionPath::flat(0).unwrap(),
            selection: ApnapSelection {
                players: crate::game::artifacts::RecipientRef::AllPlayers,
                zone: ApnapZone::Hand,
                predicate: crate::game::artifacts::ObjectPredicate {
                    zones: vec![Zone::Hand],
                    ..crate::game::artifacts::ObjectPredicate::default()
                },
                count: 1,
                count_expr: None,
                alternative_discard: None,
                minimum: None,
                hidden: true,
                action: ApnapAction::Discard,
            },
            order: vec![owner, opponent],
            cursor: 2,
            active: opponent,
            chosen: vec![
                ApnapSeatChoice {
                    seat: owner,
                    selected: vec![card],
                },
                ApnapSeatChoice {
                    seat: opponent,
                    selected: Vec::new(),
                },
            ],
        };
        let (apnap_proposals, apnap_owners, _, apnap_demands) =
            apnap_discard.build_commit_batch(&state, &catalog, &entry).unwrap();
        assert_eq!(apnap_owners, vec![owner]);
        assert_eq!(apnap_proposals[0].discard_actor, Some(opponent));
        assert!(apnap_proposals[0].is_opponent_discard());
        assert!(apnap_demands.contains_key(&card));
    }

    #[test]
    fn search_library_bounds_follow_fail_to_find_and_destination_mapping() {
        let unrestricted = LibrarySelection::SearchLibrary {
            filter: LibraryCardFilter::default(),
            max_count: 1,
            destination: LibrarySearchDestination::Hand,
            reveal: false,
            max_count_expr: None,
            ordered: false,
            exile_free_cast_this_turn: false,
        };
        assert!(is_executable_library_selection(&unrestricted));
        let op = PrivateOperand::Library(unrestricted);
        assert_eq!(op.scope(), PrivateZoneScope::Library);
        assert_eq!(
            op.bounds(3),
            ChoiceBounds {
                minimum: 1,
                maximum: 1,
                ordered: false,
            }
        );
        assert_eq!(
            op.bounds(0),
            ChoiceBounds {
                minimum: 0,
                maximum: 0,
                ordered: false,
            }
        );

        let restricted = LibrarySelection::SearchLibrary {
            filter: LibraryCardFilter {
                types_all: vec![CardType::Creature],
                ..LibraryCardFilter::default()
            },
            max_count: 2,
            destination: LibrarySearchDestination::BattlefieldTapped,
            reveal: true,
            max_count_expr: None,
            ordered: false,
            exile_free_cast_this_turn: false,
        };
        assert!(is_executable_library_selection(&restricted));
        assert_eq!(
            PrivateOperand::Library(restricted).bounds(5),
            ChoiceBounds {
                minimum: 0,
                maximum: 2,
                ordered: false,
            }
        );

        assert_eq!(
            search_destination_placement(LibrarySearchDestination::Hand),
            Placement::Hand
        );
        assert_eq!(
            search_destination_placement(LibrarySearchDestination::Battlefield),
            Placement::Battlefield
        );
        assert_eq!(
            search_destination_placement(LibrarySearchDestination::BattlefieldTapped),
            Placement::BattlefieldTapped
        );
        assert_eq!(
            search_destination_placement(LibrarySearchDestination::Graveyard),
            Placement::Graveyard
        );
        assert_eq!(
            search_destination_placement(LibrarySearchDestination::LibraryTop),
            Placement::LibraryTop
        );
        assert_eq!(
            search_destination_placement(LibrarySearchDestination::LibraryThird),
            Placement::LibraryThird
        );
        assert!(LibrarySearchDestination::LibraryTop.shuffles_before_placement());
        assert!(LibrarySearchDestination::LibraryThird.shuffles_before_placement());
        assert!(!LibrarySearchDestination::Hand.shuffles_before_placement());

        // Dynamic max_count_expr clamps bounds to the resolved value (including 0).
        let dynamic = PrivateOperand::Library(LibrarySelection::SearchLibrary {
            filter: LibraryCardFilter {
                types_all: vec![CardType::Land],
                ..LibraryCardFilter::default()
            },
            max_count: u16::MAX,
            max_count_expr: Some(crate::game::artifacts::quantity::AmountExpr::Fixed(2)),
            destination: LibrarySearchDestination::BattlefieldTapped,
            reveal: false,
            ordered: false,
            exile_free_cast_this_turn: false,
        });
        assert_eq!(
            dynamic.bounds_with_max(5, Some(0)),
            ChoiceBounds { minimum: 0, maximum: 0, ordered: false }
        );
        assert_eq!(
            dynamic.bounds_with_max(5, Some(2)),
            ChoiceBounds { minimum: 0, maximum: 2, ordered: false }
        );
        assert_eq!(
            dynamic.bounds_with_max(1, Some(4)),
            ChoiceBounds { minimum: 0, maximum: 1, ordered: false }
        );

        // Ordered LibraryTop search (Dwarven Recruiter / Goblin Recruiter).
        let ordered_top = LibrarySelection::SearchLibrary {
            filter: LibraryCardFilter {
                subtypes_any: vec!["goblin".to_string()],
                ..LibraryCardFilter::default()
            },
            max_count: u16::MAX,
            max_count_expr: None,
            destination: LibrarySearchDestination::LibraryTop,
            reveal: true,
            ordered: true,
            exile_free_cast_this_turn: false,
        };
        assert!(ordered_top.validate().is_ok());
        assert_eq!(
            PrivateOperand::Library(ordered_top).bounds(3),
            ChoiceBounds { minimum: 0, maximum: 3, ordered: true }
        );

        // Reject ordered=true on non-library_top destinations and exile_free_cast on non-exile.
        assert!(LibrarySelection::SearchLibrary {
            filter: LibraryCardFilter::default(),
            max_count: 1,
            max_count_expr: None,
            destination: LibrarySearchDestination::Hand,
            reveal: false,
            ordered: true,
            exile_free_cast_this_turn: false,
        }
        .validate()
        .is_err());
        assert!(LibrarySelection::SearchLibrary {
            filter: LibraryCardFilter::default(),
            max_count: 1,
            max_count_expr: None,
            destination: LibrarySearchDestination::Hand,
            reveal: false,
            ordered: false,
            exile_free_cast_this_turn: true,
        }
        .validate()
        .is_err());
    }

    #[test]
    fn land_with_a_basic_land_type_does_not_require_the_basic_supertype() {
        let mut land = CardDefinition {
            layout: Default::default(), secondary_face: None, snow: false, world: false,
            id: "6d0ea4f1-8d50-4fc1-8ac1-001bfb75869e".into(),
            name: "Typed nonbasic land".into(), card_types: vec![CardType::Land],
            legendary: false, basic: false, token: false, subtypes: vec!["forest".into(), "island".into()],
            power: None, toughness: None, keywords: vec![], colors: vec![], color_identity: vec![],
            mana_cost: None, aura_enchant: None, saga_final_chapter: None, abilities: vec![],
            source: crate::game::artifacts::fixture_card_provenance(),
        };
        assert!(matches_land_selector(&land, Some(LandSelector::HasBasicLandType)));
        assert!(!matches_land_selector(&land, Some(LandSelector::Basic)));
        land.subtypes = vec!["desert".into()];
        assert!(!matches_land_selector(&land, Some(LandSelector::HasBasicLandType)));
    }

    #[test]
    fn library_card_filter_evaluates_all_fields_and_announced_x() {
        use crate::game::artifacts::object_predicate::ManaValueFilter;
        use crate::game::artifacts::{AbilityDefinition, AbilityKind, CardProvenance, ManaColor, ManaCost};

        let pin = "1".repeat(64);
        let creature = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: true,
            world: false,
            id: "20000000-0000-0000-0000-000000000010".into(),
            name: "Snow Elf".into(),
            card_types: vec![CardType::Creature],
            legendary: true,
            basic: false,
            token: false,
            subtypes: vec!["Elf".into(), "Scout".into()],
            power: Some(2),
            toughness: Some(2),
            keywords: vec![],
            colors: vec![ManaColor::Green],
            color_identity: vec![ManaColor::Green],
            mana_cost: Some(ManaCost {
                generic: 2,
                colored: [0, 0, 0, 0, 1, 0],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: "20000000-0000-0000-0000-000000000010:spell".into(),
                kind: AbilityKind::Spell,
                targets: vec![],
                instructions: vec![],
                costs: None,
                modes: vec![],
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: vec![],
            }],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
                saga_final_chapter: None,
        };
        use LibrarySearchRule::*;
        assert!(qualified_library_result(&CreaturePowerAtMostTwo, &creature, "Test", Some(2), Some(3)));
        assert!(!qualified_library_result(&CreatureToughnessAtMostTwo, &creature, "Test", Some(2), Some(3)));
        assert!(qualified_library_result(&CreaturePowerOrToughnessAtLeastSix, &creature, "Test", Some(1), Some(6)));
        assert!(!qualified_library_result(&CreaturePowerOrToughnessAtLeastSix, &creature, "Test", Some(5), Some(5)));
        assert!(!qualified_library_result(&DistinctDragonsExcept { name:"Test".into() }, &creature, "Test", None, None));
        assert!(!qualified_library_result(&ManaArtifactOrBasicLand, &creature, "Test", None, None));
        let mut basic = creature.clone();
        basic.card_types = vec![CardType::Land];
        basic.basic = true;
        assert!(qualified_library_result(&ManaArtifactOrBasicLand, &basic, "Land", None, None));
        let filter = LibraryCardFilter {
            types_all: vec![CardType::Creature],
            types_any: vec![CardType::Artifact, CardType::Creature],
            subtypes_all: vec!["elf".into()],
            subtypes_any: vec!["wizard".into(), "scout".into()],
            supertypes_all: vec!["legendary".into(), "snow".into()],
            colors_any: vec![ManaColor::Green],
            colorless: Some(false),
            names: vec!["snow elf".into()],
            mana_value: Some(ManaValueFilter::AtMost(3)),
            mana_value_at_most_announced_x: true,
            any_of: vec![LibraryCardFilter {
                subtypes_all: vec!["scout".into()],
                ..LibraryCardFilter::default()
            }],
            ..LibraryCardFilter::default()
        };
        assert!(matches_library_card_filter(&creature, &filter, Some(3), None));
        assert!(!matches_library_card_filter(&creature, &filter, Some(2), None));
        assert!(!matches_library_card_filter(&creature, &filter, None, None));
        let excluded_type = LibraryCardFilter {
            excluded_types: vec![CardType::Creature],
            ..LibraryCardFilter::default()
        };
        assert!(!matches_library_card_filter(&creature, &excluded_type, None, None));
        let excluded_supertype = LibraryCardFilter {
            excluded_supertypes: vec!["legendary".into()],
            ..LibraryCardFilter::default()
        };
        assert!(!matches_library_card_filter(
            &creature,
            &excluded_supertype,
            None,
            None
        ));
        let discarded_filter = LibraryCardFilter {
            mana_value_equal_discarded_source: true,
            ..LibraryCardFilter::default()
        };
        assert!(matches_library_card_filter(
            &creature,
            &discarded_filter,
            None,
            Some(3)
        ));
        assert!(!matches_library_card_filter(
            &creature,
            &discarded_filter,
            None,
            Some(2)
        ));
        assert!(!matches_library_card_filter(
            &creature,
            &discarded_filter,
            None,
            None
        ));
    }


    #[test]
    fn transmute_discarded_source_mana_value_filters_library_and_respects_cr_701_9c() {
        use crate::game::artifacts::activation_requirements::ActivationRequirements;
        use crate::game::artifacts::cost::{
            CostDeclaration, CostSlotId, PaidCostReceipt, PaidObjectCost,
        };
        use crate::game::artifacts::{
            AbilityKind, CardProvenance, ManaColor, fixture_ability,
            fixture_catalog_v6_with_tokens,
        };
        use crate::game::events::{
            DepartureCause, DepartureDemand, PaidDepartureKind, ZoneProposal, move_zone_for_cost,
        };
        use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

        let pin = "1".repeat(64);
        let transmute_two_id = "20000000-0000-0000-0000-000000000101";
        let transmute_zero_id = "20000000-0000-0000-0000-000000000102";
        let land_id = "20000000-0000-0000-0000-000000000103";
        let mv2_id = "20000000-0000-0000-0000-000000000104";
        let mv3_id = "20000000-0000-0000-0000-000000000105";

        let make_search_op = || Operation::Library {
            instruction: LibraryInstruction::Selection {
                selection: LibrarySelection::SearchLibrary {
                    filter: LibraryCardFilter {
                        mana_value_equal_discarded_source: true,
                        ..LibraryCardFilter::default()
                    },
                    max_count: 1,
                    destination: LibrarySearchDestination::Hand,
                    reveal: true,
                    max_count_expr: None,
                    ordered: false,
                    exile_free_cast_this_turn: false,
                },
            },
        };
        let make_transmute_ability = |id: &str| {
            fixture_ability(
                format!("{id}:transmute"),
                AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::HandOwner,
                        timing: ActivationTiming::Sorcery,
                        cost: ActivationCost {
                            mana: ManaCost {
                                generic: 1,
                                colored: [0, 2, 0, 0, 0, 0],
                            },
                            tap_source: false,
                            untap_source: false,
                            sacrifice_source: false,
                            exile_source: false,
                            discard_source: true,
                            life_payment: 0,
                            loyalty_delta: None,
                            crew_power: None,
                            energy_payment: 0,
                            selected_cost: None,
                            station: None,
                        },
                        result: ActivationResult::Stack,
                        spend_restriction: None,
                        requirements: ActivationRequirements::default(),
                    },
                },
                vec![],
                vec![make_search_op()],
            )
        };
        let make_card = |id: &str,
                         name: &str,
                         card_types: Vec<CardType>,
                         mana_cost: Option<ManaCost>,
                         extra_ab| {
            let mut abilities = if card_types == vec![CardType::Land] {
                vec![fixture_ability(
                    format!("{id}:mana"),
                    AbilityKind::Activated {
                        activation: crate::game::artifacts::ActivationSpec::from_v1(
                            ManaColor::Colorless,
                        ),
                    },
                    vec![],
                    vec![],
                )]
            } else {
                let spell_instructions = if card_types
                    .iter()
                    .any(|t| matches!(t, CardType::Instant | CardType::Sorcery))
                {
                    vec![Operation::Draw { amount: 1 }]
                } else {
                    vec![]
                };
                vec![fixture_ability(
                    format!("{id}:spell"),
                    AbilityKind::Spell,
                    vec![],
                    spell_instructions,
                )]
            };
            if let Some(ab) = extra_ab {
                abilities.push(ab);
            }
            let is_land = card_types.contains(&CardType::Land);
            CardDefinition {
                layout: Default::default(),
                secondary_face: None,
                snow: false,
                world: false,
                id: id.into(),
                name: name.into(),
                card_types,
                legendary: false,
                basic: false,
                token: false,
                subtypes: vec![],
                power: None,
                toughness: None,
                keywords: vec![],
                colors: if is_land {
                    vec![]
                } else {
                    vec![ManaColor::Blue]
                },
                color_identity: vec![ManaColor::Blue],
                mana_cost,
                aura_enchant: None,
                abilities,
                source: CardProvenance {
                    oracle_source_hash: pin.clone(),
                    rulings_source_hash: pin.clone(),
                    card_program_fingerprint: pin.clone(),
                    commander_legal: true,
                },
                saga_final_chapter: None,
            }
        };

        let catalog = fixture_catalog_v6_with_tokens(
            vec![
                make_card(
                    transmute_two_id,
                    "Muddle Fixture",
                    vec![CardType::Instant],
                    Some(ManaCost {
                        generic: 0,
                        colored: [0, 2, 0, 0, 0, 0],
                    }),
                    Some(make_transmute_ability(transmute_two_id)),
                ),
                make_card(
                    transmute_zero_id,
                    "Tolaria Fixture",
                    vec![CardType::Land],
                    None,
                    Some(make_transmute_ability(transmute_zero_id)),
                ),
                make_card(land_id, "Zero Land", vec![CardType::Land], None, None),
                make_card(
                    mv2_id,
                    "Two Drop",
                    vec![CardType::Instant],
                    Some(ManaCost {
                        generic: 1,
                        colored: [0, 1, 0, 0, 0, 0],
                    }),
                    None,
                ),
                make_card(
                    mv3_id,
                    "Three Drop",
                    vec![CardType::Sorcery],
                    Some(ManaCost {
                        generic: 2,
                        colored: [0, 1, 0, 0, 0, 0],
                    }),
                    None,
                ),
            ],
            vec![],
        )
        .expect("v6 catalog with transmute fixtures");

        let owner = SeatId(0);
        let opponent = SeatId(1);
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "transmute-mv-filter".into(),
                seed: 1,
                first_player: owner,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    FixtureCard {
                        definition: transmute_two_id.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: transmute_zero_id.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: land_id.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Library,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: mv2_id.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Library,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: mv3_id.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Library,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .expect("fixture state");

        let find_ref = |state: &State, zone: Zone, def_id: &str| {
            state
                .objects_in(owner, zone)
                .into_iter()
                .map(|&id| state.card(id).unwrap())
                .find(|card| card.definition == def_id)
                .unwrap()
                .reference()
        };
        let land_ref = find_ref(&state, Zone::Library, land_id);
        let mv2_ref = find_ref(&state, Zone::Library, mv2_id);
        let src_two = find_ref(&state, Zone::Hand, transmute_two_id);
        let src_zero = find_ref(&state, Zone::Hand, transmute_zero_id);

        let discard_and_entry =
            |state: &mut State, source: ObjectRef, card_id: &str, stack_id: u64| {
                let ability_id = format!("{card_id}:transmute");
                let proposal =
                    ZoneProposal::for_object(state, source, Zone::Graveyard, None).unwrap();
                let arrival = move_zone_for_cost(
                    state,
                    &catalog,
                    proposal,
                    DepartureCause::PaidCost {
                        payer: owner,
                        ability: ability_id.clone(),
                        cost_slot: CostSlotId::SOURCE,
                        operation: PaidDepartureKind::Discard,
                    },
                    DepartureDemand {
                        effective: true,
                        ..DepartureDemand::default()
                    },
                )
                .unwrap();
                let entry = StackEntry {
                    id: StackId(stack_id),
                    note: None,
                    public_announcement: None,
                    paid_cost: Some(PaidCostReceipt {
                        payer: owner,
                        announced_source: source,
                        ability: ability_id.clone(),
                        declaration: CostDeclaration::default(),
                        mana_spent: [0, 2, 0, 0, 0, 1],
                        spent_sources: Vec::new(),
                        default_destination: None,
                        intrinsic_counter_prohibition: false,
                        objects: Vec::new(),
                        source_damage: None,
                        source_payment: Some(PaidObjectCost {
                            slot: CostSlotId::SOURCE,
                            occurrence: 0,
                            object: source,
                            departure_event: arrival.event,
                            tap_paid: false,
                        }),
                        counter: None,
                        activation_price: None,
                        granted_play: None,
                    }),
                    counter_target_snapshot: None,
                    is_copy: false,
                    ward_payment: None,
                    previous_effect_result: None,
                    action_announcement: None,
                    trigger_context: Default::default(),
                    trigger_source_damage: None,
                    triggered_modes: Vec::new(),
                    triggered_target_groups: Vec::new(),
                    triggered_damage_shares: Vec::new(),
                    trigger_declaration: None,
                    trigger_occurrence: None,
                    object: StackObject {
                        controller: owner,
                        kind: StackKind::ActivatedAbility,
                        source: Some(source),
                        program: ProgramRef {
                            card: card_id.into(),
                            ability: Some(ability_id),
                        },
                        targets: vec![],
                    },
                    instruction: 0,
                    targets_checked: true,
                    reflexive_body: Vec::new(),
                    reflexive_paid_x: None,
                };
                (entry, arrival.object)
            };

        let (entry_two, arrival_two) =
            discard_and_entry(&mut state, src_two, transmute_two_id, 1);
        let (entry_zero, _arrival_zero) =
            discard_and_entry(&mut state, src_zero, transmute_zero_id, 2);
        let domain = state
            .inspect_private_domain(owner, owner, PrivateZoneScope::Library)
            .unwrap();
        let operand = PrivateOperand::Library(LibrarySelection::SearchLibrary {
            filter: LibraryCardFilter {
                mana_value_equal_discarded_source: true,
                ..LibraryCardFilter::default()
            },
            max_count: 1,
            destination: LibrarySearchDestination::Hand,
            reveal: true,
            max_count_expr: None,
            ordered: false,
            exile_free_cast_this_turn: false,
        });
        let choice_two = PrivateChoice {
            stack: entry_two.id,
            path: InstructionPath::flat(0).unwrap(),
            operand: operand.clone(),
            domain: domain.clone(),
            resolved_max_count: None,
        };
        assert_eq!(
            choice_two.eligible(&state, &catalog, &entry_two).unwrap(),
            vec![mv2_ref]
        );
        // CR 701.19b / 702.53a: restricted search may fail to find.
        assert_eq!(
            choice_two.operand.bounds(1),
            ChoiceBounds {
                minimum: 0,
                maximum: 1,
                ordered: false,
            }
        );

        let choice_zero = PrivateChoice {
            stack: entry_zero.id,
            path: InstructionPath::flat(0).unwrap(),
            operand,
            domain,
            resolved_max_count: None,
        };
        assert_eq!(
            choice_zero.eligible(&state, &catalog, &entry_zero).unwrap(),
            vec![land_ref]
        );

        // CR 701.9c: face-down arrival without revelation to all seats yields undefined MV.
        state.object_mut(arrival_two).unwrap().face_down = true;
        state.object_mut(arrival_two).unwrap().revealed_to.clear();
        assert!(
            choice_two
                .eligible(&state, &catalog, &entry_two)
                .unwrap()
                .is_empty()
        );

        // Revealed to all in-game seats restores the discarded MV.
        state.object_mut(arrival_two).unwrap().revealed_to.insert(owner);
        state
            .object_mut(arrival_two)
            .unwrap()
            .revealed_to
            .insert(opponent);
        assert_eq!(
            choice_two.eligible(&state, &catalog, &entry_two).unwrap(),
            vec![mv2_ref]
        );

        // Missing paid_cost fails closed.
        let mut missing_receipt = entry_two.clone();
        missing_receipt.paid_cost = None;
        assert!(
            choice_two
                .eligible(&state, &catalog, &missing_receipt)
                .is_err()
        );
    }

    #[test]
    fn opponent_discards_use_actual_counts_and_all_greatest_ties() {
        let a = SeatId(0);
        let b = SeatId(1);
        let c = SeatId(2);
        assert_eq!(greatest_discard_losses(vec![(a, 4), (b, 1), (c, 4)]), vec![(a, 4), (c, 4)]);
        assert!(greatest_discard_losses(vec![(a, 0)]).is_empty());
        assert!(greatest_discard_losses(vec![]).is_empty());
        for action in [ApnapAction::DiscardDrawCount, ApnapAction::DiscardGreatestLifeLoss] {
            let mut selection = ApnapSelection {
                players: RecipientRef::Opponents, zone: ApnapZone::Hand,
                predicate: ObjectPredicate { zones: vec![Zone::Hand], ..Default::default() },
                count: 1, count_expr: None, alternative_discard: None, minimum: None, hidden: true, action,
            };
            selection.validate().unwrap();
            assert_eq!(apnap_bounds(&selection, 1, 0).maximum, 0);
            assert_eq!(apnap_destination(action).unwrap(), Zone::Graveyard);
            selection.hidden = false;
            assert!(selection.validate().is_err());
        }
    }

    #[test]
    fn greatest_sacrifice_keeps_signed_ties_and_skips_empty_domains() {
        assert!(greatest_candidates::<u8>(vec![]).is_empty());
        assert_eq!(
            greatest_candidates(vec![(1, -2), (2, -1), (3, -3), (4, -1)]),
            vec![2, 4]
        );
        assert_eq!(greatest_candidates(vec![(1, 0), (2, 4), (3, 7)]), vec![3]);
    }

    #[test]
    fn apnap_library_top_caps_at_hand_size_and_keeps_order() {
        let selection = ApnapSelection {
            players: crate::game::artifacts::RecipientRef::AnnouncedTarget { slot: 0 },
            zone: ApnapZone::Hand,
            predicate: crate::game::artifacts::ObjectPredicate {
                zones: vec![Zone::Hand],
                ..crate::game::artifacts::ObjectPredicate::default()
            },
            count: 3,
            count_expr: None,
            alternative_discard: None,
            minimum: None,
            hidden: true,
            action: ApnapAction::LibraryTop,
        };
        assert!(selection.validate().is_ok());
        assert_eq!(apnap_destination(selection.action).unwrap(), Zone::Library);
        for size in 0..=4 {
            assert_eq!(
                apnap_bounds(&selection, 3, size),
                ChoiceBounds { minimum: size.min(3), maximum: size.min(3), ordered: true }
            );
        }
    }

    #[test]
    fn discard_payment_requires_full_count_or_decline_on_short_hands() {
        let payment = ApnapSelection {
            players: RecipientRef::Opponents, zone: ApnapZone::Hand,
            predicate: ObjectPredicate { zones: vec![Zone::Hand], ..ObjectPredicate::default() },
            count: 2, count_expr: None, alternative_discard: None, minimum: None,
            hidden: true, action: ApnapAction::DiscardOrLoseLife { loss: 6 },
        };
        payment.validate().unwrap();
        assert_eq!(apnap_bounds(&payment, 2, 1).maximum, 0);
        assert_eq!(apnap_bounds(&payment, 2, 3).maximum, 2);
        assert!(exact_payment_count(&payment, 0));
        assert!(!exact_payment_count(&payment, 1));
        assert!(exact_payment_count(&payment, 2));
        assert!(!exact_payment_count(&payment, 3));
        assert_eq!(declined_payment(payment.action), Some(6));
    }

    #[test]
    fn shared_type_discard_losses_once_per_matching_opponent() {
        let types = &[CardType::Creature, CardType::Artifact][..];
        let rows = [(SeatId(0), types), (SeatId(1), types),
            (SeatId(2), &[CardType::Land][..]), (SeatId(3), &[CardType::Artifact][..])];
        assert_eq!(shared_type_losses(&rows, SeatId(0), 3), vec![(SeatId(1), 3), (SeatId(3), 3)]);
        assert!(shared_type_losses(&rows[1..], SeatId(0), 3).is_empty());
    }

    #[test]
    fn apnap_bounds_honors_optional_minimum() {
        let base = ApnapSelection {
            players: crate::game::artifacts::RecipientRef::AllPlayers,
            zone: ApnapZone::Battlefield,
            predicate: crate::game::artifacts::ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..crate::game::artifacts::ObjectPredicate::default()
            },
            count: 3,
            count_expr: None,
            alternative_discard: None,
            minimum: None,
            hidden: false,
            action: ApnapAction::ReturnToHand,
        };
        assert_eq!(
            apnap_bounds(&base, 3, 2),
            ChoiceBounds {
                minimum: 2,
                maximum: 2,
                ordered: false,
            }
        );
        let optional = ApnapSelection {
            minimum: Some(0),
            ..base.clone()
        };
        assert_eq!(
            apnap_bounds(&optional, 3, 5),
            ChoiceBounds {
                minimum: 0,
                maximum: 3,
                ordered: false,
            }
        );
        let partial = ApnapSelection {
            minimum: Some(2),
            ..base
        };
        assert_eq!(
            apnap_bounds(&partial, 3, 1),
            ChoiceBounds {
                minimum: 1,
                maximum: 1,
                ordered: false,
            }
        );
    }

    #[test]
    fn top_filtered_to_hand_and_rest_filters_plans_shuffles_and_sends_rest_to_graveyard() {
        use crate::game::artifacts::{
            AbilityDefinition, AbilityKind, ActivationSpec, CardProvenance, ManaColor,
            ObjectPredicate, fixture_catalog_with_tokens,
        };
        use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

        let pin = "1".repeat(64);
        let land_id = "20000000-0000-0000-0000-000000000021";
        let creature_id = "20000000-0000-0000-0000-000000000022";
        let land_def = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: land_id.into(),
            name: "Forest".into(),
            card_types: vec![CardType::Land],
            legendary: false,
            basic: true,
            token: false,
            subtypes: vec!["forest".into()],
            power: None,
            toughness: None,
            keywords: vec![],
            colors: vec![],
            color_identity: vec![ManaColor::Green],
            mana_cost: None,
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{land_id}:mana"),
                kind: AbilityKind::Activated {
                    activation: ActivationSpec::from_v1(ManaColor::Green),
                },
                targets: vec![],
                instructions: vec![],
                costs: None,
                modes: vec![],
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: vec![],
            }],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin.clone(),
                commander_legal: true,
            },
                saga_final_chapter: None,
        };
        let creature_def = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: creature_id.into(),
            name: "Grizzly Bears".into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec!["bear".into()],
            power: Some(2),
            toughness: Some(2),
            keywords: vec![],
            colors: vec![],
            color_identity: vec![],
            mana_cost: Some(ManaCost {
                generic: 2,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{creature_id}:spell"),
                kind: AbilityKind::Spell,
                targets: vec![],
                instructions: vec![],
                costs: None,
                modes: vec![],
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: vec![],
            }],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
                saga_final_chapter: None,
        };
        let catalog = fixture_catalog_with_tokens(vec![land_def, creature_def], vec![]).unwrap();
        let owner = SeatId(0);
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "top-filtered-test".into(),
                seed: 7,
                first_player: owner,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    FixtureCard {
                        definition: creature_id.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Library,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: land_id.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Library,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: creature_id.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Library,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        let entry = StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            previous_effect_result: None,
            action_announcement: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                controller: owner,
                kind: StackKind::Spell,
                source: None,
                program: ProgramRef {
                    card: creature_id.into(),
                    ability: Some(format!("{creature_id}:spell")),
                },
                targets: vec![],
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        };

        let selection = LibrarySelection::TopFilteredToHandAndRest {
            look_count: 3,
            minimum: 0,
            maximum: 2,
            predicate: ObjectPredicate {
                zones: vec![Zone::Library],
                types_all: vec![CardType::Land],
                ..ObjectPredicate::default()
            },
            rest: LibraryRestDestination::Graveyard,
            random_remainder: false,
            selected_reveal: true,
            public_reveal: false,
        };
        assert!(is_executable_library_selection(&selection));
        let operand = PrivateOperand::Library(selection);
        assert_eq!(
            operand.scope(),
            PrivateZoneScope::LibraryTop { requested: 3 }
        );
        assert_eq!(
            operand.bounds(1),
            ChoiceBounds {
                minimum: 0,
                maximum: 1,
                ordered: false,
            }
        );

        let domain = state
            .inspect_private_domain(owner, owner, operand.scope())
            .unwrap();
        let choice = PrivateChoice {
            stack: entry.id,
            path: InstructionPath::flat(0).unwrap(),
            operand,
            domain,
            resolved_max_count: None,
        };

        let eligible = choice.eligible(&state, &catalog, &entry).unwrap();
        assert_eq!(eligible.len(), 1);
        let land_ref = eligible[0];

        let search = |rule: LibrarySearchRule| PrivateChoice {
            stack: entry.id,
            path: InstructionPath::flat(0).unwrap(),
            operand: PrivateOperand::Library(rule.selection()),
            domain: state.inspect_private_domain(owner, owner, PrivateZoneScope::Library).unwrap(),
            resolved_max_count: None,
        };
        let distinct = search(LibrarySearchRule::DistinctCreatures);
        let creatures = distinct.eligible(&state, &catalog, &entry).unwrap();
        assert_eq!(creatures.len(), 2);
        assert_ne!(creatures[0], creatures[1]);
        let before = serde_json::to_vec(&distinct).unwrap();
        let restored: PrivateChoice = serde_json::from_slice(&before).unwrap();
        assert_eq!(restored.validate_collection(&state, &catalog, &creatures).unwrap_err().code,
            ErrorCode::InvalidSelection);
        assert_eq!(serde_json::to_vec(&restored).unwrap(), before);
        restored.validate_collection(&state, &catalog, &creatures[..1]).unwrap();
        let conditional = search(LibrarySearchRule::LandTappedOtherwiseCreatureToHand);
        for (selected, placement) in [(land_ref, Placement::BattlefieldTapped), (creatures[0], Placement::Hand)] {
            let plan = conditional.checked_plan(&state, &catalog, vec![selected]).unwrap();
            assert_eq!(plan, AcceptedPrivateChoice::Search(vec![ChosenMove {
                object: selected, placement, reveal: true,
            }]));
        }

        // Choosing the matching land moves it to hand (revealed) and sends the
        // two non-matching creatures to the graveyard.
        let plan = choice.plan(vec![land_ref]).unwrap();
        match plan {
            AcceptedPrivateChoice::SelectTopAndRest {
                chosen,
                keep_top,
                put_bottom,
                put_graveyard,
            } => {
                assert_eq!(
                    chosen,
                    vec![ChosenMove {
                        object: land_ref,
                        placement: Placement::Hand,
                        reveal: true,
                    }]
                );
                assert!(keep_top.is_empty());
                assert!(put_bottom.is_empty());
                assert_eq!(put_graveyard.len(), 2);
                assert!(put_graveyard
                    .iter()
                    .all(|m| m.placement == Placement::Graveyard && !m.reveal));
            }
            other => panic!("unexpected plan: {other:?}"),
        }

        // Fail-to-find (`minimum == 0`): empty selection sends all 3 to graveyard.
        let fail_to_find = choice.plan(Vec::new()).unwrap();
        match fail_to_find {
            AcceptedPrivateChoice::SelectTopAndRest {
                chosen,
                keep_top,
                put_bottom,
                put_graveyard,
            } => {
                assert!(chosen.is_empty());
                assert!(keep_top.is_empty());
                assert!(put_bottom.is_empty());
                assert_eq!(put_graveyard.len(), 3);
            }
            other => panic!("unexpected plan: {other:?}"),
        }

        // Random remainder shuffle uses `state.random_below` and preserves the set.
        let mut to_shuffle = choice.domain.subjects().to_vec();
        let original_set: BTreeSet<ObjectRef> = to_shuffle.iter().copied().collect();
        let stream = format!("library-bottom-order:{}", owner.0);
        let rng_before = state.rng_position(Some(&stream));
        shuffle_objects(&mut state, &entry, &stream, &mut to_shuffle).unwrap();
        let rng_after = state.rng_position(Some(&stream));
        assert!(rng_after > rng_before);
        let shuffled_set: BTreeSet<ObjectRef> = to_shuffle.iter().copied().collect();
        assert_eq!(shuffled_set, original_set);
    }

    #[test]
    fn annihilator_declared_attack_resolves_defending_player_and_fails_closed() {
        use crate::game::artifacts::{
            AbilityDefinition, AbilityKind, CardProvenance, ObjectPredicate, RecipientRef,
            fixture_catalog_with_tokens,
        };
        use crate::game::combat::{self, AttackAssignment, AttackRecipient};
        use crate::game::events::TriggerContext;
        use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

        let pin = "1".repeat(64);
        let eldrazi_id = "20000000-0000-0000-0000-000000000031";
        let eldrazi_def = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: eldrazi_id.into(),
            name: "Eldrazi Attacker".into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec!["Eldrazi".into()],
            power: Some(5),
            toughness: Some(5),
            keywords: vec![],
            colors: vec![],
            color_identity: vec![],
            mana_cost: Some(ManaCost {
                generic: 6,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{eldrazi_id}:spell"),
                kind: AbilityKind::Spell,
                targets: vec![],
                instructions: vec![],
                costs: None,
                modes: vec![],
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: vec![],
            }],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        };
        let catalog = fixture_catalog_with_tokens(vec![eldrazi_def], vec![]).unwrap();
        let attacker_seat = SeatId(0);
        let defender_seat = SeatId(1);
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "annihilator-declared-attack".into(),
                seed: 31,
                first_player: attacker_seat,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![FixtureCard {
                    definition: eldrazi_id.into(),
                    owner: attacker_seat,
                    controller: attacker_seat,
                    zone: Zone::Battlefield,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .unwrap();
        let attacker_id = state.objects_in(attacker_seat, Zone::Battlefield)[0];
        let attacker = state.card(attacker_id).unwrap().reference();

        let make_selection = |count| ApnapSelection {
            players: RecipientRef::DeclaredAttack,
            zone: ApnapZone::Battlefield,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..ObjectPredicate::default()
            },
            count,
            count_expr: None,
            alternative_discard: None,
            minimum: None,
            hidden: false,
            action: ApnapAction::Sacrifice,
        };
        let annihilator_1 = make_selection(1);
        let annihilator_2 = make_selection(2);

        let mut entry = StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            previous_effect_result: None,
            action_announcement: None,
            trigger_context: TriggerContext::None,
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                controller: attacker_seat,
                kind: StackKind::TriggeredAbility,
                source: Some(attacker),
                program: ProgramRef {
                    card: eldrazi_id.into(),
                    ability: Some(format!("{eldrazi_id}:spell")),
                },
                targets: vec![],
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        };

        // Fail closed when no attack trigger context exists.
        assert!(ordered_apnap_seats(&state, &catalog, &entry, &annihilator_1).is_err());

        // With a live attack declaration, both Annihilator 1 and 2 resolve the
        // defending player only.
        state.begin_player_turn(attacker_seat).unwrap();
        combat::begin_combat(&mut state);
        combat::declare_attackers(
            &catalog,
            &mut state,
            attacker_seat,
            &[AttackAssignment {
                attacker,
                defender: defender_seat,
                permanent: None,
            }],
        )
        .unwrap();
        let declaration = combat::attack_scope_receipt(&state).unwrap();
        entry.trigger_context = TriggerContext::Attack {
            declaration,
            member: 0,
            attacker,
            recipient: AttackRecipient::Player(defender_seat),
        };
        assert_eq!(
            ordered_apnap_seats(&state, &catalog, &entry, &annihilator_1).unwrap(),
            vec![defender_seat]
        );
        assert_eq!(
            ordered_apnap_seats(&state, &catalog, &entry, &annihilator_2).unwrap(),
            vec![defender_seat]
        );
        assert_eq!(
            apnap_bounds(&annihilator_1, 1, 3),
            ChoiceBounds {
                minimum: 1,
                maximum: 1,
                ordered: false,
            }
        );
        assert_eq!(
            apnap_bounds(&annihilator_2, 2, 3),
            ChoiceBounds {
                minimum: 2,
                maximum: 2,
                ordered: false,
            }
        );
    }

    #[test]
    fn fixed_library_search_rule_gates_scope_needs_choice_and_validate() {
        use super::super::static_permissions::{
            LibrarySearchPlayerScope, LibrarySearchRuleMode, StaticActionPermission,
        };
        use crate::game::artifacts::{
            AbilityDefinition, AbilityKind, CardProvenance, ManaColor,
            fixture_catalog_v6_with_tokens,
        };
        use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

        let pin = "1".repeat(64);
        let tutor_id = "20000000-0000-0000-0000-000000000041";
        let orb_id = "20000000-0000-0000-0000-000000000042";
        let ashiok_id = "20000000-0000-0000-0000-000000000043";
        let mindcensor_id = "20000000-0000-0000-0000-000000000044";
        let card_id = "20000000-0000-0000-0000-000000000045";

        let search_op = Operation::Library {
            instruction: LibraryInstruction::Selection {
                selection: LibrarySelection::SearchLibrary {
                    filter: LibraryCardFilter::default(),
                    max_count: 1,
                    destination: LibrarySearchDestination::Hand,
                    reveal: false,
                    max_count_expr: None,
                    ordered: false,
                    exile_free_cast_this_turn: false,
                },
            },
        };
        let make_perm_card = |id: &str, name: &str, permission: StaticActionPermission| {
            CardDefinition {
                layout: Default::default(),
                secondary_face: None,
                snow: false,
                world: false,
                id: id.into(),
                name: name.into(),
                card_types: vec![CardType::Artifact],
                legendary: false,
                basic: false,
                token: false,
                subtypes: vec![],
                power: None,
                toughness: None,
                keywords: vec![],
                colors: vec![],
                color_identity: vec![],
                mana_cost: Some(ManaCost {
                    generic: 3,
                    colored: [0; 6],
                }),
                aura_enchant: None,
                abilities: vec![
                    AbilityDefinition {
                        id: format!("{id}:spell"),
                        kind: AbilityKind::Spell,
                        targets: vec![],
                        instructions: vec![],
                        costs: None,
                        modes: vec![],
                        mode_count: None,
                        min_modes: None,
                        max_modes: None,
                        allow_repeat_modes: false,
                        target_groups: vec![],
                    },
                    AbilityDefinition {
                        id: format!("{id}:perm"),
                        kind: AbilityKind::StaticActionPermission { permission },
                        targets: vec![],
                        instructions: vec![],
                        costs: None,
                        modes: vec![],
                        mode_count: None,
                        min_modes: None,
                        max_modes: None,
                        allow_repeat_modes: false,
                        target_groups: vec![],
                    },
                ],
                source: CardProvenance {
                    oracle_source_hash: pin.clone(),
                    rulings_source_hash: pin.clone(),
                    card_program_fingerprint: pin.clone(),
                    commander_legal: true,
                },
                saga_final_chapter: None,
            }
        };
        let tutor_def = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: tutor_id.into(),
            name: "Tutor".into(),
            card_types: vec![CardType::Sorcery],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: None,
            toughness: None,
            keywords: vec![],
            colors: vec![ManaColor::Black],
            color_identity: vec![ManaColor::Black],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{tutor_id}:spell"),
                kind: AbilityKind::Spell,
                targets: vec![],
                instructions: vec![search_op],
                costs: None,
                modes: vec![],
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: vec![],
            }],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin.clone(),
                commander_legal: true,
            },
            saga_final_chapter: None,
        };
        let filler_def = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: card_id.into(),
            name: "Filler".into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: Some(1),
            toughness: Some(1),
            keywords: vec![],
            colors: vec![],
            color_identity: vec![],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{card_id}:spell"),
                kind: AbilityKind::Spell,
                targets: vec![],
                instructions: vec![],
                costs: None,
                modes: vec![],
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: vec![],
            }],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin.clone(),
                commander_legal: true,
            },
            saga_final_chapter: None,
        };
        let orb_def = make_perm_card(
            orb_id,
            "Mindlock Orb",
            StaticActionPermission::FixedLibrarySearchRule {
                requires_complete_card_program: true,
                mode: LibrarySearchRuleMode::Prohibit,
                player_scope: LibrarySearchPlayerScope::All,
                top_count: None,
            },
        );
        let ashiok_def = make_perm_card(
            ashiok_id,
            "Ashiok, Dream Render",
            StaticActionPermission::FixedLibrarySearchRule {
                requires_complete_card_program: true,
                mode: LibrarySearchRuleMode::ProhibitControllerEffect,
                player_scope: LibrarySearchPlayerScope::Opponents,
                top_count: None,
            },
        );
        let mindcensor_def = make_perm_card(
            mindcensor_id,
            "Aven Mindcensor",
            StaticActionPermission::FixedLibrarySearchRule {
                requires_complete_card_program: true,
                mode: LibrarySearchRuleMode::Top,
                player_scope: LibrarySearchPlayerScope::Opponents,
                top_count: Some(4),
            },
        );
        let mut capped = tutor_def.clone();
        capped.abilities[0].instructions = vec![Operation::Library {
            instruction: LibraryInstruction::Selection {
                selection: LibrarySelection::SearchLibrary {
                    filter: LibraryCardFilter {
                        types_all: vec![CardType::Creature], ..Default::default()
                    },
                    max_count: u16::MAX, max_count_expr: Some(AmountExpr::Fixed(2)),
                    destination: LibrarySearchDestination::Hand,
                    reveal: true, ordered: false, exile_free_cast_this_turn: false,
                },
            },
        }];
        let capped_catalog = fixture_catalog_v6_with_tokens(
            vec![capped, orb_def.clone(), ashiok_def.clone(), mindcensor_def.clone(), filler_def.clone()],
            vec![],
        ).unwrap();
        let catalog = fixture_catalog_v6_with_tokens(
            vec![tutor_def, orb_def, ashiok_def, mindcensor_def, filler_def],
            vec![],
        )
        .unwrap();
        let p0 = SeatId(0);
        let p1 = SeatId(1);
        let make_entry = |controller| StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            previous_effect_result: None,
            action_announcement: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                controller,
                kind: StackKind::Spell,
                source: None,
                program: ProgramRef {
                    card: tutor_id.into(),
                    ability: Some(format!("{tutor_id}:spell")),
                },
                targets: vec![],
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        };
        let library_cards = |owner: SeatId, count: usize| {
            (0..count)
                .map(|_| FixtureCard {
                    definition: card_id.into(),
                    owner,
                    controller: owner,
                    zone: Zone::Library,
                    tapped: false,
                    commander: false,
                })
                .collect::<Vec<_>>()
        };

        // Mindlock Orb prohibits even its own controller from searching.
        let mut orb_cards = library_cards(p0, 6);
        orb_cards.push(FixtureCard {
            definition: orb_id.into(),
            owner: p0,
            controller: p0,
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        });
        let orb_state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "search-rule-orb".into(),
                seed: 1,
                first_player: p0,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: orb_cards,
            },
        )
        .unwrap();
        let orb_entry = make_entry(p0);
        let orb_choice =
            PrivateChoice::begin(&orb_state, &catalog, &orb_entry, InstructionPath::flat(0).unwrap())
                .unwrap();
        assert_eq!(
            orb_choice.domain.scope(),
            PrivateZoneScope::LibraryTop { requested: 0 }
        );
        assert!(orb_choice.domain.subjects().is_empty());
        assert!(!orb_choice.needs_choice(&orb_state, &catalog, &orb_entry).unwrap());
        orb_choice.validate(&orb_state, &catalog, &orb_entry).unwrap();
        let mut prohibited = orb_state;
        let capped_choice = PrivateChoice::begin(
            &prohibited, &capped_catalog, &orb_entry, InstructionPath::flat(0).unwrap(),
        ).unwrap();
        assert!(capped_choice.domain.subjects().is_empty());
        assert!(!capped_choice.needs_choice(&prohibited, &capped_catalog, &orb_entry).unwrap());
        let before = crate::game::events::tail(&prohibited);
        capped_choice.commit_prohibited_shuffle(&mut prohibited, &capped_catalog, &orb_entry).unwrap();
        let rows = crate::game::events::events_after(&prohibited, before);
        assert_eq!(rows.iter().filter(|e| matches!(e.kind,
            crate::game::events::EventKind::LibraryShuffled { owner } if owner == p0
        )).count(), 1);
        assert!(rows.iter().any(|e| matches!(e.kind,
            crate::game::events::EventKind::LibraryAction {
                action: crate::game::events::LibraryActionKind::Search {
                    searched: false, moved: 0, shuffled: true
                }, ..
            }
        )));

        // Ashiok allows its controller to search, and prohibits opponents searching due to Ashiok's controller.
        let mut ashiok_cards = library_cards(p0, 6);
        ashiok_cards.extend(library_cards(p1, 6));
        ashiok_cards.push(FixtureCard {
            definition: ashiok_id.into(),
            owner: p0,
            controller: p0,
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        });
        let ashiok_state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "search-rule-ashiok".into(),
                seed: 2,
                first_player: p0,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: ashiok_cards,
            },
        )
        .unwrap();
        let p0_entry = make_entry(p0);
        let p0_choice = PrivateChoice::begin(
            &ashiok_state,
            &catalog,
            &p0_entry,
            InstructionPath::flat(0).unwrap(),
        )
        .unwrap();
        assert_eq!(p0_choice.domain.scope(), PrivateZoneScope::Library);
        assert_eq!(p0_choice.domain.subjects().len(), 6);
        assert!(p0_choice.needs_choice(&ashiok_state, &catalog, &p0_entry).unwrap());

        // Aven Mindcensor restricts opponent's search to top 4 cards of a 6-card library.
        let mut mc_cards = library_cards(p1, 6);
        mc_cards.push(FixtureCard {
            definition: mindcensor_id.into(),
            owner: p0,
            controller: p0,
            zone: Zone::Battlefield,
            tapped: false,
            commander: false,
        });
        let mut mc_state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "search-rule-mindcensor".into(),
                seed: 3,
                first_player: p0,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: mc_cards,
            },
        )
        .unwrap();
        let p1_entry = make_entry(p1);
        let mc_choice = PrivateChoice::begin(
            &mc_state,
            &catalog,
            &p1_entry,
            InstructionPath::flat(0).unwrap(),
        )
        .unwrap();
        assert_eq!(
            mc_choice.domain.scope(),
            PrivateZoneScope::LibraryTop { requested: 4 }
        );
        assert_eq!(mc_choice.domain.subjects().len(), 4);
        assert!(mc_choice.needs_choice(&mc_state, &catalog, &p1_entry).unwrap());
        mc_choice.expose_look(&mut mc_state, &p1_entry).unwrap();
        mc_choice.validate(&mc_state, &catalog, &p1_entry).unwrap();
    }

    #[test]
    fn wave3_library_selection_variants_execute_and_plan_cleanly() {
        use crate::game::artifacts::{
            AbilityDefinition, AbilityKind, CardProvenance, ObjectPredicate,
            fixture_catalog_v6_with_tokens,
        };
        use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

        assert!(can_assign_distinct_slots(&[vec![0], vec![1]]));
        assert!(can_assign_distinct_slots(&[vec![0, 1], vec![0]]));
        assert!(!can_assign_distinct_slots(&[vec![0], vec![0]]));

        let pin = "1".repeat(64);
        let make_card = |id: &str, name: &str, types: Vec<CardType>| {
            let abilities = if types.contains(&CardType::Land) {
                vec![AbilityDefinition {
                    id: format!("{id}:mana"),
                    kind: AbilityKind::Activated {
                        activation: ActivationSpec {
                            access: ActivationAccess::BattlefieldController,
                            timing: ActivationTiming::Priority,
                            cost: ActivationCost {
                                mana: ManaCost {
                                    generic: 0,
                                    colored: [0; 6],
                                },
                                tap_source: true,
                                untap_source: false,
                                sacrifice_source: false,
                                exile_source: false,
                                discard_source: false,
                                life_payment: 0,
                                loyalty_delta: None,
                                crew_power: None,
                                energy_payment: 0,
                                selected_cost: None,
                                station: None,
                            },
                            result: ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1])),
                            spend_restriction: None,
                            requirements: Default::default(),
                        },
                    },
                    targets: vec![],
                    instructions: vec![],
                    costs: None,
                    modes: vec![],
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: vec![],
                }]
            } else {
                vec![AbilityDefinition {
                    id: format!("{id}:spell"),
                    kind: AbilityKind::Spell,
                    targets: vec![],
                    instructions: vec![],
                    costs: None,
                    modes: vec![],
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: vec![],
                }]
            };
            CardDefinition {
                layout: Default::default(),
                secondary_face: None,
                snow: false,
                world: false,
                id: id.into(),
                name: name.into(),
                card_types: types.clone(),
                legendary: false,
                basic: false,
                token: false,
                subtypes: vec![],
                power: types.contains(&CardType::Creature).then_some(1),
                toughness: types.contains(&CardType::Creature).then_some(1),
                keywords: vec![],
                colors: vec![],
                color_identity: vec![],
                mana_cost: None,
                aura_enchant: None,
                abilities,
                source: CardProvenance {
                    oracle_source_hash: pin.clone(),
                    rulings_source_hash: pin.clone(),
                    card_program_fingerprint: pin.clone(),
                    commander_legal: true,
                },
                saga_final_chapter: None,
            }
        };
        let land_id = "20000000-0000-0000-0000-000000000051";
        let creature_id = "20000000-0000-0000-0000-000000000052";
        let ench_id = "20000000-0000-0000-0000-000000000053";
        let var_spell_id = "20000000-0000-0000-0000-000000000054";
        let mut var_spell = make_card(var_spell_id, "Var Spell", vec![CardType::Sorcery]);
        var_spell.abilities[0].instructions = vec![Operation::Library {
            instruction: LibraryInstruction::VariableSelection {
                look_count: AmountExpr::Fixed(2),
                minimum: 1,
                maximum: LibrarySelectionMax::Fixed(1),
                predicate_groups: Vec::new(),
                selection_policy: VariableSelectionPolicy::FixedAny,
                selected_destination: VariableSelectedDestination::Hand,
                entry_tapped: false,
                public_reveal: false,
                selected_reveal: false,
                remainder_destination: LibraryRestDestination::Bottom,
                remainder_order: RemainderOrder::Chosen,
            },
        }];
        let catalog = fixture_catalog_v6_with_tokens(
            vec![
                make_card(land_id, "Land", vec![CardType::Land]),
                make_card(creature_id, "Creature", vec![CardType::Creature]),
                make_card(ench_id, "Enchantment", vec![CardType::Enchantment]),
                var_spell,
            ],
            vec![],
        )
        .unwrap();
        let owner = SeatId(0);
        let state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "wave3-lib-selection".into(),
                seed: 9,
                first_player: owner,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    FixtureCard {
                        definition: ench_id.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Library,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: creature_id.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Library,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: land_id.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Library,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: land_id.into(),
                        owner,
                        controller: owner,
                        zone: Zone::Library,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        let entry = StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            previous_effect_result: None,
            action_announcement: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                controller: owner,
                kind: StackKind::Spell,
                source: None,
                program: ProgramRef {
                    card: creature_id.into(),
                    ability: Some(format!("{creature_id}:spell")),
                },
                targets: vec![],
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        };
        let domain = state
            .inspect_private_domain(owner, owner, PrivateZoneScope::LibraryTop { requested: 4 })
            .unwrap();
        let subjects = domain.subjects().to_vec();
        assert_eq!(subjects.len(), 4);

        // Keep one of the three privately inspected cards. Handle the decline
        // as an explicit empty selection, which sends the entire prefix away.
        {
            let domain = state.inspect_private_domain(
                owner, owner, PrivateZoneScope::LibraryTop { requested: 3 },
            ).unwrap();
            let seen = domain.subjects().to_vec();
            let request = PrivateChoice {
                stack: entry.id,
                path: InstructionPath::flat(0).unwrap(),
                operand: PrivateOperand::VariableSelection {
                    look_count: AmountExpr::Fixed(3),
                    minimum: 0,
                    maximum: LibrarySelectionMax::Fixed(1),
                    predicate_groups: Vec::new(),
                    selection_policy: VariableSelectionPolicy::UpToAny,
                    selected_destination: VariableSelectedDestination::LibraryTop,
                    entry_tapped: false,
                    public_reveal: false,
                    selected_reveal: false,
                    remainder_destination: LibraryRestDestination::Graveyard,
                    remainder_order: RemainderOrder::Chosen,
                },
                domain,
                resolved_max_count: None,
            };
            assert_eq!(request.eligible(&state, &catalog, &entry).unwrap().len(), 3);
            assert!(request.check_subjects(&state, &entry, &[subjects[3]]).is_err());
            assert!(request.plan(vec![seen[0], seen[0]]).is_err());
            let kept = request.plan(vec![seen[1]]).unwrap();
            let AcceptedPrivateChoice::SelectTopAndRest { keep_top, put_graveyard, .. } = &kept
                else { panic!("expected a library parcel"); };
            assert_eq!(*keep_top, vec![seen[1]]);
            assert_eq!(put_graveyard.iter().map(|item| item.object).collect::<Vec<_>>(),
                vec![seen[0], seen[2]]);
            let (_, _, reveals) = kept.zone_proposals(&state, &entry, owner, owner).unwrap();
            assert!(reveals.is_empty());
            let decline = request.plan(vec![]).unwrap();
            let AcceptedPrivateChoice::SelectTopAndRest { keep_top, put_graveyard, .. } = decline
                else { panic!("expected a library parcel"); };
            assert!(keep_top.is_empty());
            assert_eq!(put_graveyard.len(), 3);
        }

        // The opponent grants no general access. The exact typed search alone
        // authorizes an unordered private inspection by the spell controller.
        {
            let actor = SeatId(1);
            let mut foreign = entry.clone();
            foreign.object.controller = actor;
            foreign.object.targets = vec![Target::Player { seat: owner }];
            let operand = PrivateOperand::Library(LibrarySelection::SearchTargetedLibrary {
                filter: LibraryCardFilter { types_all: vec![CardType::Creature], ..Default::default() },
                min_count: 0, max_count: 1, destination: LibrarySearchDestination::Battlefield,
                reveal: false, library_player_slot: Some(0), name_target_slot: None, actor_is_library_player: false,
            });
            assert!(state.inspect_private_domain(actor, owner, PrivateZoneScope::Library).is_err());
            let domain = PrivateChoice::inspect(&state, &foreign, &operand, actor, owner, PrivateZoneScope::Library).unwrap();
            let request = PrivateChoice {
                stack: foreign.id, path: InstructionPath::flat(0).unwrap(), operand, domain, resolved_max_count: None,
            };
            let sorted = request.presentation_subjects();
            assert!(sorted.windows(2).all(|w| w[0] < w[1]));
            let choices = request.eligible(&state, &catalog, &foreign).unwrap();
            assert_eq!(choices.len(), 1);
            assert!(request.check_subjects(&state, &foreign, &[choices[0], choices[0]]).is_err());
            let plan = request.plan(choices).unwrap();
            let (moves, _, reveal) = plan.zone_proposals(&state, &foreign, owner, actor).unwrap();
            assert_eq!(moves[0].controller, Some(actor));
            assert_eq!(moves[0].owner, owner);
            assert!(reveal.is_empty());
            foreign.targets_checked = false;
            assert!(PrivateChoice::inspect(&state, &foreign, &request.operand, actor, owner, PrivateZoneScope::Library).is_err());
        }

        // Reuse the two lands, creature and enchantment as a private hand.
        // Authorize each type slot once, then commit the tapped pair together.
        {
            use crate::game::events;
            let mut hand_state = state.clone();
            for &reference in &subjects {
                hand_state.move_object(reference, Zone::Hand, None).unwrap();
            }
            let hand_domain = hand_state.inspect_private_domain(owner, owner, PrivateZoneScope::Hand).unwrap();
            let make_request = |instruction| PrivateChoice {
                stack: entry.id,
                path: InstructionPath::flat(0).unwrap(),
                operand: PrivateOperand::Hand(instruction),
                domain: hand_domain.clone(),
                resolved_max_count: None,
            };
            let lands = make_request(HandSelection::PutUpToTwoLandsTapped);
            let pair = make_request(HandSelection::PutCreatureAndLand);
            let creatures = make_request(HandSelection::PutCreatures { up_to_two: false });
            let land_refs = lands.eligible(&hand_state, &catalog, &entry).unwrap();
            let three = make_request(HandSelection::PutFilteredCards {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Hand], types_all: vec![CardType::Land], ..Default::default()
                },
                maximum: Some(3), tapped: true,
            });
            assert_eq!(three.eligible(&hand_state, &catalog, &entry).unwrap(), land_refs);
            let plan = three.plan(land_refs.clone()).unwrap();
            let (proposals, options, reveals) = plan.zone_proposals(&hand_state, &entry, owner, owner).unwrap();
            assert_eq!(options.enters_tapped, land_refs);
            assert!(reveals.is_empty());
            assert!(proposals.iter().all(|proposal| proposal.origin == Zone::Hand
                && proposal.destination == Zone::Battlefield));

            let creature_refs = creatures.eligible(&hand_state, &catalog, &entry).unwrap();
            assert_eq!(land_refs.len(), 2);
            assert_eq!(creature_refs.len(), 1);
            let private_entry = make_request(HandSelection::PutCreatureOrSpacecraftWithLandCounters);
            assert_eq!(private_entry.eligible(&hand_state, &catalog, &entry).unwrap(), creature_refs);
            let selected = private_entry.plan(creature_refs.clone()).unwrap();
            let mut activation = entry.clone();
            activation.object.kind = crate::game::scheduler::StackKind::ActivatedAbility;
            let (_, options, revealed) = selected.zone_proposals(&hand_state, &activation, owner, owner).unwrap();
            assert!(revealed.is_empty());
            assert_eq!(options.distinct_land_entry, Some(creature_refs[0]));
            assert!(options.enters_tapped.is_empty());
            assert!(selected.zone_proposals(&hand_state, &entry, owner, owner).is_err());
            let either = make_request(HandSelection::PutCard {
                filter: LibraryCardFilter {
                    any_of: [CardType::Creature, CardType::Land].into_iter().map(|ty| LibraryCardFilter {
                        types_all: vec![ty], ..Default::default()
                    }).collect(),
                    ..Default::default()
                },
                tapped: true,
            });
            assert_eq!(either.eligible(&hand_state, &catalog, &entry).unwrap().len(), 3);
            let one = either.plan(creature_refs.clone()).unwrap();
            let (_, options, revealed) = one.zone_proposals(&hand_state, &entry, owner, owner).unwrap();
            assert_eq!(options.enters_tapped, creature_refs);
            assert!(options.distinct_land_entry.is_none() && revealed.is_empty());
            assert_eq!(pair.eligible(&hand_state, &catalog, &entry).unwrap().len(), 3);
            assert!(pair.validate_collection(&hand_state, &catalog, &land_refs).is_err());
            assert!(pair.validate_collection(&hand_state, &catalog, &[land_refs[0], creature_refs[0]]).is_ok());
            assert!(lands.validate_collection(&hand_state, &catalog, &creature_refs).is_err());
            assert!(lands.validate_collection(&hand_state, &catalog, &land_refs).is_ok());
            let plan = lands.plan(land_refs.clone()).unwrap();
            let (proposals, options, revealed) = plan.zone_proposals(&hand_state, &entry, owner, owner).unwrap();
            assert!(revealed.is_empty());
            assert_eq!(options.enters_tapped, land_refs);
            assert_eq!(proposals.len(), 2);
            let progress = events::prepare_zone_with_options(&hand_state, &catalog, proposals, options).unwrap();
            let events::ZoneProgress::Complete(draft) = progress else {
                panic!("plain tapped lands should need no replacement choice");
            };
            let arrivals = events::commit_zone_change(&mut hand_state, &catalog, draft).unwrap();
            assert_eq!(arrivals.len(), 2);
            assert_eq!(hand_state.battlefield().filter(|card| card.tapped).count(), 2);
            assert_eq!(hand_state.objects_in(owner, Zone::Hand).len(), 2);
            assert!(hand_state.validate_private_selection(&hand_domain, &land_refs).is_err());
        }

        // 1. TopAllMatchingToHandAndRest (Mulch)
        let mulch = LibrarySelection::TopAllMatchingToHandAndRest {
            look_count: 4,
            predicate: ObjectPredicate {
                zones: vec![Zone::Library],
                types_all: vec![CardType::Land],
                ..ObjectPredicate::default()
            },
            rest: LibraryRestDestination::Graveyard,
            public_reveal: true,
        };
        assert!(is_executable_library_selection(&mulch));
        let mulch_choice = PrivateChoice {
            stack: entry.id,
            path: InstructionPath::flat(0).unwrap(),
            operand: PrivateOperand::Library(mulch),
            domain: domain.clone(),
            resolved_max_count: None,
        };
        let mulch_eligible = mulch_choice.eligible(&state, &catalog, &entry).unwrap();
        assert_eq!(mulch_eligible.len(), 2);
        match mulch_choice.plan(mulch_eligible).unwrap() {
            AcceptedPrivateChoice::SelectTopAndRest {
                chosen,
                keep_top,
                put_bottom,
                put_graveyard,
            } => {
                assert_eq!(chosen.len(), 2);
                assert!(chosen.iter().all(|m| m.placement == Placement::Hand && !m.reveal));
                assert!(keep_top.is_empty());
                assert!(put_bottom.is_empty());
                assert_eq!(put_graveyard.len(), 2);
            }
            other => panic!("unexpected mulch plan: {other:?}"),
        }

        // 2. TopOptionalSlotsToHandAndRest (Benefaction of Rhonas)
        let benefaction = LibrarySelection::TopOptionalSlotsToHandAndRest {
            look_count: 4,
            slot_predicates: vec![
                ObjectPredicate {
                    zones: vec![Zone::Library],
                    types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
                ObjectPredicate {
                    zones: vec![Zone::Library],
                    types_all: vec![CardType::Enchantment],
                    ..ObjectPredicate::default()
                },
            ],
            rest: LibraryRestDestination::Graveyard,
            random_remainder: false,
            public_reveal: true,
            selected_reveal: false,
        };
        assert!(is_executable_library_selection(&benefaction));
        let ben_choice = PrivateChoice {
            stack: entry.id,
            path: InstructionPath::flat(0).unwrap(),
            operand: PrivateOperand::Library(benefaction),
            domain: domain.clone(),
            resolved_max_count: None,
        };
        let ben_eligible = ben_choice.eligible(&state, &catalog, &entry).unwrap();
        assert_eq!(ben_eligible.len(), 2);
        match ben_choice.plan(ben_eligible).unwrap() {
            AcceptedPrivateChoice::SelectTopAndRest {
                chosen,
                keep_top,
                put_bottom,
                put_graveyard,
            } => {
                assert_eq!(chosen.len(), 2);
                assert!(keep_top.is_empty());
                assert!(put_bottom.is_empty());
                assert_eq!(put_graveyard.len(), 2);
            }
            other => panic!("unexpected benefaction plan: {other:?}"),
        }

        // 3. TopToHandAndTop (Telling Time)
        let telling = LibrarySelection::TopToHandAndTop {
            look: 4,
            take_hand: 1,
            take_top: 2,
            rest: LibraryRestDestination::Bottom,
        };
        assert!(is_executable_library_selection(&telling));
        let telling_choice = PrivateChoice {
            stack: entry.id,
            path: InstructionPath::flat(0).unwrap(),
            operand: PrivateOperand::Library(telling),
            domain: domain.clone(),
            resolved_max_count: None,
        };
        match telling_choice
            .plan(vec![subjects[0], subjects[1], subjects[2]])
            .unwrap()
        {
            AcceptedPrivateChoice::SelectTopAndRest {
                chosen,
                keep_top,
                put_bottom,
                put_graveyard,
            } => {
                assert_eq!(chosen.len(), 1);
                assert_eq!(chosen[0].object, subjects[0]);
                assert_eq!(keep_top, vec![subjects[1], subjects[2]]);
                assert_eq!(put_bottom, vec![subjects[3]]);
                assert!(put_graveyard.is_empty());
            }
            other => panic!("unexpected telling time plan: {other:?}"),
        }

        // 4. TopOptionalGraveyard (Sarinth Steelseeker)
        let steelseeker = LibrarySelection::TopOptionalGraveyard {
            look_count: 4,
            predicate: ObjectPredicate {
                zones: vec![Zone::Library],
                types_all: vec![CardType::Land],
                ..ObjectPredicate::default()
            },
            selected_reveal: true,
        };
        assert!(is_executable_library_selection(&steelseeker));
        let steel_choice = PrivateChoice {
            stack: entry.id,
            path: InstructionPath::flat(0).unwrap(),
            operand: PrivateOperand::Library(steelseeker),
            domain: domain.clone(),
            resolved_max_count: None,
        };
        let steel_eligible = steel_choice.eligible(&state, &catalog, &entry).unwrap();
        assert_eq!(steel_eligible.len(), 2);
        match steel_choice.plan(vec![steel_eligible[0]]).unwrap() {
            AcceptedPrivateChoice::SelectTopAndRest {
                chosen,
                keep_top,
                put_bottom,
                put_graveyard,
            } => {
                assert!(chosen.is_empty());
                assert_eq!(keep_top.len(), 3);
                assert!(put_bottom.is_empty());
                assert_eq!(
                    put_graveyard,
                    vec![ChosenMove {
                        object: steel_eligible[0],
                        placement: Placement::Graveyard,
                        reveal: true,
                    }]
                );
            }
            other => panic!("unexpected steelseeker plan: {other:?}"),
        }

        let top_land = PrivateChoice {
            stack: entry.id,
            path: InstructionPath::flat(0).unwrap(),
            operand: PrivateOperand::Library(LibrarySelection::TopLandTapped),
            domain: state.inspect_private_domain(owner, owner, PrivateZoneScope::LibraryTop { requested: 1 }).unwrap(),
            resolved_max_count: None,
        };
        let top = state.top_of_library(owner).unwrap();
        let candidates = top_land.eligible(&state, &catalog, &entry).unwrap();
        if state.object(top).unwrap().definition == land_id {
            assert_eq!(candidates, vec![top]);
            let plan = top_land.plan(candidates).unwrap();
            let (moves, options, revealed) = plan.zone_proposals(&state, &entry, owner, owner).unwrap();
            assert_eq!(moves.len(), 1);
            assert_eq!(options.enters_tapped, vec![top]);
            assert!(revealed.is_empty());
        } else {
            assert!(candidates.is_empty());
        }
        assert!(top_land.plan(vec![top, top]).is_err());
        let normal_land = PrivateChoice {
            operand: PrivateOperand::Library(LibrarySelection::TopLand),
            ..top_land
        };
        let plan = normal_land.plan(vec![top]).unwrap();
        let (moves, options, revealed) = plan.zone_proposals(&state, &entry, owner, owner).unwrap();
        assert_eq!(moves.len(), 1);
        assert!(options.enters_tapped.is_empty() && revealed.is_empty());
        assert!(normal_land.plan(vec![top, top]).is_err());
        let land_or_hand = PrivateChoice {
            operand: PrivateOperand::Library(LibrarySelection::TopLandTappedOtherwiseHand),
            ..normal_land
        };
        for (selected, destination, tapped) in [
            (vec![], Zone::Hand, false),
            (vec![top], Zone::Battlefield, true),
        ] {
            let plan = land_or_hand.plan(selected).unwrap();
            let (moves, options, revealed) =
                plan.zone_proposals(&state, &entry, owner, owner).unwrap();
            assert_eq!(moves.len(), 1);
            assert_eq!(moves[0].destination, destination);
            assert_eq!(!options.enters_tapped.is_empty(), tapped);
            assert!(revealed.is_empty());
        }
        assert!(land_or_hand.plan(vec![top, top]).is_err());

        // 5. VariableSelection freezes window, preserves private look, and rejects out-of-window / duplicate picks.
        let var_operand = PrivateOperand::VariableSelection {
            look_count: AmountExpr::Fixed(2),
            minimum: 1,
            maximum: LibrarySelectionMax::Fixed(1),
            predicate_groups: Vec::new(),
            selection_policy: VariableSelectionPolicy::FixedAny,
            selected_destination: VariableSelectedDestination::Hand,
            entry_tapped: false,
            public_reveal: false,
            selected_reveal: false,
            remainder_destination: LibraryRestDestination::Bottom,
            remainder_order: RemainderOrder::Chosen,
        };
        let var_domain = state
            .inspect_private_domain(owner, owner, PrivateZoneScope::LibraryTop { requested: 2 })
            .unwrap();
        let var_subjects = var_domain.subjects().to_vec();
        assert_eq!(var_subjects.len(), 2);
        let outside = subjects
            .iter()
            .copied()
            .find(|r| !var_subjects.contains(r))
            .expect("card outside top-2 window");
        let var_choice = PrivateChoice {
            stack: entry.id,
            path: InstructionPath::flat(0).unwrap(),
            operand: var_operand,
            domain: var_domain,
            resolved_max_count: None,
        };
        assert_eq!(var_choice.actor(), owner);
        assert_eq!(
            var_choice.plan(vec![outside]).unwrap_err().code,
            ErrorCode::InvalidSelection
        );
        assert_eq!(
            var_choice
                .plan(vec![var_subjects[0], var_subjects[0]])
                .unwrap_err()
                .code,
            ErrorCode::InvalidSelection
        );
        match var_choice.plan(vec![var_subjects[0]]).unwrap() {
            AcceptedPrivateChoice::SelectTopAndRest {
                chosen,
                keep_top,
                put_bottom,
                put_graveyard,
            } => {
                assert_eq!(
                    chosen,
                    vec![ChosenMove {
                        object: var_subjects[0],
                        placement: Placement::Hand,
                        reveal: false,
                    }]
                );
                assert!(keep_top.is_empty());
                assert_eq!(put_bottom, vec![var_subjects[1]]);
                assert!(put_graveyard.is_empty());
            }
            other => panic!("unexpected variable selection plan: {other:?}"),
        }
        let empty_bounds = var_choice.operand.bounds(0);
        assert_eq!((empty_bounds.minimum, empty_bounds.maximum), (0, 0));

        // 5b. Strict hidden-info: opponent cannot inspect looked variable library prefix.
        let mut var_entry = entry.clone();
        var_entry.object.program = ProgramRef {
            card: var_spell_id.into(),
            ability: Some(format!("{var_spell_id}:spell")),
        };
        assert_eq!(
            var_choice
                .authorized_inspection(&state, &catalog, &var_entry, SeatId(1))
                .unwrap_err()
                .code,
            ErrorCode::ForeignPilot
        );
        assert_eq!(
            var_choice
                .authorized_inspection(&state, &catalog, &var_entry, owner)
                .unwrap(),
            var_subjects
        );

        // 5c. Zero-match filtered window preserves deterministic bottom order for all looked cards.
        let filtered_var = PrivateChoice {
            stack: entry.id,
            path: InstructionPath::flat(0).unwrap(),
            operand: PrivateOperand::VariableSelection {
                look_count: AmountExpr::Fixed(2),
                minimum: 1,
                maximum: LibrarySelectionMax::Fixed(1),
                predicate_groups: vec![vec![ObjectPredicate {
                    zones: vec![Zone::Library],
                    types_all: vec![CardType::Artifact],
                    ..ObjectPredicate::default()
                }]],
                selection_policy: VariableSelectionPolicy::UpToMatching,
                selected_destination: VariableSelectedDestination::Hand,
                entry_tapped: false,
                public_reveal: true,
                selected_reveal: true,
                remainder_destination: LibraryRestDestination::Bottom,
                remainder_order: RemainderOrder::Chosen,
            },
            domain: var_choice.domain.clone(),
            resolved_max_count: None,
        };
        assert!(filtered_var.has_nonempty_variable_window());
        match filtered_var.plan(Vec::new()).unwrap() {
            AcceptedPrivateChoice::SelectTopAndRest {
                chosen,
                keep_top,
                put_bottom,
                put_graveyard,
            } => {
                assert!(chosen.is_empty());
                assert!(keep_top.is_empty());
                assert_eq!(put_bottom, var_subjects);
                assert!(put_graveyard.is_empty());
            }
            other => panic!("unexpected zero-match variable plan: {other:?}"),
        }

        // 5d. Empty library returns empty inspected domain and does not claim a nonempty window.
        let empty_state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "wave7-empty-lib-selection".into(),
                seed: 9,
                first_player: owner,
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "A".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "B".into(),
                        life: 40,
                    },
                ],
                cards: Vec::new(),
            },
        )
        .unwrap();
        let empty_domain = empty_state
            .inspect_private_domain(owner, owner, PrivateZoneScope::LibraryTop { requested: 3 })
            .unwrap();
        assert!(empty_domain.subjects().is_empty());
        let empty_choice = PrivateChoice {
            stack: entry.id,
            path: InstructionPath::flat(0).unwrap(),
            operand: filtered_var.operand.clone(),
            domain: empty_domain,
            resolved_max_count: None,
        };
        assert!(!empty_choice.has_nonempty_variable_window());
    }

    #[test]
    fn apnap_fraction_of_subject_rounds_per_seat_and_skips_zero() {
        use crate::game::artifacts::quantity::RoundingMode;
        use crate::game::artifacts::{
            AbilityDefinition, AbilityKind, CardProvenance, ManaColor, ManaCost,
            fixture_catalog_v6_with_tokens,
        };
        use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

        let pin = "1".repeat(64);
        let spell_id = "00000000-0000-0000-0000-000000000a01";
        let creature_id = "00000000-0000-0000-0000-000000000a02";
        let selection_down = ApnapSelection {
            players: RecipientRef::AllPlayers,
            zone: ApnapZone::Battlefield,
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_all: vec![CardType::Creature],
                ..ObjectPredicate::default()
            },
            count: 1,
            count_expr: Some(AmountExpr::FractionOfSubject {
                divisor: 2,
                rounding: RoundingMode::Down,
            }),
            alternative_discard: None,
            minimum: None,
            hidden: false,
            action: ApnapAction::Sacrifice,
        };
        let selection_up = ApnapSelection {
            count_expr: Some(AmountExpr::FractionOfSubject {
                divisor: 2,
                rounding: RoundingMode::Up,
            }),
            ..selection_down.clone()
        };
        let spell_def = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: spell_id.into(),
            name: "Half Sac".into(),
            card_types: vec![CardType::Sorcery],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: None,
            toughness: None,
            keywords: vec![],
            colors: vec![ManaColor::Black],
            color_identity: vec![ManaColor::Black],
            mana_cost: Some(ManaCost {
                generic: 1,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{spell_id}:spell"),
                kind: AbilityKind::Spell,
                targets: vec![],
                instructions: vec![Operation::ChooseCardsApnap {
                    selection: selection_down.clone(),
                }],
                costs: None,
                modes: vec![],
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: vec![],
            }],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin.clone(),
                commander_legal: true,
            },
            saga_final_chapter: None,
        };
        let creature_def = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            snow: false,
            world: false,
            id: creature_id.into(),
            name: "Bear".into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            token: false,
            subtypes: vec![],
            power: Some(2),
            toughness: Some(2),
            keywords: vec![],
            colors: vec![ManaColor::Green],
            color_identity: vec![ManaColor::Green],
            mana_cost: Some(ManaCost {
                generic: 2,
                colored: [0; 6],
            }),
            aura_enchant: None,
            abilities: vec![crate::game::artifacts::fixture_ability(
                format!("{creature_id}:spell"),
                AbilityKind::Spell,
                vec![],
                vec![],
            )],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        };
        let catalog = fixture_catalog_v6_with_tokens(vec![spell_def, creature_def], vec![]).unwrap();
        let state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "w8-apnap-fraction".into(),
                seed: 17,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "Alice".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "Bob".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    FixtureCard {
                        definition: creature_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: creature_id.into(),
                        owner: SeatId(1),
                        controller: SeatId(1),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: creature_id.into(),
                        owner: SeatId(1),
                        controller: SeatId(1),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: creature_id.into(),
                        owner: SeatId(1),
                        controller: SeatId(1),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        let entry = StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            previous_effect_result: None,
            action_announcement: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                controller: SeatId(0),
                kind: StackKind::Spell,
                source: None,
                program: ProgramRef {
                    card: spell_id.into(),
                    ability: Some(format!("{spell_id}:spell")),
                },
                targets: Vec::new(),
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        };

        // A sacrifice and a decline have different outcomes on the same two-seat board.
        for target_gains in [false, true] {
            let mut copy = state.clone();
            let target = SeatId(1);
            let creature = copy.card(copy.objects_in(target, Zone::Battlefield)[0]).unwrap().reference();
            let request = ApnapChoice {
                mana: None,
                stack: entry.id,
                path: InstructionPath::flat(0).unwrap(),
                selection: ApnapSelection {
                    players: RecipientRef::AnnouncedTarget { slot: 0 },
                    action: ApnapAction::SacrificeForLife { target_gains, opponent_only: false },
                    count_expr: None,
                    ..selection_down.clone()
                },
                order: vec![target], cursor: 1, active: target,
                chosen: vec![ApnapSeatChoice { seat: target, selected: vec![creature] }],
            };
            request.selection.validate().unwrap();
            let mut targeted = entry.clone();
            targeted.object.targets = vec![Target::Player { seat: target }];
            let beneficiary = if target_gains { target } else { entry.object.controller };
            let before = copy.player(beneficiary).unwrap().life;
            assert!(matches!(
                request.finish_commit(&mut copy, &catalog, &targeted, None).unwrap(),
                ApnapStep::Complete(true)
            ));
            assert_eq!(copy.player(beneficiary).unwrap().life, before + 2);
            assert_eq!(copy.objects_in(target, Zone::Graveyard).len(), 1);
            assert!(copy.object(creature).is_err());
        }
        {
            let mut copy = state.clone();
            let left = copy.player(SeatId(0)).unwrap().life;
            let right = copy.player(SeatId(1)).unwrap().life;
            assert!(apply_declined_payments(
                &mut copy, &catalog, &entry, ApnapAction::SacrificeOrLoseFour,
                [SeatId(1)].into_iter(),
            ).unwrap());
            assert_eq!(copy.player(SeatId(0)).unwrap().life, left);
            assert_eq!(copy.player(SeatId(1)).unwrap().life, right - 4);
            assert_eq!(copy.battlefield().count(), 4);
        }

        // Choices list the kept permanents. Only the complement moves.
        {
            let mut copy = state.clone();
            let a = SeatId(0);
            let b = SeatId(1);
            let mut selection = ApnapSelection {
                players: RecipientRef::AllPlayers, zone: ApnapZone::Battlefield,
                predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
                count: 3, count_expr: None, alternative_discard: None, minimum: None,
                hidden: false, action: ApnapAction::KeepThreeSacrificeRest,
            };
            let other = apnap_eligible_for(&copy, &catalog, &entry, &selection, b).unwrap();
            let own = apnap_eligible_for(&copy, &catalog, &entry, &selection, a).unwrap();
            assert_eq!(own.len(), 1);
            assert_eq!(other.len(), 3);
            let make = |selection: ApnapSelection, selected| ApnapChoice {
                mana: None,
                stack: entry.id, path: InstructionPath::flat(0).unwrap(), selection,
                order: vec![a,b], cursor: 2, active: b,
                chosen: vec![
                    ApnapSeatChoice { seat: a, selected: own.clone() },
                    ApnapSeatChoice { seat: b, selected },
                ],
            };
            assert!(make(selection.clone(), vec![other[0]; 3]).build_commit_batch(&copy, &catalog, &entry).is_err());
            assert!(make(selection.clone(), other.clone()).build_commit_batch(&copy, &catalog, &entry).unwrap().0.is_empty());
            selection.action = ApnapAction::ExileGreatestManaValue;
            selection.count = 1;
            selection.players = RecipientRef::AnnouncedTarget { slot: 0 };
            selection.predicate.types_any = vec![CardType::Creature, CardType::Planeswalker];
            selection.validate().unwrap();
            let eligible = apnap_eligible_for(&copy, &catalog, &entry, &selection, b).unwrap();
            assert_eq!(eligible, other);
            let request = ApnapChoice {
                mana: None,
                stack: entry.id, path: InstructionPath::flat(0).unwrap(), selection,
                order: vec![b], cursor: 1, active: b,
                chosen: vec![ApnapSeatChoice { seat: b, selected: vec![other[0]] }],
            };
            assert!(matches!(request.finish_commit(&mut copy, &catalog, &entry, None), Ok(ApnapStep::Complete(true))));
            assert_eq!(copy.objects_in(b, Zone::Exile).len(), 1);
            assert!(copy.objects_in(b, Zone::Graveyard).is_empty());
        }

        // Every seat's placement has its own actor; only accepting players
        // agree to a truce, and accepting never obliges another seat.
        {
            let a = SeatId(0);
            let b = SeatId(1);
            let mut copy = state.clone();
            let selection = ApnapSelection {
                players: RecipientRef::AllPlayers,
                zone: ApnapZone::Battlefield,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
                count: 1, count_expr: None, minimum: Some(0), alternative_discard: None, hidden: false,
                action: ApnapAction::CounterAttackChoice { goad: false },
            };
            let object = apnap_eligible_for(&copy, &catalog, &entry, &selection, b).unwrap()[0];
            let request = |selected| ApnapChoice {
                mana: None,
                stack: entry.id, path: InstructionPath::flat(0).unwrap(), selection: selection.clone(),
                order: vec![a, b], cursor: 2, active: b,
                chosen: vec![ApnapSeatChoice { seat: a, selected: vec![] }, ApnapSeatChoice { seat: b, selected }],
            };
            assert!(matches!(request(vec![]).finish_commit(&mut copy, &catalog, &entry, None), Ok(ApnapStep::Complete(false))));
            assert!(copy.player(a).unwrap().attack_truces.is_empty());
            assert!(request(vec![object, object]).finish_commit(&mut copy, &catalog, &entry, None).is_err());
            assert!(matches!(request(vec![object]).finish_commit(&mut copy, &catalog, &entry, None), Ok(ApnapStep::Complete(true))));
            assert_eq!(copy.object(object).unwrap().counters.get("+1/+1"), Some(&2));
            assert_eq!(copy.player(a).unwrap().attack_truces, BTreeSet::from([b]));
            assert!(crate::game::events::journal(&copy).iter().any(|row| matches!(
                row.kind, crate::game::events::EventKind::CounterPlaced { subject, actor: Some(seat), amount: 2, .. }
                    if subject == object && seat == b
            )));
            copy.begin_player_turn(a).unwrap();
            assert!(copy.player(a).unwrap().attack_truces.is_empty());
        }

        // Reuse this two-seat creature fixture for the public counter choice.
        {
            use crate::game::artifacts::{ControllerRelation, CounterKind};
            let mut copy = state.clone();
            let selection = ApnapSelection {
                players: RecipientRef::Controller,
                zone: ApnapZone::Battlefield,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    controller: ControllerRelation::ContextController,
                    ..Default::default()
                },
                count: 1,
                count_expr: None,
                alternative_discard: None,
                minimum: Some(0),
                hidden: false,
                action: ApnapAction::PlaceCounters { kind: CounterKind::PlusOnePlusOne, amount: 2 },
            };
            selection.validate().unwrap();
            let mandatory = ApnapSelection {
                minimum: Some(1),
                ..selection.clone()
            };
            mandatory.validate().unwrap();
            assert!(ApnapSelection {
                minimum: Some(2),
                ..mandatory.clone()
            }.validate().is_err());

            // Breena's captured trigger draws for the attacker before its mandatory choice.
            use crate::game::artifacts::{TriggerEvent, fixture_ability};
            use crate::game::events::{
                AttackSubject, Cardinality, PlayerAttackedAttacker, PlayerAttackedDefender,
                SourceRoster, Subscription, Timing,
            };
            let counter_choice = Operation::ChooseCardsApnap { selection: mandatory };
            let mut grouped_attack = fixture_ability(
                "d11e627b-8a48-411d-a261-2c9a02a758ba:trigger:front:n2",
                AbilityKind::Triggered {
                    event: TriggerEvent::Subscription(Subscription {
                        source: SourceRoster::Battlefield,
                        timing: Timing::Attack {
                            subject: AttackSubject::PlayerAttacked {
                                attacker: PlayerAttackedAttacker::Any,
                                defender: PlayerAttackedDefender::OpponentWithMoreLife,
                                min_attackers: 1,
                                per_player: true,
                            },
                        },
                        cardinality: Cardinality::EachMember,
                        limit: None,
                        intervening: None,
                    }),
                },
                vec![],
                vec![
                    Operation::DrawFor { amount: 1, recipient: RecipientRef::ContextPlayer },
                    counter_choice.clone(),
                ],
            );
            super::super::validate_ability_operations(&catalog, &grouped_attack).unwrap();
            grouped_attack.instructions[1] = Operation::ChooseCardsApnap {
                selection: selection.clone(),
            };
            assert!(super::super::validate_ability_operations(&catalog, &grouped_attack).is_err());

            let standalone = fixture_ability(
                format!("{spell_id}:spell"),
                AbilityKind::Spell,
                vec![],
                vec![counter_choice],
            );
            assert!(super::super::validate_ability_operations(&catalog, &standalone).is_err());

            let alice = SeatId(0);
            let own = apnap_eligible_for(&copy, &catalog, &entry, &selection, alice).unwrap()[0];
            let other = apnap_eligible_for(&copy, &catalog, &entry, &selection, SeatId(1)).unwrap()[0];
            let request = |selected| ApnapChoice {
                mana:None,
                stack: entry.id,
                path: InstructionPath::flat(0).unwrap(),
                selection: selection.clone(),
                order: vec![alice],
                cursor: 1,
                active: alice,
                chosen: vec![ApnapSeatChoice { seat: alice, selected }],
            };
            assert!(request(vec![other]).finish_commit(&mut copy, &catalog, &entry, None).is_err());
            assert!(matches!(request(vec![]).finish_commit(&mut copy, &catalog, &entry, None),
                Ok(ApnapStep::Complete(false))));
            assert!(matches!(request(vec![own]).finish_commit(&mut copy, &catalog, &entry, None),
                Ok(ApnapStep::Complete(true))));
            assert_eq!(copy.object(own).unwrap().counters.get("+1/+1"), Some(&2));
            assert_eq!(copy.object(own).unwrap().zone, Zone::Battlefield);
            assert!(!copy.object(other).unwrap().counters.contains_key("+1/+1"));
        }

        {
            let mut copy = state.clone();
            let selection = ApnapSelection {
                players: RecipientRef::AllPlayers, zone: ApnapZone::Battlefield,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                    ..Default::default()
                },
                count: 1, minimum: Some(0), hidden: false, alternative_discard: None,
                count_expr: None, action: ApnapAction::KeepCreaturesByPower { limit: 4 },
            };
            selection.validate().unwrap();
            let alice = SeatId(0);
            let bob = SeatId(1);
            let bob_cards = apnap_eligible_for(&copy, &catalog, &entry, &selection, bob).unwrap();
            assert_eq!(bob_cards.len(), 3);
            assert!(validate_kept_power(&copy, &catalog, bob, selection.action, &bob_cards).is_err());
            assert!(validate_kept_power(&copy, &catalog, alice, selection.action, &bob_cards[..1]).is_err());
            assert!(validate_kept_power(&copy, &catalog, bob, selection.action, &[bob_cards[0]; 2]).is_err());
            let request = ApnapChoice {
                mana: None,
                stack: entry.id, path: InstructionPath::flat(0).unwrap(),
                selection, order: vec![alice, bob], cursor: 2, active: bob,
                chosen: vec![ApnapSeatChoice { seat: alice, selected: vec![] },
                    ApnapSeatChoice { seat: bob, selected: bob_cards[..2].to_vec() }],
            };
            assert!(matches!(request.finish_commit(&mut copy, &catalog, &entry, None),
                Ok(ApnapStep::Complete(true))));
            assert!(copy.objects_in(alice, Zone::Battlefield).is_empty());
            assert_eq!(copy.objects_in(bob, Zone::Battlefield).len(), 2);
            assert_eq!(crate::game::events::journal(&copy).iter().filter(|event|
                matches!(&event.kind, crate::game::events::EventKind::ZoneChanged {
                    details: Some(details), .. } if details.sacrificed)).count(), 2);
        }

        for (eligible_len, expected_up, expected_down) in [
            (0usize, 0usize, 0usize),
            (1, 1, 0),
            (2, 1, 1),
            (3, 2, 1),
            (4, 2, 2),
            (5, 3, 2),
        ] {
            assert_eq!(
                resolve_apnap_count_for(&state, &catalog, &entry, &selection_up, eligible_len)
                    .unwrap(),
                expected_up
            );
            assert_eq!(
                resolve_apnap_count_for(&state, &catalog, &entry, &selection_down, eligible_len)
                    .unwrap(),
                expected_down
            );
        }

        // Alice has 1 creature (rounds down to 0 -> skipped); Bob has 3 (rounds down to 1).
        match ApnapChoice::begin(&state, &catalog, &entry, InstructionPath::flat(0).unwrap())
            .unwrap()
        {
            ApnapStep::AwaitingSeat(choice) => {
                assert_eq!(choice.actor(), SeatId(1));
                let slot = choice.slot(&state, &catalog, &entry).unwrap();
                assert_eq!(slot.min, 1);
                assert_eq!(slot.max, 1);
                assert_eq!(slot.options.len(), 3);
            }
            _ => panic!("expected Bob to be prompted after Alice is skipped"),
        }
    }

    #[test]
    fn apnap_alternative_discard_offers_separate_qualifying_and_fallback_slots() {
        use crate::game::artifacts::{
            AbilityDefinition, AbilityKind, CardProvenance, ManaColor, ManaCost,
            fixture_catalog_v6_with_tokens,
        };
        use crate::game::scheduler::{ProgramRef, StackKind, StackObject};
        use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

        let pin = "2".repeat(64);
        let spell_id = "00000000-0000-0000-0000-000000000b01";
        let basic_land_id = "00000000-0000-0000-0000-000000000b02";
        let nonbasic_id = "00000000-0000-0000-0000-000000000b03";
        let selection = ApnapSelection {
            players: RecipientRef::Controller,
            zone: ApnapZone::Hand,
            predicate: ObjectPredicate {
                zones: vec![Zone::Hand],
                ..ObjectPredicate::default()
            },
            count: 1,
            count_expr: None,
            alternative_discard: Some(AlternativeDiscardSpec {
                fallback_count: 2,
                qualifying_queries: vec![ObjectPredicate {
                    zones: vec![Zone::Hand],
                    supertypes_all: vec!["basic".into()],
                    types_any: vec![CardType::Land],
                    token: Some(false),
                    ..ObjectPredicate::default()
                }],
            }),
            minimum: None,
            hidden: true,
            action: ApnapAction::Discard,
        };
        let make_def = |id: &str, name: &str, card_types: Vec<CardType>, basic: bool| {
            CardDefinition {
                layout: Default::default(),
                secondary_face: None,
                snow: false,
                world: false,
                id: id.into(),
                name: name.into(),
                card_types,
                legendary: false,
                basic,
                token: false,
                subtypes: vec![],
                power: None,
                toughness: None,
                keywords: vec![],
                colors: vec![],
                color_identity: vec![],
                mana_cost: None,
                aura_enchant: None,
                abilities: vec![],
                source: CardProvenance {
                    oracle_source_hash: pin.clone(),
                    rulings_source_hash: pin.clone(),
                    card_program_fingerprint: pin.clone(),
                    commander_legal: true,
                },
                saga_final_chapter: None,
            }
        };
        let mut spell_def = make_def(spell_id, "Thirst Test", vec![CardType::Instant], false);
        spell_def.colors = vec![ManaColor::Blue];
        spell_def.color_identity = vec![ManaColor::Blue];
        spell_def.mana_cost = Some(ManaCost {
            generic: 2,
            colored: [0; 6],
        });
        spell_def.abilities = vec![AbilityDefinition {
            id: format!("{spell_id}:spell"),
            kind: AbilityKind::Spell,
            targets: vec![],
            instructions: vec![Operation::ChooseCardsApnap {
                selection: selection.clone(),
            }],
            costs: None,
            modes: vec![],
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: vec![],
        }];
        let make_land = |id: &str, name: &str, basic: bool, output: ManaColor| {
            let mut land = make_def(id, name, vec![CardType::Land], basic);
            if output != ManaColor::Colorless {
                land.color_identity.push(output);
            }
            land.abilities.push(crate::game::artifacts::fixture_ability(
                format!("{id}:mana"),
                AbilityKind::Activated {
                    activation: crate::game::artifacts::ActivationSpec::from_v1(output),
                },
                vec![],
                vec![],
            ));
            land
        };
        let mut basic_def = make_land(basic_land_id, "Island", true, ManaColor::Blue);
        basic_def.subtypes.push("island".into());
        let nonbasic_def = make_land(nonbasic_id, "Reliquary Tower", false, ManaColor::Colorless);
        let catalog =
            fixture_catalog_v6_with_tokens(vec![spell_def, basic_def, nonbasic_def], vec![])
                .unwrap();
        let entry = StackEntry {
            id: StackId(1),
            note: None,
            public_announcement: None,
            paid_cost: None,
            counter_target_snapshot: None,
            is_copy: false,
            ward_payment: None,
            previous_effect_result: None,
            action_announcement: None,
            trigger_context: Default::default(),
            trigger_source_damage: None,
            triggered_modes: Vec::new(),
            triggered_target_groups: Vec::new(),
            triggered_damage_shares: Vec::new(),
            trigger_declaration: None,
            trigger_occurrence: None,
            object: StackObject {
                controller: SeatId(0),
                kind: StackKind::Spell,
                source: None,
                program: ProgramRef {
                    card: spell_id.into(),
                    ability: Some(format!("{spell_id}:spell")),
                },
                targets: Vec::new(),
            },
            instruction: 0,
            targets_checked: true,
            reflexive_body: Vec::new(),
            reflexive_paid_x: None,
        };
        let state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "w9-alt-discard".into(),
                seed: 23,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "Alice".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "Bob".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    FixtureCard {
                        definition: basic_land_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: nonbasic_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: nonbasic_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        let choice = match ApnapChoice::begin(
            &state,
            &catalog,
            &entry,
            InstructionPath::flat(0).unwrap(),
        )
        .unwrap()
        {
            ApnapStep::AwaitingSeat(choice) => choice,
            _ => panic!("expected Alice to be prompted for alternative discard"),
        };
        let slots = choice.slots(&state, &catalog, &entry).unwrap();
        assert_eq!(slots.len(), 2);
        assert_eq!(slots[0].id, replies::ALTERNATIVE_DISCARD_QUALIFYING);
        assert_eq!(slots[0].min, 0);
        assert_eq!(slots[0].max, 1);
        assert_eq!(slots[0].options.len(), 1);
        assert_eq!(slots[1].id, replies::SELECTION_CARDS);
        assert_eq!(slots[1].min, 0);
        assert_eq!(slots[1].max, 2);
        assert_eq!(slots[1].options.len(), 3);
        let prompt = choice.prompt(&state, &catalog, &entry, SeatId(0)).unwrap();
        assert_eq!(prompt.count, 2);
        assert_eq!(prompt.observed.len(), 3);
        // Without a qualifying basic land, only the 2-card fallback slot is offered.
        let no_qual_state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "w9-alt-discard-fallback".into(),
                seed: 24,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "Alice".into(),
                        life: 40,
                    },
                    FixturePlayer {
                        label: "Bob".into(),
                        life: 40,
                    },
                ],
                cards: vec![
                    FixtureCard {
                        definition: nonbasic_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: nonbasic_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Hand,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .unwrap();
        let fallback_choice = match ApnapChoice::begin(
            &no_qual_state,
            &catalog,
            &entry,
            InstructionPath::flat(0).unwrap(),
        )
        .unwrap()
        {
            ApnapStep::AwaitingSeat(choice) => choice,
            _ => panic!("expected Alice to be prompted for fallback discard"),
        };
        let fallback_slots = fallback_choice
            .slots(&no_qual_state, &catalog, &entry)
            .unwrap();
        assert_eq!(fallback_slots.len(), 1);
        assert_eq!(fallback_slots[0].id, replies::SELECTION_CARDS);
        assert_eq!(fallback_slots[0].min, 2);
        assert_eq!(fallback_slots[0].max, 2);
    }
}
