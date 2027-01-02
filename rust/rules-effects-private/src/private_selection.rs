//! Scope an ordinary authored private choice without mutating game state.

#[allow(unused_imports)]
use crate::ext_prelude::*;

pub use self::hand_inspection::RevealedHandExt;
pub use self::hand_inspection::HandInspectionRequestExt;
pub use self::hand_inspection::HandInspectionMoveExt;
pub use self::target_library_inspection::TargetLibraryInspectionRequestExt;
pub use self::target_library_inspection::TargetLibraryInspectionMoveExt;

pub use np_rules_state_data::effects::private_selection::{PrivateOperand, PrivateChoice, PrivateMove, ApnapSeatChoice, ApnapChoice, ApnapMove};

pub mod arrival_hand;
pub mod hand_inspection;
pub mod keep_permanent_types;
pub mod shared_entry_return;
pub mod target_library_inspection;
use keep_permanent_types::KeepPlan;
use crate::compat::{effect_error, invalid_state};
use np_card_program::artifacts::instruction_path::InstructionPath;
use np_card_program::artifacts::library::{
    LibraryInstruction, LibrarySelectionMax, RemainderOrder, VariableSelectedDestination,
    VariableSelectionPolicy,
};
use np_card_program::artifacts::private_selection::{
    AlternativeDiscardSpec, ApnapAction, ApnapSelection, ApnapZone, HandSelection, LandPlacement,
    LandSearch,
    LandSelector, LibraryCardFilter, LibraryRestDestination, LibrarySearchDestination, LibrarySearchRule,
    LibrarySelection,
};
use np_card_program::artifacts::quantity::AmountExpr;
use np_card_program::artifacts::{CardDefinition, CardType, ManaColor, ObjectPredicate, Operation, RecipientRef,
};
use np_rules_state_data::artifacts::Catalog;
use crate::compat::replies;
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{
    ObjectRef, PrivateDomain, PrivateZoneScope, SeatId, StackId, State, Zone,
};
use np_rules_state_data::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, Selection, Target};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;


#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Placement {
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
pub struct ChosenMove {
    pub object: ObjectRef,
    pub placement: Placement,
    pub reveal: bool,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum AcceptedPrivateChoice {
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
pub struct ChoiceBounds {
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

pub trait PrivateOperandExt: Sized {
    fn of(operation: &Operation) -> Option<Self>;
    fn scope(&self) -> PrivateZoneScope;
    fn bounds(&self, eligible: usize) -> ChoiceBounds;
    fn bounds_with_max(&self, eligible: usize, resolved_max: Option<u16>) -> ChoiceBounds;
}

impl PrivateOperandExt for PrivateOperand {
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

fn resolve_discarded_source_mana_value(host: &dyn crate::host::EffectsPrivateHost,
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
    let receipt = host.paid_departure(
        state,
        source,
        payment.departure_event,
        paid.payer,
        &paid.ability,
        payment.slot,
        np_rules_state_data::events::PaidDepartureKind::Discard,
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
    let public_arrival = np_rules_state_data::state::zone_is_public(receipt.destination) && !face_down;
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

pub fn matches_library_card_filter(
    definition: &CardDefinition,
    filter: &LibraryCardFilter,
    announced_x: Option<u32>,
    discarded_mana_value: Option<u32>,
) -> bool {
    if filter.minimum_color_count.is_some_and(|minimum| {
        let colors: BTreeSet<_> = definition.colors.iter().copied()
            .filter(|color| *color != np_card_program::artifacts::ManaColor::Colorless)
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

pub fn matches_land_selector(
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
    host: &dyn crate::host::EffectsPrivateHost,
    state: &State,
    catalog: &Catalog,
) -> Result<Vec<crate::host::StaticPermissionSource>, Error> {
    use crate::host::StaticPermissionSource;
    use np_card_program::permission_spec::static_permissions::StaticActionPermission;
    
    let mut sources = Vec::new();
    for card in state.battlefield() {
        if card.phased_out || card.face_down {
            continue;
        }
        let programs = host.active_source_abilities(state, catalog, card.reference())?;
        for program in programs {
            if let np_card_program::artifacts::AbilityKind::StaticActionPermission {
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

fn private_library_owner(host: &dyn crate::host::EffectsPrivateHost,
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
        let owners = host.bindings_bound_player_set(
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

pub fn evaluate_search_decision(
    host: &dyn crate::host::EffectsPrivateHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    searcher: SeatId,
) -> Result<crate::host::LibrarySearchDecision, Error> {
    let sources = collect_library_search_permissions(host, state, catalog)?;
    Ok(host.evaluate_library_search_permission(
        state,
        searcher,
        entry.object.controller,
        &sources,
    ))
}

fn effective_scope(host: &dyn crate::host::EffectsPrivateHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    searcher: SeatId,
    operand: &PrivateOperand,
) -> Result<PrivateZoneScope, Error> {
    if is_library_search_operand(operand) {
        match evaluate_search_decision(host, state, catalog, entry, searcher)? {
            crate::host::LibrarySearchDecision::Allowed => {
                return Ok(PrivateZoneScope::Library);
            }
            crate::host::LibrarySearchDecision::TopOnly { count } => {
                let requested = usize::try_from(count).map_err(|_| {
                    invalid_state("library search top_count exceeds platform usize")
                })?;
                return Ok(PrivateZoneScope::LibraryTop { requested });
            }
            crate::host::LibrarySearchDecision::Prohibited => {
                return Ok(PrivateZoneScope::LibraryTop { requested: 0 });
            }
        }
    }
    if matches!(operand, PrivateOperand::Library(LibrarySelection::OrderTopByPaidX)) {
        let announced = host.bindings_paid_announced_x(state, catalog, entry)?;
        let requested = usize::try_from(announced)
            .map_err(|_| invalid_state("paid library order count exceeds platform usize"))?;
        return Ok(PrivateZoneScope::LibraryTop { requested });
    }
    if let PrivateOperand::VariableSelection { look_count, .. } = operand {
        let resolved = host.amounts_magnitude(state, catalog, entry, look_count)?;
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

pub trait PrivateChoiceExt: Sized {
    fn begin(host: &dyn crate::host::EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: InstructionPath,
    ) -> Result<Self, Error>;
    fn inspect(host: &dyn crate::host::EffectsPrivateHost,
        state: &State, entry: &StackEntry, operand: &PrivateOperand,
        actor: SeatId, owner: SeatId, scope: PrivateZoneScope,
    ) -> Result<PrivateDomain, Error>;
    fn check_subjects(&self, host: &dyn crate::host::EffectsPrivateHost, state: &State, entry: &StackEntry, selected: &[ObjectRef]) -> Result<(), Error>;
    fn actor(&self) -> SeatId;
    fn path(&self) -> &InstructionPath;
    fn validate(
        &self, host: &dyn crate::host::EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error>;
    fn authorized_inspection(
        &self, host: &dyn crate::host::EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        viewer: SeatId,
    ) -> Result<Vec<ObjectRef>, Error>;
    fn presentation_subjects(&self) -> Vec<ObjectRef>;
    fn collection_types(host: &dyn crate::host::EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        reference: ObjectRef,
    ) -> Result<(bool, bool), Error>;
    fn search_rule(&self) -> Option<&LibrarySearchRule>;
    fn validate_collection(
        &self, host: &dyn crate::host::EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        selected: &[ObjectRef],
    ) -> Result<(), Error>;
    fn eligible(
        &self, host: &dyn crate::host::EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Vec<ObjectRef>, Error>;
    fn slot(
        &self, host: &dyn crate::host::EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error>;
    fn remainder_order_slot_id(&self) -> Option<&'static str>;
    fn orders_bottom(&self) -> bool;
    fn bottom_order_slot(&self, cards: &ChoiceSlot) -> Result<Option<ChoiceSlot>, Error>;
    fn placement_zones(&self, host: &dyn crate::host::EffectsPrivateHost, state: &State, catalog: &Catalog) -> Result<Vec<Zone>, Error>;
    fn placement_slot(&self, host: &dyn crate::host::EffectsPrivateHost, state: &State, catalog: &Catalog) -> Result<Option<ChoiceSlot>, Error>;
    fn search_destination(
        &self, host: &dyn crate::host::EffectsPrivateHost, state: &State, catalog: &Catalog, count: usize, selection: &Selection,
    ) -> Result<Option<Zone>, Error>;
    fn apply_search_destination(plan: &mut AcceptedPrivateChoice, zone: Zone) -> Result<(), Error>;
    fn read_selection(
        &self, host: &dyn crate::host::EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
    ) -> Result<Vec<ObjectRef>, Error>;
    fn checked_plan(
        &self, host: &dyn crate::host::EffectsPrivateHost, state: &State, catalog: &Catalog, selected: Vec<ObjectRef>,
    ) -> Result<AcceptedPrivateChoice, Error>;
    fn plan(&self, selected: Vec<ObjectRef>) -> Result<AcceptedPrivateChoice, Error>;
}

impl PrivateChoiceExt for PrivateChoice {
    fn begin(host: &dyn crate::host::EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: InstructionPath,
    ) -> Result<Self, Error> {
        let operand = PrivateOperand::of(private_operation_at(host, state, catalog, entry, &path)?)
            .ok_or_else(|| invalid_state("private selection has no authored operand"))?;
        if !entry.targets_checked {
            return Err(invalid_state(
                "private selection has not passed resolution preflight",
            ));
        }
        let actor = private_actor(host, state, catalog, entry, &path)?
            .ok_or_else(|| invalid_state("private selection has no live authorized viewer"))?;
        let owner = private_library_owner(host, state, entry, actor, &operand)?;
        let scope = effective_scope(host, state, catalog, entry, actor, &operand)?;
        let resolved_max_count = match &operand {
            PrivateOperand::Library(LibrarySelection::SearchLibrary {
                max_count_expr: Some(expr),
                ..
            }) => {
                let raw = host.amounts_magnitude(state, catalog, entry, expr)?;
                Some(u16::try_from(raw).unwrap_or(u16::MAX))
            }
            _ => None,
        };
        let domain = Self::inspect(host, state, entry, &operand, actor, owner, scope)?;
        Ok(Self {
            stack: entry.id,
            path,
            operand,
            domain,
            resolved_max_count,
        })
    }
    fn inspect(host: &dyn crate::host::EffectsPrivateHost,
        state: &State, entry: &StackEntry, operand: &PrivateOperand,
        actor: SeatId, owner: SeatId, scope: PrivateZoneScope,
    ) -> Result<PrivateDomain, Error> {
        if matches!(operand, PrivateOperand::Library(selection) if selection.is_opponent_battlefield_search()) {
            if actor != entry.object.controller || actor == owner || !entry.targets_checked
                || private_library_owner(host, state, entry, actor, operand)? != owner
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
            return host.inspect_cross_seat_library_top(state, actor, owner, requested)
                .map_err(|error| effect_error(entry, error));
        }
        host.inspect_private_domain(state, actor, owner, scope).map_err(|error| effect_error(entry, error))
    }
    fn check_subjects(&self, host: &dyn crate::host::EffectsPrivateHost, state: &State, entry: &StackEntry, selected: &[ObjectRef]) -> Result<(), Error> {
        if matches!(&self.operand, PrivateOperand::Library(selection) if selection.is_opponent_battlefield_search()) {
            host.validate_cross_seat_library_selection(state, &self.domain, selected)
        } else {
            host.validate_private_selection(state, &self.domain, selected)
        }.map_err(|error| effect_error(entry, error))
    }
    fn actor(&self) -> SeatId {
        self.domain.actor()
    }
    fn path(&self) -> &InstructionPath {
        &self.path
    }
    fn validate(
        &self, host: &dyn crate::host::EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        let actual = PrivateOperand::of(private_operation_at(host, state, catalog, entry, &self.path)?);
        let scope_ok = if self.orders_bottom() || matches!(&self.operand, PrivateOperand::VariableSelection {
            selection_policy: VariableSelectionPolicy::UpToMatchingControlledLands
                | VariableSelectionPolicy::UpToSourceChosenCreatureType { .. }
                | VariableSelectionPolicy::RandomMatching
                | VariableSelectionPolicy::UpToMatchingOrDoubleFaced
                | VariableSelectionPolicy::UpToMatchingWithEntryCounters { .. }, ..
        }) {
            self.domain.scope() == effective_scope(host, state, catalog, entry, self.actor(), &self.operand)?
        } else if matches!(&self.operand, PrivateOperand::VariableSelection { .. }) {
            // The dynamic look count is frozen at resolution begin time; keep
            // the captured LibraryTop window unchanged across resume/replay.
            matches!(self.domain.scope(), PrivateZoneScope::LibraryTop { .. })
        } else {
            let expected_scope =
                effective_scope(host, state, catalog, entry, self.actor(), &self.operand)?;
            if matches!(&self.operand, PrivateOperand::Library(selection) if selection.is_opponent_battlefield_search()) {
                self.domain == Self::inspect(
host,                     state, entry, &self.operand, self.actor(), self.domain.owner(), expected_scope,
                )?
            } else {
                self.domain.scope() == expected_scope
            }
        };
        let expected_owner = private_library_owner(host, state, entry, self.domain.actor(), &self.operand)?;
        let resolved_max_ok = match &self.operand {
            PrivateOperand::Library(LibrarySelection::SearchLibrary {
                max_count_expr: Some(expr),
                ..
            }) => {
                // No actions may intervene in a pending search. Restore must
                // authenticate the derived bound, including a legitimate zero.
                let raw = host.amounts_magnitude(state, catalog, entry, expr)?;
                self.resolved_max_count == Some(u16::try_from(raw).unwrap_or(u16::MAX))
            }
            _ => self.resolved_max_count.is_none(),
        };
        if !entry.targets_checked
            || actual.as_ref() != Some(&self.operand)
            || entry.id != self.stack
            || Some(self.domain.actor()) != private_actor(host, state, catalog, entry, &self.path)?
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
            let found = crate::compat::journal(state).iter().any(|row| {
                row.cause == crate::compat::cause(entry) && matches!(row.kind, np_rules_state_data::events::EventKind::LibraryTopRevealed {
                    owner, object, ..
                } if owner == self.domain.owner() && object == *top)
            });
            if !found {
                return Err(invalid_state("optional graveyard lost the exact public reveal receipt"));
            }
        }
        self.check_subjects(host, state, entry, &[])
    }
    fn authorized_inspection(
        &self, host: &dyn crate::host::EffectsPrivateHost,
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
        self.validate(host, state, catalog, entry)?;
        Ok(self.presentation_subjects())
    }
    fn presentation_subjects(&self) -> Vec<ObjectRef> {
        let mut subjects = self.domain.subjects().to_vec();
        if self.domain.scope() == PrivateZoneScope::Library || self.actor() != self.domain.owner() {
            subjects.sort_unstable();
        }
        subjects
    }
    fn collection_types(host: &dyn crate::host::EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        reference: ObjectRef,
    ) -> Result<(bool, bool), Error> {
        let facts = host.current_characteristics(state, catalog, reference)?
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
        &self, host: &dyn crate::host::EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        selected: &[ObjectRef],
    ) -> Result<(), Error> {
        if self.search_rule().is_some_and(LibrarySearchRule::distinct) {
            let mut names = BTreeSet::new();
            for &reference in selected {
                let facts = host.current_characteristics(state, catalog, reference)?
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
                host.current_characteristics(state, catalog, object)?
                    .ok_or_else(|| invalid_state("library outcome lacks exact selected characteristics"))
            }).collect::<Result<Vec<_>, Error>>()?;
            let accepted = match rule {
                LibrarySearchRule::PairedForestAndPlains => {
                    np_rule_kernel::paired_land_search::paired_land_search_roles(facts.into_iter().map(|fact| {
                        (fact.reference.id.0.to_string(), fact.subtypes.into_iter()
                            .map(|name| name.to_ascii_lowercase()).collect())
                    }).collect()).1
                }
                LibrarySearchRule::TwoBasicLandsWithSharedType => match facts.as_slice() {
                    [] | [_] => true,
                    [a, b] => host.share_land_type(a, b),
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
                .map(|&object| Self::collection_types(host, state, catalog, object))
                .collect::<Result<Vec<_>, _>>()?;
            if !hand.accepts_collection(&types) {
                return Err(Error::new(ErrorCode::InvalidSelection, "invalid hand entry type combination"));
            }
        }
        Ok(())
    }
    fn eligible(
        &self, host: &dyn crate::host::EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Vec<ObjectRef>, Error> {
        if matches!(&self.operand, PrivateOperand::Library(LibrarySelection::RevealTopCreatureToHandOtherwiseMayGraveyard)) {
            let [top] = self.domain.subjects() else { return Ok(Vec::new()) };
            let facts = host.current_characteristics(state, catalog, *top)?
                .ok_or_else(|| invalid_state("revealed top card lost its characteristics"))?;
            return Ok(if facts.has_type(CardType::Creature) { Vec::new() } else { vec![*top] });
        }
        if matches!(self.operand, PrivateOperand::Library(LibrarySelection::TopLandTapped
            | LibrarySelection::TopLand | LibrarySelection::TopLandTappedOtherwiseHand | LibrarySelection::TopLandTappedOrBottom)) {
            let mut eligible = Vec::new();
            for reference in self.presentation_subjects() {
                if host.current_characteristics(state, catalog, reference)?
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
                if hand.accepts_collection(&[Self::collection_types(host, state, catalog, reference)?]) {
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
            let context = crate::host::MatchContext {
                controller: self.actor(),
                source: entry.object.source,
            };
            let mut candidates = Vec::new();
            for reference in self.presentation_subjects() {
                let Some(facts) =
                    host.current_characteristics(state, catalog, reference)?
                else {
                    continue;
                };
                if host.layers_matches(&facts, predicate, context) {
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
            let context = crate::host::MatchContext {
                controller: self.actor(),
                source: entry.object.source,
            };
            let mut candidates = Vec::new();
            for reference in self.presentation_subjects() {
                let Some(facts) =
                    host.current_characteristics(state, catalog, reference)?
                else {
                    continue;
                };
                if slot_predicates
                    .iter()
                    .any(|predicate| host.layers_matches(&facts, predicate, context))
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
            let context = crate::host::MatchContext {
                controller: self.actor(),
                source: entry.object.source,
            };
            let mana_limit = (*selection_policy == VariableSelectionPolicy::UpToMatchingControlledLands)
                .then(|| arrival_hand::controlled_land_count(host, state, catalog, self.actor()))
                .transpose()?;
            let mut candidates = Vec::new();
            for reference in self.presentation_subjects() {
                let Some(facts) =
                    host.current_characteristics(state, catalog, reference)?
                else {
                    continue;
                };
                if mana_limit.is_some_and(|limit| !facts.mana_value.is_some_and(|value| value <= limit))
                    || (matches!(selection_policy, VariableSelectionPolicy::UpToSourceChosenCreatureType { .. })
                        && !entry.object.source.is_some_and(|source|
                            host.chosen_type_matches(state, source, &facts)))
                {
                    continue;
                }
                if predicate_groups.iter().any(|group| {
                    group
                        .iter()
                        .any(|predicate| host.layers_matches(&facts, predicate, context))
                }) || (*selection_policy == VariableSelectionPolicy::UpToMatchingOrDoubleFaced
                    && state.object(reference).ok().and_then(|card| catalog.card(&card.definition))
                        .is_some_and(|def| matches!(def.layout,
                            np_card_program::artifacts::CardLayout::Transform
                            | np_card_program::artifacts::CardLayout::ModalDfc)))
                {
                    candidates.push(reference);
                }
            }
            return Ok(candidates);
        }
        if let PrivateOperand::Hand(HandSelection::PutAttacking {filter})=&self.operand {
            return arrival_hand::eligible_attackers(host, state,catalog,self.actor(),self.presentation_subjects(),filter);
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
            let context = crate::host::MatchContext { controller: self.actor(), source: entry.object.source };
            let mut candidates = Vec::new();
            for object in self.presentation_subjects() {
                if state.object(object).is_ok_and(|card| !card.kind.is_token())
                    && host.current_characteristics(state, catalog, object)?
                        .is_some_and(|facts| host.layers_matches(&facts, predicate, context))
                {
                    candidates.push(object);
                }
            }
            return Ok(candidates);
        }
        let land_count_filter = if matches!(self.operand,
            PrivateOperand::Hand(HandSelection::PutLandCountBoundedPermanentTapped))
        {
            Some(arrival_hand::land_count_bounded_permanent_filter(host, state, catalog, self.actor())?)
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
                host.bindings_paid_announced_x(state, catalog, entry)?,
            ),
            _ => None,
        };
        let discarded_mana_value = match card_filter {
            Some(filter) if filter_uses_discarded_source_mana_value(filter) => {
                resolve_discarded_source_mana_value(host, state, entry)?
            }
            _ => None,
        };
        let required_name: Option<String> = match &self.operand {
            PrivateOperand::Library(LibrarySelection::SearchTargetedLibrary {
                name_target_slot: Some(slot),
                ..
            }) => match host.bindings_current_bound_target(state, entry, usize::from(*slot))? {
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
                use np_card_program::artifacts::quantity::EffectiveStat;
                use np_rules_state_data::events::departures::QuantityDemand;
                let source = entry.object.source.ok_or_else(||
                    invalid_state("legendary permanent search lost its exact source"))?;
                let power = host.read_source_stat(state, catalog, source, EffectiveStat::Power)?
                    .or_else(|| host.departure(state, source)
                        .and_then(|receipt| receipt.quantity(&QuantityDemand::SourceStat(EffectiveStat::Power)))
                        .and_then(|seal| seal.value))
                    .unwrap_or(0);
                Some(i64::from(power) - 1)
            }
            Some(LibrarySearchRule::ManaValueByControlledLands) => Some(i64::from(
                host.count_controlled_type(state, catalog, self.actor(), CardType::Land)?
            )),
            Some(LibrarySearchRule::ManaValueByBlackDevotion) => Some(
                host.count_devotion(state, catalog, self.actor(), &[ManaColor::Black])?
                    .ok_or_else(|| invalid_state("devotion search lacks its live controller"))?
            ),
            _ => None,
        };
        let shared_colors = if matches!(self.search_rule(), Some(LibrarySearchRule::ColorSharedWithLegendaryCreature)) {
            
            let mut colors = Vec::new();
            for card in state.battlefield().filter(|card| card.controller == self.actor() && !card.phased_out) {
                if let Some(facts) = host.current_characteristics(state, catalog, card.reference())?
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
            let (_, receipt) = host.amounts_paid_sacrifice_receipt(
                state, catalog, entry, np_card_program::artifacts::cost::CostSlotId(0),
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
                let facts = host.current_characteristics(state, catalog, reference)?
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
                        || host.share_creature_type(paid, &facts);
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
    fn slot(
        &self, host: &dyn crate::host::EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error> {
        self.validate(host, state, catalog, entry)?;
        let offered = self.eligible(host, state, catalog, entry)?;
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
    fn bottom_order_slot(&self, cards: &ChoiceSlot) -> Result<Option<ChoiceSlot>, Error> {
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
    fn placement_zones(&self, host: &dyn crate::host::EffectsPrivateHost, state: &State, catalog: &Catalog) -> Result<Vec<Zone>, Error> {
        match self.search_rule() {
            Some(LibrarySearchRule::RevealedCreatureToHandOrGraveyard) => Ok(vec![Zone::Hand, Zone::Graveyard]),
            Some(LibrarySearchRule::PlainsTappedOrHandIfBehind)
                if host.opponent_has_more_lands(state, catalog, self.actor())
                    .map_err(|_| invalid_state("library placement lacks current land counts"))? =>
            {
                Ok(vec![Zone::Hand, Zone::Battlefield])
            }
            _ => Ok(Vec::new()),
        }
    }
    fn placement_slot(&self, host: &dyn crate::host::EffectsPrivateHost, state: &State, catalog: &Catalog) -> Result<Option<ChoiceSlot>, Error> {
        if matches!(self.operand,PrivateOperand::Hand(HandSelection::PutAttacking { .. })) {
            let aims=arrival_hand::candidates(host, state,catalog,self.actor())?;
            return Ok((aims.len()>1).then(||ChoiceSlot {id:arrival_hand::ATTACK_AIM.into(),min:0,max:1,
                options:aims.into_iter().map(|aim|ChoiceValue::Target {target:arrival_hand::aim_target(aim)}).collect()}));
        }

        let zones = self.placement_zones(host, state, catalog)?;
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
        &self, host: &dyn crate::host::EffectsPrivateHost, state: &State, catalog: &Catalog, count: usize, selection: &Selection,
    ) -> Result<Option<Zone>, Error> {
        let zones = self.placement_zones(host, state, catalog)?;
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
    fn read_selection(
        &self, host: &dyn crate::host::EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
    ) -> Result<Vec<ObjectRef>, Error> {
        self.validate(host, state, catalog, entry)?;
        let offered = self.eligible(host, state, catalog, entry)?;
        let bounds = self.operand.bounds_with_max(offered.len(), self.resolved_max_count);
        let selected =
            replies::decode_selection_cards(selection, &offered, bounds.minimum, bounds.maximum)?;
        if let PrivateOperand::Library(LibrarySelection::TopOptionalSlotsToHandAndRest {
            slot_predicates,
            ..
        }) = &self.operand
            && !selected.is_empty()
        {
            let context = crate::host::MatchContext {
                controller: self.actor(),
                source: entry.object.source,
            };
            let mut candidate_slots = Vec::with_capacity(selected.len());
            for &reference in &selected {
                let Some(facts) =
                    host.current_characteristics(state, catalog, reference)?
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
                        host.layers_matches(&facts, predicate, context).then_some(idx)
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
            let context = crate::host::MatchContext {
                controller: self.actor(),
                source: entry.object.source,
            };
            let mut candidate_slots = Vec::with_capacity(selected.len());
            for &reference in &selected {
                let Some(facts) =
                    host.current_characteristics(state, catalog, reference)?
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
                            .any(|predicate| host.layers_matches(&facts, predicate, context))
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
        self.validate_collection(host, state, catalog, &selected)?;
        self.check_subjects(host, state, entry, &selected)?;
        Ok(selected)
    }
    fn checked_plan(
        &self, host: &dyn crate::host::EffectsPrivateHost, state: &State, catalog: &Catalog, selected: Vec<ObjectRef>,
    ) -> Result<AcceptedPrivateChoice, Error> {
        if matches!(&self.operand, PrivateOperand::Library(LibrarySelection::RevealTopCreatureToHandOtherwiseMayGraveyard)) {
            let [top] = self.domain.subjects() else {
                return Err(invalid_state("top creature choice requires one revealed card"));
            };
            let facts = host.current_characteristics(state, catalog, *top)?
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
            let facts = host.current_characteristics(state, catalog, movement.object)?
                .ok_or_else(|| invalid_state("conditional library result lacks characteristics"))?;
            let behind = matches!(rule, LibrarySearchRule::BasicPlainsTappedIfBehind)
                && host.opponent_has_more_lands(state, catalog, self.actor())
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
                let planned = np_card_program::artifacts::private_selection::plan_top_to_hand_and_rest(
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
                let cards = np_card_program::artifacts::private_selection::plan_discard_all(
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
                let cards = np_card_program::artifacts::private_selection::plan_put_to_library_top(
                    self.domain.subjects(), &selected, *count,
                )?;
                // The first selected card is nearest the bottom edge. Each
                // bottom insertion occurs at index zero, so propose it last.
                let placement = if *shuffle { Placement::LibraryTop } else { Placement::LibraryBottom };
                Ok(AcceptedPrivateChoice::Hand(cards.into_iter().rev()
                    .map(|object| chosen(object, placement, false)).collect()))
            }
            PrivateOperand::Hand(HandSelection::PutCardToLibraryTop { count }) => {
                let cards = np_card_program::artifacts::private_selection::plan_put_to_library_top(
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

fn shuffle_objects(host: &dyn crate::host::EffectsPrivateHost,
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
        let j = host
            .random_below(state, Some(stream), upper)
            .map_err(|error| effect_error(entry, error))?;
        let j = usize::try_from(j)
            .map_err(|_| invalid_state("library remainder shuffle index exceeds usize"))?;
        objects.swap(i, j);
    }
    Ok(())
}

pub fn insert_distinct_name(names: &mut BTreeSet<String>, name: &str) -> bool {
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
    use np_card_program::artifacts::{AbilityKind, ActivationResult};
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

pub struct AuthorizedPrivatePrompt {
    pub owner: SeatId,
    pub operand: PrivateOperand,
    pub ordered: bool,
    pub observed: Vec<ObjectRef>,
}


pub trait PrivateChoiceExt2: Sized {
    fn prompt(
        &self, host: &dyn crate::host::EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        viewer: SeatId,
    ) -> Result<AuthorizedPrivatePrompt, Error>;
    fn expose_look(&self, host: &dyn crate::host::EffectsPrivateHost, state: &mut State, entry: &StackEntry) -> Result<(), Error>;
    fn needs_choice(
        &self, host: &dyn crate::host::EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<bool, Error>;
    fn requires_prohibited_shuffle(&self) -> bool;
    fn commit_prohibited_shuffle(
        &self, host: &dyn crate::host::EffectsPrivateHost, state: &mut State, catalog: &Catalog, entry: &StackEntry,
    ) -> Result<crate::host::EffectProgress, Error>;
    fn has_nonempty_variable_window(&self) -> bool;
    fn uses_random_match(&self) -> bool;
    fn random_match_stream(&self) -> String;
    fn validate_random_match(
        &self, host: &dyn crate::host::EffectsPrivateHost, state: &State, catalog: &Catalog, entry: &StackEntry, selected: &[ObjectRef],
    ) -> Result<(), Error>;
    fn commit_empty_remainder(
        self,
        host: &dyn crate::host::EffectsPrivateHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<crate::host::EffectProgress, Error>;
    fn commit_reply(
        self, host: &dyn crate::host::EffectsPrivateHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        grant: np_rules_state_data::scheduler::NativeDecisionReceipt,
    ) -> Result<crate::host::EffectProgress, Error>;
    fn remainder_objects(&self, plan: &AcceptedPrivateChoice) -> Result<Vec<ObjectRef>, Error>;
    fn apply_remainder_order(&self, plan: &mut AcceptedPrivateChoice, order: &[ObjectRef]) -> Result<(), Error>;
    fn checked_zone_proposals(
        &self, host: &dyn crate::host::EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        plan: &AcceptedPrivateChoice,
    ) -> Result<(Vec<np_rules_state_data::events::ZoneProposal>, np_rules_state_data::events::ZoneOptions, Vec<ObjectRef>), Error>;
    fn complete_move(
        self,
        host: &dyn crate::host::EffectsPrivateHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selected: Vec<ObjectRef>,
        plan: AcceptedPrivateChoice,
        progress: crate::host::ZoneProgress,
        approval: Option<np_rules_state_data::scheduler::NativeDecisionReceipt>,
        search_placement: Option<np_rules_state_data::events::EventId>,
    ) -> Result<crate::host::EffectProgress, Error>;
}

impl PrivateChoiceExt2 for PrivateChoice {
    fn prompt(
        &self, host: &dyn crate::host::EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        viewer: SeatId,
    ) -> Result<AuthorizedPrivatePrompt, Error> {
        let observed = self.authorized_inspection(host, state, catalog, entry, viewer)?;
        Ok(AuthorizedPrivatePrompt {
            owner: self.domain.owner(),
            operand: self.operand.clone(),
            ordered: self
                .operand
                .bounds_with_max(
                    self.eligible(host, state, catalog, entry)?.len(),
                    self.resolved_max_count,
                )
                .ordered,
            observed,
        })
    }
    fn expose_look(&self, host: &dyn crate::host::EffectsPrivateHost, state: &mut State, entry: &StackEntry) -> Result<(), Error> {
        if matches!(&self.operand, PrivateOperand::Library(LibrarySelection::RevealTopCreatureToHandOtherwiseMayGraveyard)) {
            let revealed = host.reveal_public_library_top_caused(
                state, self.domain.owner(), crate::compat::cause(entry),
            ).map_err(|error| effect_error(entry, error))?;
            if revealed.as_ref().map(|receipt| receipt.object) != self.domain.subjects().first().copied() {
                return Err(invalid_state("revealed card differs from the inspected top"));
            }
            return Ok(());
        }
        if !is_library_search_operand(&self.operand)
            && let PrivateZoneScope::LibraryTop { requested } = self.domain.scope()
        {
            host
                .begin_scry_knowledge(state, self.actor(), requested, self.domain.subjects())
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
            host.publish_selected_library_reveal(
                state,
                self.domain.owner(),
                self.domain.subjects(),
                crate::compat::cause(entry),
            )
            .map_err(|error| effect_error(entry, error))?;
        }
        Ok(())
    }
    fn needs_choice(
        &self, host: &dyn crate::host::EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<bool, Error> {
        if is_library_search_operand(&self.operand) {
            return Ok(
                evaluate_search_decision(host, state, catalog, entry, self.actor())?
                    != crate::host::LibrarySearchDecision::Prohibited,
            );
        }
        if matches!(self.operand, PrivateOperand::Library(LibrarySelection::TopLandTappedOrBottom)) {
            return Ok(!self.domain.subjects().is_empty());
        }
        if self.uses_random_match() {
            return Ok(false);
        }
        let options = self.eligible(host, state, catalog, entry)?;
        Ok(!options.is_empty()
            || self.domain.scope() == PrivateZoneScope::Library
            || (self.orders_bottom() && !self.domain.subjects().is_empty()))
    }
    fn requires_prohibited_shuffle(&self) -> bool {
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
    fn commit_prohibited_shuffle(
        &self, host: &dyn crate::host::EffectsPrivateHost, state: &mut State, catalog: &Catalog, entry: &StackEntry,
    ) -> Result<crate::host::EffectProgress, Error> {
        self.validate(host, state, catalog, entry)?;
        if (!self.requires_prohibited_shuffle()
            && !host.source_sacrifice_search_payload(state, catalog, entry)?)
            || self.needs_choice(host, state, catalog, entry)?
            || !self.domain.subjects().is_empty()
        {
            return Err(invalid_state("shuffle-only search requires a prohibited search"));
        }
        let owner = self.domain.owner();
        let cause = crate::compat::cause(entry);
        host.shuffle_library_for_effect(state, owner, cause)
            .map_err(|error| effect_error(entry, error))?;
        host.publish_library_result(state, catalog, crate::host::CommittedLibraryAction {
            actor: self.actor(), library_owner: owner,
            kind: np_rules_state_data::events::LibraryActionKind::Search { searched: false, moved: 0, shuffled: true },
            cause,
        }).map_err(|error| effect_error(entry, error))?;
        Ok(crate::compat::completed(true))
    }
    fn has_nonempty_variable_window(&self) -> bool {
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
        &self, host: &dyn crate::host::EffectsPrivateHost, state: &State, catalog: &Catalog, entry: &StackEntry, selected: &[ObjectRef],
    ) -> Result<(), Error> {
        let offered = self.eligible(host, state, catalog, entry)?;
        let stream = self.random_match_stream();
        if offered.is_empty() {
            if selected.is_empty() && state.rng_position(Some(&stream)) == 0 {
                return Ok(());
            }
        } else {
            let (index, position) = host.first_random_draw_for_stream(state, &stream, offered.len() as u64)
                .map_err(|error| effect_error(entry, error))?;
            if selected == [offered[index as usize]] && state.rng_position(Some(&stream)) == position {
                return Ok(());
            }
        }
        Err(invalid_state("held random library selection differs from its authored draw"))
    }
    fn commit_empty_remainder(
        self,
        host: &dyn crate::host::EffectsPrivateHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<crate::host::EffectProgress, Error> {
        self.validate(host, state, catalog, entry)?;
        let offered = self.eligible(host, state, catalog, entry)?;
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
            let index = host.random_below(state, Some(&stream), offered.len() as u64)
                .map_err(|error| effect_error(entry, error))?;
            vec![offered[index as usize]]
        };
        let plan = self.checked_plan(host, state, catalog, selected.clone())?;
        let (proposals, options, revealed) = self.checked_zone_proposals(host, state, catalog, entry, &plan)?;
        host.publish_selected_library_reveal(
            state,
            self.domain.owner(),
            &revealed,
            crate::compat::cause(entry),
        )
        .map_err(|error| effect_error(entry, error))?;
        let progress = host.prepare_zone_with_options(state, catalog, proposals, options)
            .map_err(|error| effect_error(entry, error))?;
        self.complete_move(host, state, catalog, entry, selected, plan, progress, None, None)
    }
    fn commit_reply(
        self, host: &dyn crate::host::EffectsPrivateHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        grant: np_rules_state_data::scheduler::NativeDecisionReceipt,
    ) -> Result<crate::host::EffectProgress, Error> {
        if is_library_search_operand(&self.operand)
            && evaluate_search_decision(host, state, catalog, entry, self.actor())?
                == crate::host::LibrarySearchDecision::Prohibited
        {
            return Ok(crate::compat::completed(false));
        }
        let cards = Selection {
            choices: selection.choices.iter()
                .filter(|input| input.slot != "library_search_destination"
                    && self.remainder_order_slot_id() != Some(input.slot.as_str())
                    && input.slot != arrival_hand::ATTACK_AIM).cloned().collect(),
        };
        let selected = if matches!(self.operand, PrivateOperand::Library(LibrarySelection::TopLandTappedOrBottom)) {
            self.validate(host, state,catalog,entry)?;
            let [top] = self.domain.subjects() else { return Err(invalid_state("private land look lost its top")); };
            let [input] = selection.choices.as_slice() else { return Err(Error::new(ErrorCode::InvalidSelection,"choose one top-card destination")); };
            let [ChoiceValue::Option { id }] = input.values.as_slice() else {
                return Err(Error::new(ErrorCode::InvalidSelection,"choose a destination for the inspected top"));
            };
            let slot = self.slot(host, state,catalog,entry)?;
            if input.slot != slot.id || !slot.options.iter().any(|value| value == &input.values[0]) {
                return Err(Error::new(ErrorCode::InvalidSelection,"the inspected top cannot use that destination"));
            }
            match id.as_str() {
                "bottom" => {
                    host.finish_scry(state, self.actor(),1,self.domain.subjects(),&[],&[*top])
                        .map_err(|error| effect_error(entry,error))?;
                    return Ok(crate::compat::completed(true));
                }
                "keep" => return Ok(crate::compat::completed(false)),
                "battlefield_tapped" => vec![*top],
                _ => return Err(invalid_state("private land choice has an unknown destination")),
            }
        } else {
            self.read_selection(host, state, catalog, entry, &cards)?
        };
        let mut attack_slots=selection.choices.iter().filter(|input| input.slot==arrival_hand::ATTACK_AIM);
        let attack=attack_slots.next();
        if attack_slots.next().is_some() { return Err(Error::new(ErrorCode::InvalidSelection,"duplicate attack aim")); }
        if matches!(self.operand, PrivateOperand::Hand(HandSelection::PutAttacking { .. })) {
            arrival_hand::capture_aim(host, state,catalog,entry,&selected,attack)?;
            if selected.is_empty() {return Ok(crate::compat::completed(false));}
        } else if attack.is_some() {return Err(Error::new(ErrorCode::InvalidSelection,"unexpected entry aim"));}
        let search_destination = self.search_destination(host, state, catalog, selected.len(), selection)?;
        if selected.is_empty() && matches!(&self.operand,PrivateOperand::Hand(HandSelection::ShuffleSelectedThenDraw)) {
            host.shuffle_library_for_effect(state,self.actor(),crate::compat::cause(entry))
                .map_err(|error|effect_error(entry,error))?;
            return Ok(crate::compat::completed(true));
        }
        if selected.is_empty()
            && matches!(&self.operand, PrivateOperand::Library(LibrarySelection::RevealTopCreatureToHandOtherwiseMayGraveyard))
            && !self.eligible(host, state, catalog, entry)?.is_empty()
        {
            // The noncreature was publicly revealed already. Declining keeps it
            // as the same top object and creates no zone or ordering event.
            return Ok(crate::compat::completed(false));
        }
        if selected.is_empty()
            && let PrivateOperand::Hand(HandSelection::BottomThenDraw { draw_offset, .. }) = self.operand
        {
            return host.draws_start(state, catalog, entry, self.actor(), u32::from(draw_offset));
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
            let cause = crate::compat::cause(entry);
            if *reveal {
                // The chosen order remains private. Publish the set in stable
                // object order before the shuffle, not the submitted draw order.
                let mut visible = selected.clone();
                visible.sort_unstable();
                host.publish_selected_library_reveal(state, owner, &visible, cause)
                    .map_err(|error| effect_error(entry, error))?;
            }
            host.shuffle_library_below_selection(state, owner, cause, &selected)
                .map_err(|error| effect_error(entry, error))?;
            host.publish_library_result(state, catalog, crate::host::CommittedLibraryAction {
                actor: self.actor(),
                library_owner: owner,
                kind: np_rules_state_data::events::LibraryActionKind::Search {
                    searched: true,
                    moved: u32::try_from(selected.len())
                        .map_err(|_| invalid_state("ordered search exceeds its checked bound"))?,
                    shuffled: true,
                },
                cause,
            }).map_err(|error| effect_error(entry, error))?;
            return Ok(crate::compat::completed(true));
        }
        if selected.is_empty() && matches!(self.operand, PrivateOperand::Library(LibrarySelection::TopLandTapped | LibrarySelection::TopLand)) {
            // The look has been recorded. Declining leaves the same incarnation on top.
            return Ok(crate::compat::completed(false));
        }
        if selected.is_empty()
            && matches!(&self.operand, PrivateOperand::Hand(hand)
                if hand.is_collection() || matches!(hand, HandSelection::PutFilteredCards { .. }))
        {
            return Ok(crate::compat::completed(false));
        }
        let mut plan = self.checked_plan(host, state, catalog, selected.clone())?;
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
            host
                .finish_scry(state, self.actor(), requested, self.domain.subjects(), &order, &[])
                .map_err(|error| effect_error(entry, error))?;
            return Ok(crate::compat::completed(true));
        }
        let shuffle_before_placement = matches!(
            &self.operand,
            PrivateOperand::Library(LibrarySelection::SearchLibrary { destination, .. })
                if destination.shuffles_before_placement()
        );
        if shuffle_before_placement {
            if catalog.schema_version() >= 5 {
                host.shuffle_library_for_effect(state, self.domain.owner(), crate::compat::cause(entry))
                    .map_err(|error| effect_error(entry, error))?;
            } else {
                host
                    .shuffle_library(state, self.domain.owner())
                    .map_err(|error| effect_error(entry, error))?;
            }
        }
        let (proposals, options, mut revealed) = self.checked_zone_proposals(host, state, catalog, entry, &plan)?;
        if matches!(self.operand, PrivateOperand::VariableSelection {
            selected_destination: VariableSelectedDestination::LibraryTop,
            selected_reveal: true, public_reveal: false, ..
        }) {
            // A selected card kept on top has no zone proposal of its own.
            revealed.extend_from_slice(&selected);
        }
        host.publish_selected_library_reveal(
            state,
            self.domain.owner(),
            &revealed,
            crate::compat::cause(entry),
        )
        .map_err(|error| effect_error(entry, error))?;
        let progress = host.prepare_zone_with_options(state, catalog, proposals, options)
            .map_err(|error| effect_error(entry, error))?;
        let approval = if self.orders_bottom() || search_destination.is_some()
            || matches!(progress, crate::host::ZoneProgress::Awaiting(_))
        {
            Some(host.receipt_seal_effect_objects(grant, state, entry, &self.path, &accepted_objects)?)
        } else {
            None
        };
        let search_placement = if let Some(destination) = search_destination {
            let approval = approval.as_ref().ok_or_else(|| invalid_state("search placement lacks its selected card reply"))?;
            let cause = host.receipt_committed_effect_objects_event(&approval, state, entry, &self.path, &selected)?;
            Some(host.emit_caused(state, cause, np_rules_state_data::events::EventKind::Scheduler(
                np_rules_state_data::scheduler::SchedulerEvent::LibrarySearchPlacementAccepted {
                    object: selected[0], destination,
                },
            ))?)
        } else {
            None
        };
        self.complete_move(host, state, catalog, entry, selected, plan, progress, approval, search_placement)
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
        &self, host: &dyn crate::host::EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        plan: &AcceptedPrivateChoice,
    ) -> Result<(Vec<np_rules_state_data::events::ZoneProposal>, np_rules_state_data::events::ZoneOptions, Vec<ObjectRef>), Error> {
        let (proposals, mut options, revealed) =
            plan.zone_proposals(host, state, entry, self.domain.owner(), self.actor())?;
        if matches!(self.operand,PrivateOperand::Hand(HandSelection::PutAttacking { .. }))
            && let [proposal]=proposals.as_slice()
        {
            options.attacking_hand_entry=arrival_hand::checked_aim(host, state,catalog,entry,proposal.object)?;
        }
        if matches!(self.search_rule(), Some(LibrarySearchRule::PaidCreatureNextManaValueWithCounter)) {
            options.entry_counters.extend(proposals.iter().map(|proposal| np_rules_state_data::events::ConditionalEntryCounter {
                object: proposal.object,
                kind: np_card_program::artifacts::CounterKind::PlusOnePlusOne,
                count: 1,
                required_type: None, required_subtype: None,
            }));
        }
        if let PrivateOperand::VariableSelection {
            selection_policy: VariableSelectionPolicy::UpToMatchingWithEntryCounters { mana_value_max, count }, ..
        } = self.operand
        {
            for proposal in &proposals {
                let facts = host.current_characteristics(state, catalog, proposal.object)?
                    .ok_or_else(|| invalid_state("selected library entry lacks its prior characteristics"))?;
                if facts.mana_value.is_some_and(|value| value <= u32::from(mana_value_max)) {
                    options.entry_counters.push(np_rules_state_data::events::ConditionalEntryCounter {
                        object: proposal.object,
                        kind: np_card_program::artifacts::CounterKind::PlusOnePlusOne,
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
        host: &dyn crate::host::EffectsPrivateHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selected: Vec<ObjectRef>,
        plan: AcceptedPrivateChoice,
        progress: crate::host::ZoneProgress,
        approval: Option<np_rules_state_data::scheduler::NativeDecisionReceipt>,
        search_placement: Option<np_rules_state_data::events::EventId>,
    ) -> Result<crate::host::EffectProgress, Error> {
        use crate::host::ZoneProgress;
        let draft = match progress {
            ZoneProgress::Complete(draft) => draft,
            ZoneProgress::Awaiting(continuation) => {
                let resolved_approval = match approval {
                    Some(receipt) => Some(receipt),
                    None if self.uses_random_match() => {
                        self.validate_random_match(host, state, catalog, entry, &selected)?;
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
                return Ok(crate::compat::pending_effect(
                    host,
                    entry,
                    np_rules_state_data::effects::PendingInstruction::PrivateMove {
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
                    host
                        .prepare_library_parcel(state, &self.domain, &removals, &[], put_bottom)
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
                    shuffle_objects(host, state, entry, &stream, &mut bottom)?;
                }
                if !keep_top.is_empty() || !bottom.is_empty() {
                    Some(
                        host
                            .prepare_library_parcel(state, &self.domain, &removals, keep_top, &bottom)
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
            let (_, land) = Self::collection_types(host, state, catalog, *object)?;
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
                .map(|&object| (object, crate::host::DepartureDemand::default()))
                .collect()
        } else {
            std::collections::BTreeMap::new()
        };
        let arrivals = host.commit_zone_change_with_demands(state, catalog, draft, demands)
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
                let proof = host.publish_face_up_exile_with_duration(
                    state,
                    self.actor(),
                    &exiled,
                    crate::compat::cause(entry),
                    np_rules_state_data::state::PermittedPlayPrice::WithoutBaseManaCostOnly,
                    np_rules_state_data::state::PlayPermissionDuration::ThisTurn,
                )
                .map_err(|error| effect_error(entry, error))?;
                if !proof.arrivals.is_empty() {
                    host
                        .bank_play_permissions(state, &proof)
                        .map_err(|error| effect_error(entry, error))?;
                }
            }
        }
        if let PrivateOperand::Hand(HandSelection::PutLandWithSubtypeLife { subtype, amount }) = &self.operand {
            arrival_hand::apply_put_land_life(host, state, catalog, entry, self.actor(), subtype, *amount, &arrivals)?;
        }
        if self.remainder_order_slot_id() == Some(replies::LIBRARY_GRAVEYARD_ORDER)
            && let Operation::Library { instruction: LibraryInstruction::RevealedLegendaryWindowWithGraveyardTreasure {
                treasure_token, ..
            }} = host.operation_at(catalog, entry, &self.path)?
            && let AcceptedPrivateChoice::SelectTopAndRest { put_graveyard, .. } = &plan
        {
            let count = arrivals.iter().filter(|arrival| arrival.departure.origin == Zone::Library
                && arrival.destination == Zone::Graveyard
                && put_graveyard.iter().any(|expected| expected.object == arrival.previous)).count();
            if count != 0 {
                host.tokens_create_predefined_ability_tokens(state, catalog, entry, treasure_token, None,
                    u32::try_from(count).map_err(|_| invalid_state("graveyard reward count overflow"))?)?;
            }
        }
        if let Some(parcel) = parcel {
            let actual = arrivals
                .iter()
                .map(|arrival| arrival.object)
                .collect::<Vec<_>>();
            host
                .finish_library_parcel(state, parcel, &actual)
                .map_err(|error| effect_error(entry, error))?;
        }
        if matches!(&self.operand, PrivateOperand::VariableSelection { .. })
            && matches!(host.operation_at(catalog, entry, &self.path)?,
                Operation::Library { instruction: LibraryInstruction::LookCreatureToHandOrDraw })
        {
            let AcceptedPrivateChoice::SelectTopAndRest { put_bottom, .. } = &plan else {
                return Err(invalid_state("creature window lost its bottom plan"));
            };
            let into_hand = arrivals.iter().any(|arrival|
                arrival.destination == Zone::Hand && selected.contains(&arrival.previous));
            return host.library_finish_creature_window(
                state,catalog,entry,self.domain.subjects().len(),put_bottom.len(),into_hand,
            );
        }
        if matches!(self.operand, PrivateOperand::Hand(HandSelection::PutCardBack { shuffle:true, .. })) {
            host.shuffle_library_for_effect(state, owner, crate::compat::cause(entry))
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
                host
                    .begin_scry_knowledge(state, owner, placed.len(), &placed)
                    .map_err(|error| effect_error(entry, error))?;
            }
        }
        if matches!(self.search_rule(), Some(LibrarySearchRule::PermanentSubtypeToGraveyardThenSourceCopies { .. }))
            && let [arrival] = arrivals.as_slice()
            && selected.as_slice() == [arrival.previous]
            && arrival.departure.origin == Zone::Library && arrival.destination == Zone::Graveyard
            && let Some(source) = host.bindings_live_battlefield_source(state, entry)
        {
            let values = host.copy_values_from_object(state, catalog, arrival.object)?
                .ok_or_else(|| invalid_state("searched copy lost its committed model"))?;
            host.add_copy_values_for_duration(
                state, catalog, &[source], values, np_card_program::layer_spec::Duration::UntilEndOfTurn,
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
                host.publish_library_result(
                    state,
                    catalog,
                    crate::host::CommittedLibraryAction {
                        actor: self.actor(),
                        library_owner: owner,
                        kind: np_rules_state_data::events::LibraryActionKind::Search {
                            searched: true,
                            moved: u32::try_from(arrivals.len()).map_err(|_| {
                                invalid_state("search result exceeds its checked bound")
                            })?,
                            shuffled: !defer_shuffle,
                        },
                        cause: crate::compat::cause(entry),
                    },
                )
                .map_err(|error| effect_error(entry, error))?;
            } else {
                host.library_finish_search(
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
            && host.count_controlled_type(state, catalog, self.actor(), CardType::Land)? >= 4
            && let [arrival] = arrivals.as_slice()
            && arrival.destination == Zone::Battlefield
        {
            host.commit_ordinary_tap(state, catalog, arrival.object, false, np_rules_state_data::events::tap::CommittedTapCause::Effect)
                .map_err(|error| effect_error(entry, error))?;
        }
        if is_discard {
            host.publish_effect_discard(
                state,
                catalog,
                self.actor(),
                owner,
                &arrivals,
                crate::compat::cause(entry),
            )
            .map_err(|error| effect_error(entry, error))?;
        }
        if matches!(self.operand, PrivateOperand::Hand(HandSelection::ShuffleSelectedThenDraw)) {
            let count = arrivals.iter().filter(|arrival| arrival.destination == Zone::Library).count();
            let count = u32::try_from(count).map_err(|_|invalid_state("hand refill count overflow"))?;
            host.shuffle_library_for_effect(state,owner,crate::compat::cause(entry))
                .map_err(|error|effect_error(entry,error))?;
            return host.draws_start(state,catalog,entry,owner,count);
        }
        if let PrivateOperand::Hand(HandSelection::BottomThenDraw { draw_offset, .. }) = self.operand {
            let moved = arrivals.iter().filter(|arrival| arrival.destination == Zone::Library).count();
            let moved = u32::try_from(moved).map_err(|_| invalid_state("hand redraw movement overflow"))?;
            let draws = moved.checked_add(u32::from(draw_offset))
                .ok_or_else(|| invalid_state("hand redraw amount overflow"))?;
            return host.draws_start(state, catalog, entry, owner, draws);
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
            let defined = (np_rules_state_data::state::zone_is_public(card.zone) && !card.face_down)
                || state.players().iter().filter(|p| p.in_game).all(|p| card.revealed_to.contains(&p.id));
            if nonland && defined {
                host.tokens_create(state,catalog,entry,&token,owner,1,false)?;
            }
        }
        Ok(crate::compat::completed(true))
    }
}

impl AcceptedPrivateChoice {
    fn zone_proposals(
        &self, host: &dyn crate::host::EffectsPrivateHost,
        state: &State,
        entry: &StackEntry,
        owner: SeatId,
        actor: SeatId,
    ) -> Result<
        (
            Vec<np_rules_state_data::events::ZoneProposal>,
            np_rules_state_data::events::ZoneOptions,
            Vec<ObjectRef>,
        ),
        Error,
    > {
        use np_rules_state_data::events::{ZoneOptions, ZoneProposal};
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
            cause: crate::compat::cause(entry),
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
                    .with_discard_actor(actor);
            }
            proposals.push(proposal);
            if selection.placement == Placement::BattlefieldWithLandCounters {
                if entry.object.controller != actor || owner != actor
                    || entry.object.kind != np_rules_state_data::scheduler::StackKind::ActivatedAbility
                    || options.distinct_land_entry.replace(selection.object).is_some()
                {
                    return Err(invalid_state("distinct-land counters need one controller-owned hand entry"));
                }
            }
            if selection.placement == Placement::BattlefieldTapped {
                options.enters_tapped.push(selection.object);
            }
            if selection.placement == Placement::LibraryBottom {
                options.library_positions.push(np_rules_state_data::events::LibraryPlacement {
                    object: selection.object, position: np_rules_state_data::state::LibraryPosition::Bottom,
                });
            }
            if selection.placement == Placement::LibraryThird {
                options
                    .library_positions
                    .push(np_rules_state_data::events::LibraryPlacement {
                        object: selection.object,
                        position: np_rules_state_data::state::LibraryPosition::FromTop(3),
                    });
            }
            if selection.reveal {
                revealed.push(selection.object);
            }
        }
        Ok((proposals, options, revealed))
    }
}

pub trait PrivateMoveExt: Sized {
    fn restored_plan(&self, host: &dyn crate::host::EffectsPrivateHost, state: &State, catalog: &Catalog, entry: &StackEntry)
        -> Result<AcceptedPrivateChoice, Error>;
    fn path(&self) -> &InstructionPath;
    fn choice(&self) -> &np_rules_state_data::events::ZoneChoice;
    fn validate(
        &self, host: &dyn crate::host::EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error>;
    fn resume(
        self,
        host: &dyn crate::host::EffectsPrivateHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selected: np_rules_state_data::events::ZoneSelection,
    ) -> Result<crate::host::EffectProgress, Error>;
}

impl PrivateMoveExt for PrivateMove {
    fn restored_plan(&self, host: &dyn crate::host::EffectsPrivateHost, state: &State, catalog: &Catalog, entry: &StackEntry)
        -> Result<AcceptedPrivateChoice, Error>
    {
        use np_rules_state_data::events::{self, EventKind};
        use np_rules_state_data::scheduler::SchedulerEvent;
        let mut plan = self.request.checked_plan(host, state, catalog, self.selected.clone())?;
        if self.request.orders_bottom() {
            self.request.apply_remainder_order(&mut plan, &self.bottom_order)?;
        } else if !self.bottom_order.is_empty() {
            return Err(invalid_state("saved movement carries an unauthored library order"));
        }
        let zones = self.request.placement_zones(host, state, catalog)?;
        if zones.is_empty() || self.selected.is_empty() {
            if self.search_placement.is_some() {
                return Err(invalid_state("saved search placement is outside its offer"));
            }
            return Ok(plan);
        }
        let approval = self.approval.as_ref().ok_or_else(|| invalid_state("saved search lacks its selected card"))?;
        let cause = host.receipt_committed_effect_objects_event(&approval, state, entry, self.request.path(), &self.selected)?;
        let event = self.search_placement.and_then(|id| crate::compat::event_at(state, id))
            .ok_or_else(|| invalid_state("saved search lost its accepted destination"))?;
        let EventKind::Scheduler(SchedulerEvent::LibrarySearchPlacementAccepted { object, destination }) =
            &event.kind else { return Err(invalid_state("saved search has the wrong placement receipt")); };
        if event.cause != Some(cause) || cause >= event.id
            || !host.event_time(state, cause)
                .is_some_and(|time| host.event_time(state, event.id) == Some(time))
            || self.selected.as_slice() != [*object] || !zones.contains(destination)
            || crate::compat::events_after(state, cause).iter().filter(|row| row.cause == Some(cause)
                && matches!(row.kind, EventKind::Scheduler(SchedulerEvent::LibrarySearchPlacementAccepted { .. })))
                .count() != 1
        {
            return Err(invalid_state("saved search changed its authorized placement"));
        }
        PrivateChoice::apply_search_destination(&mut plan, *destination)?;
        Ok(plan)
    }
    fn path(&self) -> &InstructionPath {
        self.request.path()
    }
    fn choice(&self) -> &np_rules_state_data::events::ZoneChoice {
        self.continuation.choice()
    }
    fn validate(
        &self, host: &dyn crate::host::EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        self.request.validate(host, state, catalog, entry)?;
        match &self.approval {
            None if self.request.uses_random_match() =>
                self.request.validate_random_match(host, state, catalog, entry, &self.selected)?,
            Some(_) if self.request.uses_random_match() =>
                return Err(invalid_state("random library selection cannot carry a player approval")),
            Some(approval) => {
                let mut accepted = self.selected.clone();
                accepted.extend_from_slice(&self.bottom_order);
                host.receipt_validate_effect_objects(&approval, state, entry, self.request.path(), &accepted)?;
            }
            None if self.selected.is_empty() && !self.request.orders_bottom()
                && self.request.has_nonempty_variable_window()
                && self.request.eligible(host, state, catalog, entry)?.is_empty() => {}
            None => {
                return Err(invalid_state(
                    "held private movement has no consumed private selection",
                ));
            }
        }
        let offered = self.request.eligible(host, state, catalog, entry)?;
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
        self.request.check_subjects(host, state, entry, &self.selected)?;
        self.request.validate_collection(host, state, catalog, &self.selected)?;
        let plan = self.restored_plan(host, state, catalog, entry)?;
        let (proposals, options, _) = self.request.checked_zone_proposals(host, state, catalog, entry, &plan)?;
        if proposals != self.continuation.proposals() || &options != self.continuation.options() {
            return Err(invalid_state(
                "held private movement changed its checked proposals or entry mode",
            ));
        }
        host.validate_zone_continuation(state, catalog, &self.continuation)
            .map_err(|error| effect_error(entry, error))
    }
    fn resume(
        self,
        host: &dyn crate::host::EffectsPrivateHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selected: np_rules_state_data::events::ZoneSelection,
    ) -> Result<crate::host::EffectProgress, Error> {
        let plan = self.restored_plan(host, state, catalog, entry)?;
        let progress = host.resume_zone_change(state, catalog, self.continuation, selected)
            .map_err(|error| effect_error(entry, error))?;
        self.request.complete_move(
host,             state,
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

pub fn hand_redraw_player(
    state: &State, entry: &StackEntry, event_player: bool,
) -> Result<Option<SeatId>, Error> {

    let seat = if event_player {
        let np_rules_state_data::events::TriggerContext::ActualStep { event, .. } = entry.trigger_context else {
            return Err(invalid_state("hand redraw needs its draw-step occurrence"));
        };
        if !entry.trigger_occurrence.is_some_and(|receipt| receipt.cause == event) {
            return Err(invalid_state("hand redraw lost its exact draw-step receipt"));
        }
        match crate::compat::event_at(state, event).map(|row| &row.kind) {
            Some(np_rules_state_data::events::EventKind::Scheduler(np_rules_state_data::scheduler::SchedulerEvent::StepBegan {
                active, step: np_rules_state_data::scheduler::Step::Draw,
            })) => *active,
            _ => return Err(invalid_state("hand redraw occurrence is not a draw step")),
        }
    } else {
        entry.object.controller
    };
    Ok(state.player(seat)?.in_game.then_some(seat))
}

fn private_operation_at<'a>(host: &dyn crate::host::EffectsPrivateHost,
    state: &State,
    catalog: &'a Catalog,
    entry: &'a StackEntry,
    instruction: &InstructionPath,
) -> Result<&'a Operation, Error> {
    if !entry.reflexive_body.is_empty()
        && host.source_sacrifice_search_payload(state, catalog, entry)?
    {
        return host.reflexive_operation_at(entry, instruction);
    }
    host.operation_at(catalog, entry, instruction)
}

fn private_actor(host: &dyn crate::host::EffectsPrivateHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    path: &InstructionPath,
) -> Result<Option<SeatId>, Error> {
    match private_operation_at(host, state, catalog, entry, path)? {
        Operation::SelectFromHand { instruction: HandSelection::BottomThenDraw { event_player, .. } } =>
            return hand_redraw_player(state, entry, *event_player),
        Operation::Library {
            instruction: LibraryInstruction::SearchTargetControllerBasic { slot, .. }
                | LibraryInstruction::SearchTargetControllerLandWithBasicType { slot },
        } => {
            return host.batch_bound_player(
                state,
                catalog,
                entry,
                &np_card_program::artifacts::RecipientRef::TargetController { slot: *slot },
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
            return host.batch_bound_player(
                state,
                catalog,
                entry,
                &np_card_program::artifacts::RecipientRef::AnnouncedTarget { slot: *slot },
            );
        }
        _ => {}
    }
    Ok(Some(entry.object.controller))
}


pub struct AuthorizedApnapPrompt {
    pub owner: SeatId,
    pub zone: ApnapZone,
    pub action: ApnapAction,
    pub hidden: bool,
    pub count: u16,
    pub observed: Vec<ObjectRef>,
}

pub enum ApnapStep {
    Draw(Box<crate::host::EffectProgress>),
    Complete(bool),
    AwaitingSeat(ApnapChoice),
    AwaitingMove(ApnapMove),
}

fn apnap_choice_actor(host: &dyn crate::host::EffectsPrivateHost,entry: &StackEntry, action: ApnapAction, seat: SeatId) -> Result<SeatId, Error> {
    match action {
        ApnapAction::KeepByType { chooser, .. } => keep_permanent_types::chooser(host, entry, seat, chooser),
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

fn ordered_apnap_seats(host: &dyn crate::host::EffectsPrivateHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    selection: &ApnapSelection,
) -> Result<Vec<SeatId>, Error> {
    let apnap = host.apnap_order(state);
    if selection.action == ApnapAction::SacrificeLandLeaders {
        let mut ranked = Vec::new();
        for &seat in &apnap {
            let lands = apnap_eligible_for(host, state, catalog, entry, selection, seat)?;
            ranked.push((seat, i64::try_from(lands.len())
                .map_err(|_| invalid_state("land count exceeds i64"))?));
        }
        return Ok(greatest_candidates(ranked));
    }
    if selection.is_announced_x_damage_target_discard() {
        use np_rules_state_data::wire::Target;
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
            Target::Object { object } => host.bindings_bound_object_controller(state, entry, object)?,
            Target::Stack { .. } => return Err(invalid_state("damage discard cannot bind a stack target")),
        };
        return Ok(apnap.into_iter().filter(|seat| Some(*seat) == player).collect());
    }
    let bound: BTreeSet<SeatId> = match selection.players {
        // The original attack declaration also identifies the defending
        // player when this occurrence is a validated blocking pair.
        np_card_program::artifacts::RecipientRef::DeclaredAttack => {
            host.bindings_defending_player_for_trigger(state, entry)?
                .into_iter()
                .collect()
        }
        _ => host.batch_bind_players(state, catalog, entry, &selection.players, "APNAP selection requires player recipients")?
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

fn validate_kept_power(host: &dyn crate::host::EffectsPrivateHost,
    state: &State, catalog: &Catalog, seat: SeatId, action: ApnapAction, kept: &[ObjectRef],
) -> Result<(), Error> {
    let ApnapAction::KeepCreaturesByPower { limit } = action else { return Ok(()); };
    let mut total = 0i64;
    let mut seen = BTreeSet::new();
    for &reference in kept {
        let facts = host.current_characteristics(state, catalog, reference)?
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

fn apnap_eligible_for(host: &dyn crate::host::EffectsPrivateHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    selection: &ApnapSelection,
    seat: SeatId,
) -> Result<Vec<ObjectRef>, Error> {
    if selection.action == ApnapAction::ReturnSharedEntryType {
        return shared_entry_return::eligible(host, state, catalog, entry, seat);
    }
    if matches!(selection.action,ApnapAction::SacrificeUnlessPay {..}) {
        // The affected player sacrifices a permanent they control, including
        // stolen and face-down permanents, without exposing hidden characteristics.
        return Ok(state.battlefield()
            .filter(|card| !card.phased_out && card.controller == seat)
            .map(|card| card.reference()).collect());
    }
    let zone = selection.zone.as_zone();
    let context = crate::host::MatchContext {
        controller: seat,
        source: entry.object.source,
    };
    if matches!(selection.action, ApnapAction::KeepCreaturesByPower { .. }) {
        let mut eligible = Vec::new();
        for card in state.battlefield().filter(|c| !c.phased_out) {
            if host.current_characteristics(state, catalog, card.reference())?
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
        use np_card_program::artifacts::quantity::{TurnMetric, ZoneScope};
        if matches!(selection.action, ApnapAction::SacrificeGreatestPower { lost_life_only: true })
            && !host.amounts_read_turn_history(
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
            let Some(facts) = host.current_characteristics(state, catalog, reference)?
            else {
                continue;
            };
            if facts.controller != seat || !host.layers_matches(&facts, &selection.predicate, context) {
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
            if host.current_characteristics(state, catalog, reference)?
                .is_some_and(|facts| facts.controller == seat
                    && host.layers_matches(&facts, &selection.predicate, context))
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
            if host.current_characteristics(state, catalog, object)?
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
        let Some(facts) = host.current_characteristics(state, catalog, reference)?
        else {
            continue;
        };
        if host.layers_matches(&facts, &selection.predicate, context) {
            eligible.push(reference);
        }
    }
    Ok(eligible)
}

fn apnap_alternative_discard_sets(host: &dyn crate::host::EffectsPrivateHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    selection: &ApnapSelection,
    alt: &AlternativeDiscardSpec,
    seat: SeatId,
) -> Result<(Vec<ObjectRef>, Vec<ObjectRef>, usize), Error> {
    let zone = selection.zone.as_zone();
    let context = crate::host::MatchContext {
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
        let Some(facts) = host.current_characteristics(state, catalog, reference)?
        else {
            continue;
        };
        if !host.layers_matches_with_state(
            state,
            catalog,
            card.reference(),
            &facts,
            &selection.predicate,
            context,
        ) {
            continue;
        }
        eligible.push(reference);
        if alt.qualifying_queries.iter().any(|pred| {
            host.layers_matches_with_state(state, catalog, card.reference(), &facts, pred, context)
        }) {
            qualifying.push(reference);
        }
    }
    let fallback_count = eligible.len().min(usize::from(alt.fallback_count));
    Ok((eligible, qualifying, fallback_count))
}

fn resolve_apnap_count(host: &dyn crate::host::EffectsPrivateHost,
    state: &State,
    catalog: &Catalog,
    entry: &StackEntry,
    selection: &ApnapSelection,
) -> Result<usize, Error> {
    match &selection.count_expr {
        Some(expr) => {
            let value = if selection.action == ApnapAction::SacrificeForSourceCounters {
                host.amounts_magnitude_with_source_counter_lki(state, catalog, entry, expr)?
            } else {
                host.amounts_magnitude(state, catalog, entry, expr)?
            };
            usize::try_from(value)
                .map_err(|_| invalid_state("APNAP dynamic count exceeds usize range"))
        }
        None => Ok(usize::from(selection.count)),
    }
}

fn resolve_apnap_count_for(host: &dyn crate::host::EffectsPrivateHost,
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
        Some(expr) if host.amounts_contains_fraction_of_subject(expr) => {
            let subject = i32::try_from(eligible_len)
                .map_err(|_| invalid_state("APNAP eligible count exceeds signed i32 range"))?;
            let value =
                host.amounts_magnitude_with_subject(state, catalog, entry, expr, subject)?;
            usize::try_from(value)
                .map_err(|_| invalid_state("APNAP dynamic count exceeds usize range"))
        }
        _ => resolve_apnap_count(host, state, catalog, entry, selection),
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

fn apply_declined_payments(host: &dyn crate::host::EffectsPrivateHost,
    state: &mut State,
    catalog: &Catalog,
    entry: &StackEntry,
    action: ApnapAction,
    seats: impl Iterator<Item = SeatId>,
) -> Result<bool, Error> {
    let Some(amount) = declined_payment(action) else { return Ok(false) };
    let losses: Vec<_> = seats.map(|seat| (seat, amount)).collect();
    if losses.is_empty() { return Ok(false); }
    let source = host.bindings_source_facts(state, catalog, entry)?;
    host.apply_life_batch(state, catalog, crate::host::LifeBatch {
        source, losses, gain: crate::host::LifeGainPlan::None, cause: crate::compat::cause(entry),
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

pub trait ApnapChoiceExt: Sized {
    fn begin_with_payments(host: &dyn crate::host::EffectsPrivateHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: InstructionPath,
    ) -> Result<ApnapStep, Error>;
    fn mana_request(&self) -> Option<&np_rules_state_data::actions::ResolutionManaRequest>;
    fn payment_request(host: &dyn crate::host::EffectsPrivateHost, entry:&StackEntry, seat:SeatId, generic:u16)
        -> Result<np_rules_state_data::actions::ResolutionManaRequest, Error>;
    fn has_paid(&self, host: &dyn crate::host::EffectsPrivateHost, state:&State, seat:SeatId, generic:u16) -> Result<bool,Error>;
    fn begin(host: &dyn crate::host::EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: InstructionPath,
    ) -> Result<ApnapStep, Error>;
    fn actor(&self) -> SeatId;
    fn path(&self) -> &InstructionPath;
    fn validate_anchor(
        &self, host: &dyn crate::host::EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error>;
    fn validate_common(&self, host: &dyn crate::host::EffectsPrivateHost, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error>;
    fn validate(
        &self, host: &dyn crate::host::EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error>;
    fn prompt(
        &self, host: &dyn crate::host::EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
        viewer: SeatId,
    ) -> Result<AuthorizedApnapPrompt, Error>;
    fn slots(
        &self, host: &dyn crate::host::EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Vec<ChoiceSlot>, Error>;
    fn slot(
        &self, host: &dyn crate::host::EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error>;
    fn commit_reply(
        self, host: &dyn crate::host::EffectsPrivateHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        grant: np_rules_state_data::scheduler::NativeDecisionReceipt,
    ) -> Result<ApnapStep, Error>;
    fn first_land_sacrificer(&self) -> Option<(SeatId, ObjectRef)>;
    fn source_top_proposal(host: &dyn crate::host::EffectsPrivateHost,
        state: &State,
        entry: &StackEntry,
    ) -> Result<Option<(np_rules_state_data::events::ZoneProposal, np_rules_state_data::events::ZoneOptions)>, Error>;
    fn finish_source_top(
        self, host: &dyn crate::host::EffectsPrivateHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        receipt: np_rules_state_data::events::EventId,
        progress: crate::host::ZoneProgress,
    ) -> Result<ApnapStep, Error>;
    fn build_commit_batch(
        &self, host: &dyn crate::host::EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<
        (
            Vec<np_rules_state_data::events::ZoneProposal>,
            Vec<SeatId>,
            np_rules_state_data::events::ZoneOptions,
            std::collections::BTreeMap<ObjectRef, crate::host::DepartureDemand>,
        ),
        Error,
    >;
    fn finish_commit(
        self, host: &dyn crate::host::EffectsPrivateHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        resumed: Option<crate::host::ZoneProgress>,
    ) -> Result<ApnapStep, Error>;
}

impl ApnapChoiceExt for ApnapChoice {
    fn begin_with_payments(host: &dyn crate::host::EffectsPrivateHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        path: InstructionPath,
    ) -> Result<ApnapStep, Error> {
        let progress = Self::begin(host, state, catalog, entry, path.clone())?;
        if matches!(progress, ApnapStep::Complete(false))
            && let Operation::ChooseCardsApnap { selection } = host.operation_at(catalog, entry, &path)?
            && matches!(selection.action, ApnapAction::KeepByType { .. })
        {
            let order = ordered_apnap_seats(host, state, catalog, entry, &selection)?;
            let Some(&active) = order.last() else { return Ok(progress) };
            let chosen = order.iter().map(|&seat| ApnapSeatChoice { seat, selected: vec![] }).collect();
            let cursor = order.len();
            return Self {
                mana: None, stack: entry.id, path, selection: selection.clone(),
                order, cursor, active, chosen,
            }.finish_commit(host, state, catalog, entry, None);
        }
        if matches!(progress, ApnapStep::Complete(false))
            && let Operation::ChooseCardsApnap { selection } = host.operation_at(catalog, entry, &path)?
            && declined_payment(selection.action).is_some()
        {
            let order = ordered_apnap_seats(host, state, catalog, entry, &selection)?;
            return Ok(ApnapStep::Complete(apply_declined_payments(
host,                 state, catalog, entry, selection.action, order.into_iter(),
            )?));
        }
        Ok(progress)
    }
    fn mana_request(&self) -> Option<&np_rules_state_data::actions::ResolutionManaRequest> {
        self.mana.as_ref()
    }
    fn payment_request(host: &dyn crate::host::EffectsPrivateHost, entry:&StackEntry, seat:SeatId, generic:u16)
        -> Result<np_rules_state_data::actions::ResolutionManaRequest, Error>
    {
        host.optional_prepare_optional_mana(entry, seat,
            &np_card_program::artifacts::ManaCost {generic, colored:[0;6]}, None)
    }
    fn has_paid(&self, host: &dyn crate::host::EffectsPrivateHost, state:&State, seat:SeatId, generic:u16) -> Result<bool,Error> {
        let mut paid = false;
        for row in crate::compat::journal(state) {
            if let np_rules_state_data::events::EventKind::ResolutionManaPaid {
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
    fn begin(host: &dyn crate::host::EffectsPrivateHost,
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
        let Operation::ChooseCardsApnap { selection } = host.operation_at(catalog, entry, &path)?
        else {
            return Err(invalid_state("APNAP selection has no authored operand"));
        };
        selection.validate()?;
        if selection.alternative_discard.is_none()
            && !selection
                .count_expr
                .as_ref()
                .is_some_and(|expr| host.amounts_contains_fraction_of_subject(expr))
            && resolve_apnap_count(host, state, catalog, entry, selection)? == 0
        {
            return Ok(ApnapStep::Complete(false));
        }
        let order = ordered_apnap_seats(host, state, catalog, entry, &selection)?;
        if order.is_empty() {
            return Ok(ApnapStep::Complete(false));
        }
        if let ApnapAction::SacrificeUnlessPay {generic} = selection.action {
            let active = order[0];
            return Ok(ApnapStep::AwaitingSeat(Self {
                stack:entry.id, path, selection:selection.clone(), order,
                active, cursor:0, chosen:vec![], mana:Some(Self::payment_request(host, entry,active,generic)?),
            }));
        }
        let mut cursor = 0;
        let mut chosen = Vec::new();
        while let Some(&seat) = order.get(cursor) {
            let has_choice = if let ApnapAction::KeepByType { mode, .. } = selection.action {
                KeepPlan::read(host, state, catalog, seat, mode)?.has_choice()
            } else if let Some(alt) = &selection.alternative_discard {
                let (eligible, _, fallback_count) =
                    apnap_alternative_discard_sets(host, state, catalog, entry, selection, alt, seat)?;
                !eligible.is_empty() && fallback_count > 0
            } else {
                let eligible = apnap_eligible_for(host, state, catalog, entry, selection, seat)?;
                let count =
                    resolve_apnap_count_for(host, state, catalog, entry, selection, eligible.len())?;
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
        let active = apnap_choice_actor(host, entry, selection.action, seat)?;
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
    fn actor(&self) -> SeatId {
        self.active
    }
    fn path(&self) -> &InstructionPath {
        &self.path
    }
    fn validate_anchor(
        &self, host: &dyn crate::host::EffectsPrivateHost,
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
            host.operation_at(catalog, entry, &self.path)?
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
        if ordered_apnap_seats(host, state, catalog, entry, &self.selection)? != self.order {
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
    fn validate_common(&self, host: &dyn crate::host::EffectsPrivateHost, state: &State, catalog: &Catalog, entry: &StackEntry) -> Result<(), Error> {
        self.validate_anchor(host, state, catalog, entry)?;
        let selection = &self.selection;
        if let ApnapAction::KeepByType { mode, .. } = selection.action {
            let cause = crate::compat::cause(entry).ok_or_else(|| invalid_state("typed keep choices lack a resolving announcement"))?;
            let recorded = crate::compat::events_after(state, cause).iter().filter_map(|event| {
                if event.cause != Some(cause) { return None; }
                match event.kind {
                    np_rules_state_data::events::EventKind::PermanentKeptByType { seat, chooser, permanent, role } =>
                        Some((seat, chooser, role, permanent)),
                    _ => None,
                }
            });
            let mut expected = Vec::new();
            for choice in &self.chosen {
                let plan = KeepPlan::read(host, state, catalog, choice.seat, mode)?;
                let actor = apnap_choice_actor(host, entry, selection.action, choice.seat)?;
                expected.extend(plan.receipts(&choice.selected)?.into_iter()
                    .map(|(role, permanent)| (choice.seat, actor, role, permanent)));
            }
            if !recorded.eq(expected) {
                return Err(invalid_state("public permanent type choices changed on restore"));
            }
        }
        if matches!(self.selection.action, ApnapAction::KeepCreaturesByPower { .. }) {
            let parent = crate::compat::cause(entry).ok_or_else(|| invalid_state("keep choices lack a spell announcement"))?;
            let receipts = crate::compat::events_after(state, parent).iter().filter_map(|event| {
                if event.cause != Some(parent) { return None; }
                match &event.kind {
                    np_rules_state_data::events::EventKind::CreatureKept { seat, creature } => Some((*seat, *creature)),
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
                if self.has_paid(host, state,seat,generic)? {
                    return Err(invalid_state("pending opponent already paid this trigger"));
                }
            }
            if let Some(mana) = &self.mana {
                if self.cursor >= self.order.len() || *mana != Self::payment_request(host, entry,self.active,generic)? {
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
                && self.has_paid(host, state, record.seat, generic)?
            {
                if !record.selected.is_empty() {
                    return Err(invalid_state("paying opponent also selected a sacrifice"));
                }
                continue;
            }
            if let ApnapAction::KeepByType { mode, .. } = self.selection.action {
                if !KeepPlan::read(host, state, catalog, record.seat, mode)?.valid(&record.selected) {
                    return Err(invalid_state("saved permanent choice has an invalid type role"));
                }
                continue;
            }
            if let Some(alt) = &self.selection.alternative_discard {
                let (eligible, qualifying, fallback_count) = apnap_alternative_discard_sets(
host,                     state,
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
                    apnap_eligible_for(host, state, catalog, entry, &self.selection, record.seat)?;
                let count = resolve_apnap_count_for(
host,                     state,
                    catalog,
                    entry,
                    &self.selection,
                    eligible.len(),
                )?;
                validate_kept_power(host, state, catalog, record.seat, self.selection.action, &record.selected)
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
    fn validate(
        &self, host: &dyn crate::host::EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        self.validate_common(host, state, catalog, entry)?;
        let expected_active = self.order.get(self.cursor).copied().ok_or_else(|| {
            invalid_state("APNAP selection cursor is past the ordered seat list")
        })?;
        if self.active != apnap_choice_actor(host, entry, self.selection.action, expected_active)?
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
    fn prompt(
        &self, host: &dyn crate::host::EffectsPrivateHost,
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
        self.validate(host, state, catalog, entry)?;
        if let ApnapAction::KeepByType { mode, .. } = self.selection.action {
            let seat = self.order[self.cursor];
            let (observed, count) = KeepPlan::read(host, state, catalog, seat, mode)?.offered();
            return Ok(AuthorizedApnapPrompt {
                owner: seat, zone: self.selection.zone, action: self.selection.action,
                hidden: false, count, observed,
            });
        }
        let (observed, count) = if let Some(alt) = &self.selection.alternative_discard {
            let (eligible, _, fallback_count) = apnap_alternative_discard_sets(
host,                 state,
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
            let observed = apnap_eligible_for(host, state, catalog, entry, &self.selection, viewer)?;
            let count = u16::try_from(resolve_apnap_count_for(
host,                 state,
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
    fn slots(
        &self, host: &dyn crate::host::EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Vec<ChoiceSlot>, Error> {
        self.validate(host, state, catalog, entry)?;
        if let Some(mana) = &self.mana {
            return host.resolution_mana_slots(state,catalog,mana);
        }
        if let ApnapAction::KeepByType { mode, .. } = self.selection.action {
            return Ok(KeepPlan::read(host, state, catalog, self.order[self.cursor], mode)?.slots());
        }
        if let Some(alt) = &self.selection.alternative_discard {
            let (eligible, qualifying, fallback_count) = apnap_alternative_discard_sets(
host,                 state,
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
        let offered = apnap_eligible_for(host, state, catalog, entry, &self.selection, self.active)?;
        let count =
            resolve_apnap_count_for(host, state, catalog, entry, &self.selection, offered.len())?;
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
    fn slot(
        &self, host: &dyn crate::host::EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<ChoiceSlot, Error> {
        let mut slots = self.slots(host, state, catalog, entry)?;
        if slots.len() == 1 {
            Ok(slots.remove(0))
        } else {
            Err(invalid_state(
                "APNAP alternative discard offers multiple choice slots",
            ))
        }
    }
    fn commit_reply(
        mut self, host: &dyn crate::host::EffectsPrivateHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selection: &Selection,
        grant: np_rules_state_data::scheduler::NativeDecisionReceipt,
    ) -> Result<ApnapStep, Error> {
        if grant.actor() != self.active {
            return Err(Error::new(
                ErrorCode::ForeignPilot,
                "APNAP selection belongs to another pilot",
            ));
        }
        self.validate(host, state, catalog, entry)?;
        let selected = if let Some(mana) = self.mana.take() {
            use crate::host::ResolutionPaymentAnswer;
            match host.commit_resolution_mana(state,catalog,&mana,selection)? {
                ResolutionPaymentAnswer::Paid(spent) => {
                    host.publish_resolution_mana_paid_with_catalog(
                        state,catalog,entry.id,self.active,spent,crate::compat::cause(entry),None,
                    ).map_err(|error| effect_error(entry,error))?;
                }
                ResolutionPaymentAnswer::Declined => {
                    if !apnap_eligible_for(host, state,catalog,entry,&self.selection,self.active)?.is_empty() {
                        return Ok(ApnapStep::AwaitingSeat(self));
                    }
                }
            }
            vec![]
        } else if let ApnapAction::KeepByType { mode, .. } = self.selection.action {
            KeepPlan::read(host, state, catalog, self.order[self.cursor], mode)?.decode(selection)?
        } else if let Some(alt) = &self.selection.alternative_discard {
            let (eligible, qualifying, fallback_count) = apnap_alternative_discard_sets(
host,                 state,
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
                apnap_eligible_for(host, state, catalog, entry, &self.selection, self.active)?;
            let count =
                resolve_apnap_count_for(host, state, catalog, entry, &self.selection, offered.len())?;
            let bounds = apnap_bounds(&self.selection, count, offered.len());
            replies::decode_selection_cards(selection, &offered, bounds.minimum, bounds.maximum)?
        };
        if !exact_payment_count(&self.selection, selected.len()) {
            return Err(Error::new(ErrorCode::InvalidSelection, "pay the full card count or decline"));
        }
        validate_kept_power(host, state, catalog, self.active, self.selection.action, &selected)?;
        let subject = self.order[self.cursor];
        if let ApnapAction::KeepByType { mode, .. } = self.selection.action {
            let cause = crate::compat::cause(entry).ok_or_else(|| invalid_state("typed keep choices lack a resolving announcement"))?;
            let plan = KeepPlan::read(host, state, catalog, subject, mode)?;
            for (role, permanent) in plan.receipts(&selected)? {
                host.emit_caused(
                    state, cause, np_rules_state_data::events::EventKind::PermanentKeptByType {
                        seat: subject, chooser: self.active, permanent, role,
                    },
                ).map_err(|err| effect_error(entry, err))?;
            }
        }
        if matches!(self.selection.action, ApnapAction::KeepCreaturesByPower { .. }) {
            // Unlike hidden hand choices these battlefield decisions are public (CR 101.4).
            for &creature in &selected {
                let kind = np_rules_state_data::events::EventKind::CreatureKept { seat: self.active, creature };
                if let Some(cause) = crate::compat::cause(entry) {
                    host.emit_caused(state, cause, kind)
                } else {
                    host.emit_event(state, kind)
                }.map_err(|e| effect_error(entry, e))?;
            }
        }
        self.chosen.push(ApnapSeatChoice { seat: subject, selected });
        self.cursor += 1;
        if self.first_land_sacrificer().is_some() {
            return self.finish_commit(host, state, catalog, entry, None);
        }
        if let ApnapAction::SacrificeUnlessPay {generic} = self.selection.action
            && let Some(&next) = self.order.get(self.cursor)
        {
            self.active = next;
            self.mana = Some(Self::payment_request(host, entry,next,generic)?);
            return Ok(ApnapStep::AwaitingSeat(self));
        }
        while let Some(&next_seat) = self.order.get(self.cursor) {
            let has_choice = if let ApnapAction::KeepByType { mode, .. } = self.selection.action {
                KeepPlan::read(host, state, catalog, next_seat, mode)?.has_choice()
            } else if let Some(alt) = &self.selection.alternative_discard {
                let (eligible, _, fallback_count) = apnap_alternative_discard_sets(
host,                     state,
                    catalog,
                    entry,
                    &self.selection,
                    alt,
                    next_seat,
                )?;
                !eligible.is_empty() && fallback_count > 0
            } else {
                let eligible =
                    apnap_eligible_for(host, state, catalog, entry, &self.selection, next_seat)?;
                let next_count = resolve_apnap_count_for(
host,                     state,
                    catalog,
                    entry,
                    &self.selection,
                    eligible.len(),
                )?;
                apnap_bounds(&self.selection, next_count, eligible.len()).maximum > 0
            };
            if has_choice {
                self.active = apnap_choice_actor(host, entry, self.selection.action, next_seat)?;
                return Ok(ApnapStep::AwaitingSeat(self));
            }
            self.chosen.push(ApnapSeatChoice {
                seat: next_seat,
                selected: Vec::new(),
            });
            self.cursor += 1;
        }
        self.finish_commit(host, state, catalog, entry, None)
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
    fn source_top_proposal(host: &dyn crate::host::EffectsPrivateHost,
        state: &State,
        entry: &StackEntry,
    ) -> Result<Option<(np_rules_state_data::events::ZoneProposal, np_rules_state_data::events::ZoneOptions)>, Error> {
        use np_rules_state_data::events::{LibraryPlacement, ZoneOptions, ZoneProposal};
        use np_rules_state_data::state::LibraryPosition;
        let Some(object) = host.bindings_live_battlefield_source(state, entry) else {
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
        self, host: &dyn crate::host::EffectsPrivateHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        receipt: np_rules_state_data::events::EventId,
        progress: crate::host::ZoneProgress,
    ) -> Result<ApnapStep, Error> {
        use crate::host::ZoneProgress;
        match progress {
            ZoneProgress::Complete(draft) => {
                host.commit_zone_change_with_demands(state, catalog, draft, std::collections::BTreeMap::new())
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
        &self, host: &dyn crate::host::EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<
        (
            Vec<np_rules_state_data::events::ZoneProposal>,
            Vec<SeatId>,
            np_rules_state_data::events::ZoneOptions,
            std::collections::BTreeMap<ObjectRef, crate::host::DepartureDemand>,
        ),
        Error,
    > {
        use crate::host::DepartureDemand;
        use np_rules_state_data::events::{ZoneOptions, ZoneProposal};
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
                unchosen = KeepPlan::read(host, state, catalog, record.seat, mode)?.sacrifice(&record.selected)?;
                unchosen.iter()
            } else if matches!(self.selection.action, ApnapAction::KeepThreeSacrificeRest
                | ApnapAction::KeepUpToThenSacrifice)
            {
                let domain = apnap_eligible_for(host, state, catalog, entry, &self.selection, record.seat)?;
                let kept: BTreeSet<_> = record.selected.iter().copied().collect();
                let count = resolve_apnap_count_for(host, state, catalog, entry, &self.selection, domain.len())?;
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
                validate_kept_power(host, state, catalog, record.seat, self.selection.action, &record.selected)?;
                let keep: BTreeSet<_> = record.selected.iter().copied().collect();
                sacrificed = apnap_eligible_for(host, state, catalog, entry, &self.selection, record.seat)?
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
                        .with_discard_actor(actor);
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
            crate::compat::cause(entry)
        };
        let options = ZoneOptions { cause, ..ZoneOptions::default() };
        Ok((proposals, owners, options, demands))
    }
    fn finish_commit(
        self, host: &dyn crate::host::EffectsPrivateHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        resumed: Option<crate::host::ZoneProgress>,
    ) -> Result<ApnapStep, Error> {
        use crate::host::ZoneProgress;
        if let ApnapAction::CounterAttackChoice { goad } = self.selection.action {
            self.selection.validate()?;
            if resumed.is_some() || self.chosen.len() != self.order.len()
                || ordered_apnap_seats(host, state, catalog, entry, &self.selection)? != self.order
            {
                return Err(invalid_state("optional counters lost a player or cannot resume a zone move"));
            }
            let mut choices = Vec::new();
            for (&seat, record) in self.order.iter().zip(&self.chosen) {
                if record.seat != seat || record.selected.len() > 1 {
                    return Err(invalid_state("counter choices changed APNAP order or count"));
                }
                if let Some(&object) = record.selected.first() {
                    if !apnap_eligible_for(host, state, catalog, entry, &self.selection, seat)?.contains(&object) {
                        return Err(invalid_state("chosen creature no longer belongs to the player"));
                    }
                    choices.push((seat, object));
                }
            }
            if choices.is_empty() { return Ok(ApnapStep::Complete(false)); }
            let prepared = host.prepare_player_counter_choices(state, &choices, crate::compat::cause(entry))
                .map_err(|error| effect_error(entry, error))?;
            let receipts = host.commit_counters_with_catalog(state, catalog, prepared)
                .map_err(|error| effect_error(entry, error))?;
            if goad {
                let changed: Vec<_> = receipts.iter()
                    .filter(|receipt| receipt.after > receipt.before)
                    .map(|receipt| receipt.object).collect();
                host.goad_execute_many(state, catalog, entry, &changed, false)?;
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
                || ordered_apnap_seats(host, state, catalog, entry, &self.selection)? != [choice.seat]
            {
                return Err(invalid_state("Counter placement lost its chooser"));
            }
            let eligible = apnap_eligible_for(host, state, catalog, entry, &self.selection, choice.seat)?;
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
            let prepared = host.prepare_resolved_counters_with_actor(
                state,
                vec![crate::host::ResolvedCounterLeg {
                    object,
                    counter: kind,
                    direction: crate::host::CounterDirection::Place,
                    amount,
                    cause: crate::compat::cause(entry),
                }],
                Some(choice.seat),
            ).map_err(|error| effect_error(entry, error))?;
            let receipts = host.commit_counters_with_catalog(state, catalog, prepared)
                .map_err(|error| effect_error(entry, error))?;
            return Ok(ApnapStep::Complete(!receipts.is_empty()));
        }
        let (proposals, proposal_owners, options, demands) = self.build_commit_batch(host, state, catalog, entry)?;
        if resumed.is_none() && matches!(self.selection.action, ApnapAction::DiscardCompareTypes { .. }) {
            // All choices are locked before any card is revealed. The resulting
            // zone batch and its replacement continuations retain those choices.
            for choice in &self.chosen {
                if let [object] = choice.selected.as_slice() {
                    let card = state.object(*object)?;
                    if card.zone != Zone::Hand || card.owner != choice.seat {
                        return Err(invalid_state("shared-type discard lost its chosen hand card"));
                    }
                    let face = np_rules_state_data::events::ExileFace { object: *object, definition: card.definition.clone() };
                    host.publish_hand_disclosure(state, crate::compat::cause(entry), np_rules_state_data::events::EventKind::HandRevealed {
                        owner: choice.seat, contents: vec![face],
                    }).map_err(|error| effect_error(entry, error))?;
                }
            }
        }
        if proposals.is_empty() {
            if let ApnapAction::SacrificeUnlessPay {generic} = self.selection.action {
                for record in &self.chosen {
                    if self.has_paid(host, state,record.seat,generic)? {
                        return Ok(ApnapStep::Complete(true));
                    }
                }
            }
            return Ok(ApnapStep::Complete(apply_declined_payments(
host,                 state, catalog, entry, self.selection.action,
                self.chosen.iter().filter(|choice| choice.selected.is_empty()).map(|choice| choice.seat),
            )?));
        }
        let progress = match resumed {
            Some(progress) => progress,
            None => host.prepare_zone_with_options(state, catalog, proposals, options)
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
            host.mark_zone_draft_effect_sacrifice(draft)
                .map_err(|error| effect_error(entry, error))?
        } else {
            draft
        };
        if matches!(self.selection.action,ApnapAction::SacrificeUnlessPay {..}) {
            draft = host.mark_zone_draft_opponent_sacrifices(draft, state, &proposal_owners)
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
            host.commit_effect_sacrifices(state, catalog, draft, demands)
        } else {
            host.commit_zone_change_with_demands(state, catalog, draft, demands)
        }.map_err(|error| effect_error(entry, error))?;
        if self.selection.action == ApnapAction::FirstLandSacrificeTopSource {
            let [arrival] = arrivals.as_slice() else {
                return Err(invalid_state("first sacrifice requires one committed land move"));
            };
            let Some((proposal, options)) = Self::source_top_proposal(host, state, entry)? else {
                return Ok(ApnapStep::Complete(true));
            };
            let progress = host.prepare_zone_with_options(state, catalog, vec![proposal], options)
                .map_err(|error| effect_error(entry, error))?;
            return self.finish_source_top(host, state, catalog, entry, arrival.event, progress);
        }
        if matches!(self.selection.action,
            ApnapAction::SacrificeForLife { .. } | ApnapAction::SacrificeGreatestPowerGainLife)
        {
            let ([arrival], [choice]) = (arrivals.as_slice(), self.chosen.as_slice()) else {
                return Err(invalid_state("sacrifice life requires one committed departure"));
            };
            if choice.selected.as_slice() != [arrival.previous]
                || !matches!(crate::compat::event_at(state, arrival.event).map(|row| &row.kind),
                    Some(np_rules_state_data::events::EventKind::ZoneChanged { from: Some(prior), details: Some(details), .. })
                        if *prior == arrival.previous && details.sacrificed)
            {
                return Err(invalid_state("life gain lost the committed sacrifice"));
            }
            let facts = host.departure(state, arrival.previous)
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
                let source = host.bindings_source_facts(state, catalog, entry)?;
                host.apply_life_gain(state, catalog, beneficiary, amount as u32, source)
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
                    host.publish_effect_discard(
                        state,
                        catalog,
                        actor,
                        seat,
                        &seat_arrivals,
                        crate::compat::cause(entry),
                    )
                    .map_err(|error| effect_error(entry, error))?;
                }
            }
        }
        apply_declined_payments(
host,             state, catalog, entry, self.selection.action,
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
                host.lose_life_batch(state, catalog, &losses, None, crate::compat::cause(entry))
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

pub trait ApnapMoveExt: Sized {
    fn actor(&self) -> SeatId;
    fn path(&self) -> &InstructionPath;
    fn choice(&self) -> &np_rules_state_data::events::ZoneChoice;
    fn validate(
        &self, host: &dyn crate::host::EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error>;
    fn resume(
        self, host: &dyn crate::host::EffectsPrivateHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selected: np_rules_state_data::events::ZoneSelection,
    ) -> Result<ApnapStep, Error>;
}

impl ApnapMoveExt for ApnapMove {
    fn actor(&self) -> SeatId {
        self.continuation.choice().actor
    }
    fn path(&self) -> &InstructionPath {
        self.request.path()
    }
    fn choice(&self) -> &np_rules_state_data::events::ZoneChoice {
        self.continuation.choice()
    }
    fn validate(
        &self, host: &dyn crate::host::EffectsPrivateHost,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<(), Error> {
        use np_rules_state_data::events::{self, EventKind};
        let (proposals, options) = if let Some(receipt) = self.sacrifice_receipt {
            self.request.validate_anchor(host, state, catalog, entry)?;
            let (actor, land) = self.request.first_land_sacrificer()
                .ok_or_else(|| invalid_state("source move lacks the first accepting player"))?;
            let event = crate::compat::event_at(state, receipt)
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
            let (proposal, options) = ApnapChoice::source_top_proposal(host, state, entry)?
                .ok_or_else(|| invalid_state("source move lost its original battlefield object"))?;
            (vec![proposal], options)
        } else {
            self.request.validate_common(host, state, catalog, entry)?;
            let ready = if self.request.selection.action == ApnapAction::FirstLandSacrificeTopSource {
                self.request.first_land_sacrificer().is_some()
            } else {
                self.request.cursor == self.request.order.len()
                    && self.request.chosen.len() == self.request.order.len()
            };
            if !ready {
                return Err(invalid_state("held APNAP movement has not collected the required choices"));
            }
            let (proposals, _, options, _) = self.request.build_commit_batch(host, state, catalog, entry)?;
            (proposals, options)
        };
        if proposals != self.continuation.proposals() || &options != self.continuation.options() {
            return Err(invalid_state(
                "held APNAP movement changed its checked proposals or options",
            ));
        }
        host.validate_zone_continuation(state, catalog, &self.continuation)
            .map_err(|error| effect_error(entry, error))
    }
    fn resume(
        self, host: &dyn crate::host::EffectsPrivateHost,
        state: &mut State,
        catalog: &Catalog,
        entry: &StackEntry,
        selected: np_rules_state_data::events::ZoneSelection,
    ) -> Result<ApnapStep, Error> {
        self.validate(host, state, catalog, entry)?;
        let progress =
            host.resume_zone_change(state, catalog, self.continuation, selected)
                .map_err(|error| effect_error(entry, error))?;
        if let Some(receipt) = self.sacrifice_receipt {
            self.request.finish_source_top(host, state, catalog, entry, receipt, progress)
        } else {
            self.request.finish_commit(host, state, catalog, entry, Some(progress))
        }
    }
}

#[cfg(test)]
mod tests {
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn fixed_hand_putback_bounds_clip_to_hand_and_preserve_order() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn short_mandatory_hand_choice_counts_exact_available_cards() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn search_rules_roundtrip_reject_forgery_and_preserve_placement() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn ordered_split_selection_preserves_ordinals_and_unrestricted_minimum() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn split_search_preserves_authored_first_role_and_reveals_only_chosen_rows() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn discard_plan_attaches_actor_and_leaves_non_discard_untagged() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn search_library_bounds_follow_fail_to_find_and_destination_mapping() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn land_with_a_basic_land_type_does_not_require_the_basic_supertype() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn library_card_filter_evaluates_all_fields_and_announced_x() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn transmute_discarded_source_mana_value_filters_library_and_respects_cr_701_9c() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn opponent_discards_use_actual_counts_and_all_greatest_ties() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn greatest_sacrifice_keeps_signed_ties_and_skips_empty_domains() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn apnap_library_top_caps_at_hand_size_and_keeps_order() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn discard_payment_requires_full_count_or_decline_on_short_hands() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn shared_type_discard_losses_once_per_matching_opponent() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn apnap_bounds_honors_optional_minimum() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn top_filtered_to_hand_and_rest_filters_plans_shuffles_and_sends_rest_to_graveyard() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn annihilator_declared_attack_resolves_defending_player_and_fails_closed() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn fixed_library_search_rule_gates_scope_needs_choice_and_validate() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn wave3_library_selection_variants_execute_and_plan_cleanly() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn apnap_fraction_of_subject_rounds_per_seat_and_skips_zero() {}
    #[test]
    #[ignore = "requires full np-rules-native integration harness"]
    fn apnap_alternative_discard_offers_separate_qualifying_and_fallback_slots() {}
}
