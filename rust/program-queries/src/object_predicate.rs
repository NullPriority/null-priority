//! One closed predicate over typed object facts, with no gameplay reads in the wire model.

use std::collections::BTreeMap;

use super::{CardType, Keyword, ManaColor, unique};
use np_game_types::error::{Error, ErrorCode};
use np_game_types::identity::ObjectRef;
use np_game_types::identity::SeatId;
use np_game_types::object::Zone;
use serde::{Deserialize, Serialize};

/// Maximum number of branches permitted in a bounded `ObjectPredicate::any_of` union.
pub const MAX_ANY_OF_BRANCHES: usize = 8;

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ControllerRelation {
    #[default]
    Any,
    ContextController,
    Opponent,
}

/// Dynamic seat binding for `ObjectPredicate::controller_seat` (v6).
///
/// Kept separate from `ControllerRelation` and `SeatRelation` so existing
/// exhaustive matches over those enums remain intact.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ControllerSeatBinding {
    DefendingPlayer,
    TargetPlayer,
    ContextPlayer,
}

impl ControllerRelation {
    pub const fn matches(self, context_controller: SeatId, actual_controller: SeatId) -> bool {
        match self {
            Self::Any => true,
            Self::ContextController => actual_controller.0 == context_controller.0,
            Self::Opponent => actual_controller.0 != context_controller.0,
        }
    }
}

/// Relative seat relation used for `owner` and `excluded_controllers`.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SeatRelation {
    #[default]
    Any,
    ContextController,
    Opponent,
    SourceOwner,
    TargetPlayer,
}

impl SeatRelation {
    pub fn matches(
        self,
        context_controller: SeatId,
        source_owner: Option<SeatId>,
        target_player: Option<SeatId>,
        actual_seat: SeatId,
    ) -> bool {
        match self {
            Self::Any => true,
            Self::ContextController => actual_seat == context_controller,
            Self::Opponent => actual_seat != context_controller,
            Self::SourceOwner => source_owner == Some(actual_seat),
            Self::TargetPlayer => target_player == Some(actual_seat),
        }
    }
}

/// Closed v6 filter for the Kindred (formerly Tribal) card type (CR 308).
///
/// Kept separate until `artifacts::CardType` gains a `Kindred` variant so existing
/// exhaustive matches over `CardType` stay intact.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(default, deny_unknown_fields)]
pub struct KindredTypeFilter {
    #[serde(skip_serializing_if = "std::ops::Not::not")]
    pub required: bool,
    #[serde(skip_serializing_if = "std::ops::Not::not")]
    pub allowed_in_any: bool,
    #[serde(skip_serializing_if = "std::ops::Not::not")]
    pub excluded: bool,
}

impl KindredTypeFilter {
    pub const fn is_empty(&self) -> bool {
        !self.required && !self.allowed_in_any && !self.excluded
    }

    pub fn validate(self) -> Result<(), Error> {
        if self.excluded && (self.required || self.allowed_in_any) {
            return Err(invalid_predicate("contradictory kindred card type filter"));
        }
        Ok(())
    }

    pub const fn matches(self, is_kindred: bool) -> bool {
        if self.excluded && is_kindred {
            return false;
        }
        if self.required && !is_kindred {
            return false;
        }
        true
    }

    pub const fn matches_types(
        self,
        is_kindred: bool,
        types_any_matched: bool,
        types_any_empty: bool,
    ) -> bool {
        if !self.matches(is_kindred) {
            return false;
        }
        types_any_empty || types_any_matched || (self.allowed_in_any && is_kindred)
    }
}

/// Closed v6 combat-state filter for battlefield object predicates.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CombatStateFilter {
    Attacking,
    Blocking,
    AttackingOrBlocking,
    NeitherAttackingNorBlocking,
    Nonattacking,
    AttackingAlone,
    UnblockedAttacking,
    BlockedAttacking,
    BlockingSource,
    BlockedBySource,
    BlockingOrBlockedBySource,
    AttackingActor,
    AttackingActorOrPlaneswalker,
    BlockingOrTapped,
    AttackingOrTapped,
}

/// Closed v6 damage-history filter for battlefield object predicates.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Hash, Ord, PartialOrd, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum DamageHistoryFilter {
    WasDealtDamage,
    DealtDamageToActor,
    DealtDamage,
}

/// Public restrictions on the announced subjects or characteristics of a stack item.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Hash, Ord, PartialOrd, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum StackItemFilter {
    HasTarget,
    SingleTarget,
    SingleTargetInstantOrSorcery,
    SinglePermanentOrPlayer,
    InstantOrSorceryOrAbility,
    InstantOrSorceryOrTriggered,
    LegendaryOrAbility,
    ColorlessOrTriggered,
    CastFromGraveyard,
    NotCastFromOwnersHand,
    PrintedManaCostHasX,
    CreaturePowerOrToughnessAtMostTwo,
    TargetsPlayer,
    TargetsActor,
    TargetsSource,
    TargetsCreature,
    TargetsEnchantment,
    TargetsControlledPermanent,
    TargetsControlledCreature,
    TargetsControlledCreatureWithPowerAtLeast(i32),
    TargetsControlledArtifactOrCreature,
    TargetsActorOrControlledCreature,
    TargetsActorOrControlledPermanent,
    InstantOrAuraTargetsControlledPermanent,
}

impl StackItemFilter {
    pub fn accepts_domain(self, includes_abilities: bool) -> bool {
        match self {
            // The power-qualified target is only a cast price condition.
            Self::TargetsControlledCreatureWithPowerAtLeast(_) => false,
            Self::HasTarget
            | Self::SingleTarget
            | Self::TargetsCreature
            | Self::TargetsControlledPermanent => true,
            Self::InstantOrSorceryOrAbility
            | Self::InstantOrSorceryOrTriggered
            | Self::LegendaryOrAbility
            | Self::ColorlessOrTriggered
            | Self::TargetsActorOrControlledCreature => includes_abilities,
            _ => !includes_abilities,
        }
    }
}

/// Closed v6 contextual target predicate filters that require live board,
/// ability, or event-journal facts beyond flat `CharacteristicFacts`.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Hash, Ord, PartialOrd, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum TargetPredicateFilter {
    Monocolored,
    AuraOnLand,
    AuraOnCreature,
    AuraOnControlledCreature,
    ManaValueEqualsAnnouncedX,
    ManaValueAtMostAnnouncedX,
    PowerAtMostAnnouncedX,
    /// Battlefield permanent's controller controls a phased-in permanent with subtype `island`.
    ControllerControlsIsland,
    /// Battlefield permanent's controller was dealt combat damage by three or more distinct Pirates this turn (CR 120.3 / 400.7 / 608.2h).
    ControllerThreePirateDamageThisTurn,
    /// A physical card whose exact graveyard incarnation arrived from the battlefield this turn.
    CurrentTurnBattlefieldArrival,
    /// Graveyard card's current incarnation was milled from a library into a graveyard this turn (CR 701.13 / 400.7).
    CurrentTurnMilled,
    /// Graveyard card's current incarnation was put into a graveyard from a library this turn (CR 400.7).
    CurrentTurnLibraryArrival,
    /// Battlefield permanent has an active activated ability with `{T}` in its cost (CR 602 / 305.6 / 305.7 / 613.1f).
    HasActivatedTapCost,
    /// Battlefield creature's power is less than or equal to the number of phased-in Islands the actor controls.
    PowerAtMostActorIslands,
    SinglePermanentOrPlayerSubject,
    StackItem(StackItemFilter),
    ManaValueAtMostControllerGraveyard,
    GreatestCreaturePower,
    ManaValueAtMostControllerLifeGained,
    PhysicalGraveyardArtifact,
    /// One member of an announced pair of creature cards with a common creature type.
    SharedCreatureType,
    CyclingPermanentCard,
    OwnedExiledFlashbackCard,
    ManaValueAtMostSelfEntrySpent,
    ManaValueLessThanDeathOccurrence,
    SourceChosenTypeGraveyardCreature,
    /// Evaluate the sum of the two completed signed characteristics at target validation.
    TotalPowerAndToughnessAtMost(i32),
}

/// Minimum count filter for a normalized counter name on a permanent.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CounterMinimumFilter {
    pub counter_name: String,
    pub minimum: u32,
}

impl CounterMinimumFilter {
    pub fn validate(&self) -> Result<(), Error> {
        if !is_normalized_token(&self.counter_name) {
            return Err(invalid_predicate(
                "invalid counter_minimum name in state_predicate",
            ));
        }
        if self.minimum == 0 {
            return Err(invalid_predicate(
                "counter_minimum minimum must be at least 1",
            ));
        }
        Ok(())
    }

    pub fn matches(&self, counters: Option<&BTreeMap<String, u32>>) -> bool {
        counters
            .is_some_and(|map| map.get(&self.counter_name).copied().unwrap_or(0) >= self.minimum)
    }
}

/// Battlefield state facts evaluated against `ObjectStatePredicate`.
#[derive(Clone, Copy, Debug, Default)]
pub struct ObjectStateFacts<'a> {
    pub equipped: Option<bool>,
    pub enchanted: Option<bool>,
    pub goaded: Option<bool>,
    pub entered_this_turn: Option<bool>,
    pub modified: Option<bool>,
    pub monstrous: Option<bool>,
    pub face_down: Option<bool>,
    pub suspended: Option<bool>,
    pub counters: Option<&'a BTreeMap<String, u32>>,
}

/// Closed battlefield permanent state filters corresponding to `ObjectStatePredicate`.
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(default, deny_unknown_fields)]
pub struct ObjectStatePredicate {
    #[serde(skip_serializing_if = "Option::is_none")]
    pub equipped: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub enchanted: Option<bool>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub other_aura: bool,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub goaded: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub entered_this_turn: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub modified: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub monstrous: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub face_down: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub suspended: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub has_any_counter: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub counter_absence: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub counter_minimum: Option<CounterMinimumFilter>,
}

impl ObjectStatePredicate {
    pub fn is_empty(&self) -> bool {
        self.equipped.is_none()
            && self.enchanted.is_none()
            && !self.other_aura
            && self.goaded.is_none()
            && self.entered_this_turn.is_none()
            && self.modified.is_none()
            && self.monstrous.is_none()
            && self.face_down.is_none()
            && self.suspended.is_none()
            && self.has_any_counter.is_none()
            && self.counter_absence.is_none()
            && self.counter_minimum.is_none()
    }

    pub fn validate(&self, zones: &[Zone]) -> Result<(), Error> {
        if self.is_empty() {
            return Err(invalid_predicate(
                "state_predicate must specify at least one condition",
            ));
        }
        let has_battlefield_condition = self.equipped.is_some()
            || self.enchanted.is_some()
            || self.other_aura
            || self.goaded.is_some()
            || self.entered_this_turn.is_some()
            || self.modified.is_some()
            || self.monstrous.is_some()
            || self.face_down.is_some()
            || self.has_any_counter.is_some()
            || self.counter_absence.is_some()
            || self.counter_minimum.is_some();
        if has_battlefield_condition && zones != [Zone::Battlefield] {
            return Err(invalid_predicate(
                "state_predicate requires an exact battlefield zone scope",
            ));
        }
        if self.suspended == Some(true) && !zones.contains(&Zone::Exile) {
            return Err(invalid_predicate(
                "suspended=true requires the exile zone scope",
            ));
        }
        if let Some(name) = self.counter_absence.as_deref()
            && !is_normalized_token(name)
        {
            return Err(invalid_predicate(
                "invalid counter_absence name in state_predicate",
            ));
        }
        if let Some(min) = &self.counter_minimum {
            min.validate()?;
            if self.has_any_counter == Some(false) {
                return Err(invalid_predicate(
                    "counter_minimum conflicts with has_any_counter=false",
                ));
            }
            if self.counter_absence.as_deref() == Some(min.counter_name.as_str()) {
                return Err(invalid_predicate(
                    "counter_minimum conflicts with counter_absence for the same counter",
                ));
            }
        }
        Ok(())
    }

    pub fn matches(&self, facts: ObjectStateFacts<'_>) -> bool {
        // Source-relative attachments require the live source and relation.
        if self.other_aura {
            return false;
        }
        if let Some(required) = self.equipped
            && facts.equipped != Some(required)
        {
            return false;
        }
        if let Some(required) = self.enchanted
            && facts.enchanted != Some(required)
        {
            return false;
        }
        if let Some(required) = self.goaded
            && facts.goaded != Some(required)
        {
            return false;
        }
        if let Some(required) = self.entered_this_turn
            && facts.entered_this_turn != Some(required)
        {
            return false;
        }
        if let Some(required) = self.modified
            && facts.modified != Some(required)
        {
            return false;
        }
        if let Some(required) = self.monstrous
            && facts.monstrous != Some(required)
        {
            return false;
        }
        if let Some(required) = self.face_down
            && facts.face_down != Some(required)
        {
            return false;
        }
        if let Some(required) = self.suspended
            && facts.suspended != Some(required)
        {
            return false;
        }
        if let Some(required) = self.has_any_counter
            && !facts
                .counters
                .is_some_and(|counters| counters.values().any(|&count| count > 0) == required)
        {
            return false;
        }
        if let Some(name) = self.counter_absence.as_deref()
            && !facts
                .counters
                .is_some_and(|counters| counters.get(name).copied().unwrap_or(0) == 0)
        {
            return false;
        }
        if let Some(min) = &self.counter_minimum
            && !min.matches(facts.counters)
        {
            return false;
        }
        true
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum PowerBound {
    AtLeast(i32),
    AtMost(i32),
    GreaterThanSource,
    LessThanSource,
}

impl PowerBound {
    pub const fn matches(self, power: i32) -> bool {
        match self {
            Self::AtLeast(bound) => power >= bound,
            Self::AtMost(bound) => power <= bound,
            // Fail closed until callers supply the source creature's power.
            Self::GreaterThanSource | Self::LessThanSource => false,
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ToughnessBound {
    AtLeast(i32),
    AtMost(i32),
}

impl ToughnessBound {
    pub const fn matches(self, toughness: i32) -> bool {
        match self {
            Self::AtLeast(bound) => toughness >= bound,
            Self::AtMost(bound) => toughness <= bound,
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ManaValueFilter {
    Even,
    Odd,
    Equal(u32),
    AtMost(u32),
    AtLeast(u32),
    AtMostSourcePower,
    LessThanSourcePower,
}

impl ManaValueFilter {
    pub fn matches(self, mana_value: u32) -> bool {
        // Fail closed until callers supply the source creature's power.
        self.matches_with_source_power(mana_value, None)
    }

    pub fn matches_with_source_power(self, mana_value: u32, source_power: Option<i32>) -> bool {
        match self {
            Self::Even => mana_value % 2 == 0,
            Self::Odd => mana_value % 2 != 0,
            Self::Equal(bound) => mana_value == bound,
            Self::AtMost(bound) => mana_value <= bound,
            Self::AtLeast(bound) => mana_value >= bound,
            Self::AtMostSourcePower => {
                source_power.is_some_and(|power| i64::from(mana_value) <= i64::from(power))
            }
            Self::LessThanSourcePower => {
                source_power.is_some_and(|power| i64::from(mana_value) < i64::from(power))
            }
        }
    }
}

#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(default, deny_unknown_fields)]
pub struct ObjectPredicate {
    pub zones: Vec<Zone>,
    pub controller: ControllerRelation,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub controller_seat: Option<ControllerSeatBinding>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub owner: Option<SeatRelation>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub excluded_controllers: Vec<SeatRelation>,
    pub types_all: Vec<CardType>,
    pub types_any: Vec<CardType>,
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub types_none: Vec<CardType>,
    #[serde(default, skip_serializing_if = "KindredTypeFilter::is_empty")]
    pub kindred: KindredTypeFilter,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub token: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub commander: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub tapped: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub combat_state: Option<CombatStateFilter>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub include_phased_out: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub known_to_actor: Option<bool>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub controlled_by_nonowner: bool,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub subtypes_all: Vec<String>,
    pub subtypes_any: Vec<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub subtypes_none: Vec<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub supertypes_all: Vec<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub supertypes_none: Vec<String>,
    pub colors_all: Vec<ManaColor>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub colors_any: Vec<ManaColor>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub colors_none: Vec<ManaColor>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub colorless: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub minimum_color_count: Option<u8>,
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub keywords_all: Vec<Keyword>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub keywords_none: Vec<Keyword>,
    pub legendary: Option<bool>,
    pub power: Option<PowerBound>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub toughness: Option<ToughnessBound>,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub equal_power_toughness: bool,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub mana_value: Option<ManaValueFilter>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub counter_absence: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub state_predicate: Option<ObjectStatePredicate>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub any_of: Vec<ObjectPredicate>,
    pub exclude_source: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub is_source: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub exclude_attached_object: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub is_source_attached_object: Option<bool>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub damage_history: Option<DamageHistoryFilter>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub target_predicate: Option<TargetPredicateFilter>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub literal_name: Option<String>,
}

fn is_normalized_token(value: &str) -> bool {
    !value.is_empty() && value.trim() == value && value.to_lowercase() == value
}

fn validate_normalized_strings(values: &[String]) -> bool {
    unique(values) && values.iter().all(|name| is_normalized_token(name))
}

fn has_overlap<T: PartialEq>(lhs: &[T], rhs: &[T]) -> bool {
    lhs.iter().any(|item| rhs.contains(item))
}

fn invalid_predicate(detail: &'static str) -> Error {
    Error::new(ErrorCode::InvalidArtifact, detail)
}

impl ObjectPredicate {
    pub fn source_chosen_type_graveyard_creature() -> Self {
        Self {
            zones: vec![Zone::Graveyard],
            types_any: vec![CardType::Creature],
            target_predicate: Some(TargetPredicateFilter::SourceChosenTypeGraveyardCreature),
            ..Self::default()
        }
    }

    pub fn below_death_mana_creature() -> Self {
        Self {
            zones: vec![Zone::Graveyard],
            types_any: vec![CardType::Creature],
            target_predicate: Some(TargetPredicateFilter::ManaValueLessThanDeathOccurrence),
            ..Self::default()
        }
    }

    pub fn self_entry_spent_graveyard_card() -> Self {
        Self {
            zones: vec![Zone::Graveyard],
            types_any: vec![
                CardType::Artifact,
                CardType::Battle,
                CardType::Enchantment,
                CardType::Planeswalker,
            ],
            types_none: vec![CardType::Creature, CardType::Land],
            target_predicate: Some(TargetPredicateFilter::ManaValueAtMostSelfEntrySpent),
            ..Self::default()
        }
    }

    pub fn owned_exiled_flashback_card() -> Self {
        Self {
            zones: vec![Zone::Exile],
            owner: Some(SeatRelation::ContextController),
            target_predicate: Some(TargetPredicateFilter::OwnedExiledFlashbackCard),
            ..Self::default()
        }
    }

    fn validate_inner(&self, allow_any_of: bool) -> Result<(), Error> {
        let repeated_zone = self
            .zones
            .iter()
            .enumerate()
            .any(|(index, zone)| self.zones[..index].contains(zone));
        if self.zones.is_empty() || repeated_zone {
            return Err(invalid_predicate("Invalid zones in object predicate"));
        }

        if self.owner == Some(SeatRelation::Any)
            || !unique(&self.excluded_controllers)
            || self.excluded_controllers.contains(&SeatRelation::Any)
            || (self.controller == ControllerRelation::ContextController
                && self
                    .excluded_controllers
                    .contains(&SeatRelation::ContextController))
            || (self.controller == ControllerRelation::Opponent
                && self.excluded_controllers.contains(&SeatRelation::Opponent))
        {
            return Err(invalid_predicate(
                "Invalid owner or excluded_controllers in object predicate",
            ));
        }

        if self.controller_seat.is_some() && self.controller != ControllerRelation::Any {
            return Err(invalid_predicate(
                "controller_seat conflicts with non-any controller relation in object predicate",
            ));
        }
        if self.controller_seat == Some(ControllerSeatBinding::TargetPlayer)
            && self
                .excluded_controllers
                .contains(&SeatRelation::TargetPlayer)
        {
            return Err(invalid_predicate(
                "controller_seat=target_player conflicts with excluded_controllers in object predicate",
            ));
        }
        if self.is_source && self.exclude_source {
            return Err(invalid_predicate(
                "is_source conflicts with exclude_source in object predicate",
            ));
        }
        if self.is_source_attached_object.is_some() && !self.zones.contains(&Zone::Battlefield) {
            return Err(invalid_predicate(
                "is_source_attached_object requires the battlefield zone scope",
            ));
        }
        if self.damage_history.is_some() && !self.zones.contains(&Zone::Battlefield) {
            return Err(invalid_predicate(
                "damage_history requires the battlefield zone scope",
            ));
        }
        if let Some(filter) = self.target_predicate {
            match filter {
                TargetPredicateFilter::SinglePermanentOrPlayerSubject
                | TargetPredicateFilter::StackItem(_) => {
                    if *self
                        != (Self {
                            zones: vec![Zone::Stack],
                            target_predicate: Some(filter),
                            ..Self::default()
                        })
                    {
                        return Err(invalid_predicate(
                            "stack item target predicate cannot carry other filters",
                        ));
                    }
                }
                TargetPredicateFilter::ManaValueAtMostControllerGraveyard => {
                    if self.zones != [Zone::Battlefield] || self.mana_value.is_some() {
                        return Err(invalid_predicate(
                            "graveyard bound needs a battlefield target and no other mana value bound",
                        ));
                    }
                }
                TargetPredicateFilter::GreatestCreaturePower => {
                    if self
                        != &(Self {
                            zones: vec![Zone::Battlefield],
                            controller: self.controller,
                            types_any: vec![CardType::Creature],
                            target_predicate: Some(filter),
                            ..Self::default()
                        })
                        || !matches!(
                            self.controller,
                            ControllerRelation::Any | ControllerRelation::ContextController
                        )
                    {
                        return Err(invalid_predicate(
                            "greatest power requires its complete creature comparison domain",
                        ));
                    }
                }
                TargetPredicateFilter::ManaValueAtMostControllerLifeGained => {
                    if self
                        != &(Self {
                            zones: vec![Zone::Graveyard],
                            types_any: vec![CardType::Creature],
                            target_predicate: Some(filter),
                            ..Self::default()
                        })
                    {
                        return Err(invalid_predicate(
                            "life gained bound requires a graveyard creature",
                        ));
                    }
                }
                TargetPredicateFilter::PhysicalGraveyardArtifact => {
                    if self.zones != [Zone::Graveyard] || self.types_any != [CardType::Artifact] {
                        return Err(invalid_predicate(
                            "physical artifact requires the graveyard artifact domain",
                        ));
                    }
                }
                TargetPredicateFilter::PowerAtMostAnnouncedX => {
                    if self
                        != &(Self {
                            zones: vec![Zone::Battlefield],
                            types_any: vec![CardType::Creature],
                            target_predicate: Some(filter),
                            ..Self::default()
                        })
                    {
                        return Err(invalid_predicate(
                            "announced power bound requires one battlefield creature",
                        ));
                    }
                }
                TargetPredicateFilter::ManaValueEqualsAnnouncedX if self.zones == [Zone::Stack] => {
                    if self
                        != &(Self {
                            zones: vec![Zone::Stack],
                            target_predicate: Some(
                                TargetPredicateFilter::ManaValueEqualsAnnouncedX,
                            ),
                            ..Self::default()
                        })
                    {
                        return Err(invalid_predicate("stack X cannot combine other predicates"));
                    }
                }
                TargetPredicateFilter::ManaValueEqualsAnnouncedX
                | TargetPredicateFilter::ManaValueAtMostAnnouncedX => {
                    if !matches!(
                        self.zones.as_slice(),
                        [Zone::Battlefield] | [Zone::Graveyard]
                    ) || self.mana_value.is_some()
                        || !self.any_of.is_empty()
                    {
                        return Err(invalid_predicate(
                            "announced X needs one public target zone and no other mana value bound",
                        ));
                    }
                }
                TargetPredicateFilter::Monocolored => {
                    if !matches!(
                        self.zones.as_slice(),
                        [Zone::Battlefield] | [Zone::Graveyard]
                    ) || self.minimum_color_count.is_some()
                        || self.colorless.is_some()
                    {
                        return Err(invalid_predicate(
                            "monocolored requires a single public object zone",
                        ));
                    }
                }
                TargetPredicateFilter::AuraOnLand
                | TargetPredicateFilter::AuraOnCreature
                | TargetPredicateFilter::AuraOnControlledCreature => {
                    if self.zones != [Zone::Battlefield]
                        || self.types_any != [CardType::Enchantment]
                        || self.subtypes_any.len() != 1
                        || self.subtypes_any[0] != "aura"
                    {
                        return Err(invalid_predicate(
                            "Aura attachment requires a battlefield Aura",
                        ));
                    }
                }
                TargetPredicateFilter::ControllerControlsIsland
                | TargetPredicateFilter::ControllerThreePirateDamageThisTurn
                | TargetPredicateFilter::HasActivatedTapCost
                | TargetPredicateFilter::PowerAtMostActorIslands
                | TargetPredicateFilter::TotalPowerAndToughnessAtMost(_) => {
                    if self.zones.as_slice() != [Zone::Battlefield] {
                        return Err(invalid_predicate(
                            "battlefield target_predicate requires an exact battlefield zone scope",
                        ));
                    }
                }
                TargetPredicateFilter::CurrentTurnBattlefieldArrival
                | TargetPredicateFilter::CyclingPermanentCard => {
                    if self.zones != [Zone::Graveyard] {
                        return Err(invalid_predicate(
                            "cycling permanent requires graveyard scope",
                        ));
                    }
                }
                TargetPredicateFilter::SourceChosenTypeGraveyardCreature => {
                    if *self != Self::source_chosen_type_graveyard_creature() {
                        return Err(invalid_predicate(
                            "chosen type requires an exact own-graveyard creature target",
                        ));
                    }
                }
                TargetPredicateFilter::ManaValueLessThanDeathOccurrence => {
                    if *self != Self::below_death_mana_creature() {
                        return Err(invalid_predicate(
                            "death mana bound requires an exact graveyard creature domain",
                        ));
                    }
                }
                TargetPredicateFilter::ManaValueAtMostSelfEntrySpent => {
                    if *self != Self::self_entry_spent_graveyard_card() {
                        return Err(invalid_predicate(
                            "entry-spent bound requires a noncreature nonland permanent card",
                        ));
                    }
                }
                TargetPredicateFilter::OwnedExiledFlashbackCard => {
                    if *self != Self::owned_exiled_flashback_card() {
                        return Err(invalid_predicate(
                            "flashback exile target requires its exact owner and zone",
                        ));
                    }
                }
                TargetPredicateFilter::SharedCreatureType => {
                    if *self
                        != (Self {
                            zones: vec![Zone::Graveyard],
                            types_any: vec![CardType::Creature],
                            target_predicate: Some(filter),
                            ..Default::default()
                        })
                    {
                        return Err(invalid_predicate(
                            "shared type requires a graveyard creature",
                        ));
                    }
                }
                TargetPredicateFilter::CurrentTurnMilled
                | TargetPredicateFilter::CurrentTurnLibraryArrival => {
                    if self.zones.as_slice() != [Zone::Graveyard] {
                        return Err(invalid_predicate(
                            "graveyard target_predicate requires an exact graveyard zone scope",
                        ));
                    }
                }
            }
        }
        if self
            .literal_name
            .as_deref()
            .is_some_and(|name| name.is_empty() || name.trim() != name)
        {
            return Err(invalid_predicate(
                "Invalid literal_name in object predicate",
            ));
        }
        if self.is_source_attached_object == Some(true) && self.exclude_attached_object {
            return Err(invalid_predicate(
                "is_source_attached_object conflicts with exclude_attached_object in object predicate",
            ));
        }
        if self.is_source_attached_object == Some(true) && self.is_source {
            return Err(invalid_predicate(
                "is_source_attached_object conflicts with is_source in object predicate",
            ));
        }
        if !unique(&self.types_all)
            || !unique(&self.types_any)
            || !unique(&self.types_none)
            || has_overlap(&self.types_none, &self.types_all)
        {
            return Err(invalid_predicate(
                "Invalid card type qualifiers in object predicate",
            ));
        }
        self.kindred.validate()?;

        if self.tapped.is_some() && self.zones.as_slice() != [Zone::Battlefield] {
            return Err(invalid_predicate(
                "tapped filter requires an exact battlefield zone scope",
            ));
        }
        if self.combat_state.is_some() && self.zones.as_slice() != [Zone::Battlefield] {
            return Err(invalid_predicate(
                "combat_state filter requires an exact battlefield zone scope",
            ));
        }
        if self.include_phased_out && !self.zones.contains(&Zone::Battlefield) {
            return Err(invalid_predicate(
                "include_phased_out requires the battlefield zone scope",
            ));
        }
        if self.controlled_by_nonowner && self.zones.as_slice() != [Zone::Battlefield] {
            return Err(invalid_predicate(
                "controlled_by_nonowner requires an exact battlefield zone scope",
            ));
        }

        if !validate_normalized_strings(&self.subtypes_all)
            || !validate_normalized_strings(&self.subtypes_any)
            || !validate_normalized_strings(&self.subtypes_none)
            || has_overlap(&self.subtypes_all, &self.subtypes_none)
        {
            return Err(invalid_predicate(
                "Invalid subtype qualifiers in object predicate",
            ));
        }

        if !validate_normalized_strings(&self.supertypes_all)
            || !validate_normalized_strings(&self.supertypes_none)
            || has_overlap(&self.supertypes_all, &self.supertypes_none)
            || (self.legendary == Some(false)
                && self.supertypes_all.iter().any(|s| s == "legendary"))
            || (self.legendary == Some(true)
                && self.supertypes_none.iter().any(|s| s == "legendary"))
        {
            return Err(invalid_predicate(
                "Invalid supertype qualifiers in object predicate",
            ));
        }

        if !unique(&self.colors_all)
            || !unique(&self.colors_any)
            || !unique(&self.colors_none)
            || self.colors_all.contains(&ManaColor::Colorless)
            || self.colors_any.contains(&ManaColor::Colorless)
            || self.colors_none.contains(&ManaColor::Colorless)
            || has_overlap(&self.colors_all, &self.colors_none)
        {
            return Err(invalid_predicate(
                "Invalid color qualifiers in object predicate",
            ));
        }
        if self.colorless == Some(true)
            && (!self.colors_all.is_empty()
                || !self.colors_any.is_empty()
                || self.minimum_color_count.is_some())
        {
            return Err(invalid_predicate(
                "colorless predicate conflicts with required color qualifiers",
            ));
        }
        if let Some(min_colors) = self.minimum_color_count {
            let max_possible = 5usize.saturating_sub(self.colors_none.len());
            if !(1..=5).contains(&min_colors) || usize::from(min_colors) > max_possible {
                return Err(invalid_predicate(
                    "Invalid minimum_color_count in object predicate",
                ));
            }
        }

        if !unique(&self.keywords_all)
            || !unique(&self.keywords_none)
            || has_overlap(&self.keywords_all, &self.keywords_none)
        {
            return Err(invalid_predicate(
                "Invalid keyword qualifiers in object predicate",
            ));
        }

        if self.counter_absence.as_ref().is_some_and(|name| {
            !is_normalized_token(name) || self.zones.as_slice() != [Zone::Battlefield]
        }) {
            return Err(invalid_predicate(
                "Invalid counter absence in object predicate",
            ));
        }

        if let Some(state_pred) = &self.state_predicate {
            state_pred.validate(&self.zones)?;
            if let (Some(direct), Some(nested)) = (
                self.counter_absence.as_deref(),
                state_pred.counter_absence.as_deref(),
            ) && direct != nested
            {
                return Err(invalid_predicate(
                    "conflicting counter_absence values in object predicate",
                ));
            }
            if let (Some(direct_absent), Some(nested_min)) = (
                self.counter_absence.as_deref(),
                state_pred.counter_minimum.as_ref(),
            ) && direct_absent == nested_min.counter_name
            {
                return Err(invalid_predicate(
                    "conflicting counter_absence and counter_minimum in object predicate",
                ));
            }
        }

        if !self.any_of.is_empty() {
            if !allow_any_of || self.any_of.len() > MAX_ANY_OF_BRANCHES {
                return Err(invalid_predicate(
                    "any_of must be flat and bounded to MAX_ANY_OF_BRANCHES",
                ));
            }
            for branch in &self.any_of {
                branch.validate_inner(false)?;
                if branch.zones.iter().any(|zone| !self.zones.contains(zone)) {
                    return Err(invalid_predicate(
                        "any_of branch zones must be within parent predicate zones",
                    ));
                }
            }
        }

        Ok(())
    }

    pub fn validate(&self) -> Result<(), Error> {
        self.validate_inner(true)
    }

    pub fn requires_v4(&self) -> bool {
        !self.types_none.is_empty()
            || self.mana_value.is_some()
            || self.any_of.iter().any(Self::requires_v4)
    }

    pub fn requires_v5(&self) -> bool {
        self.token.is_some()
            || !self.keywords_all.is_empty()
            || self.any_of.iter().any(Self::requires_v5)
    }

    pub fn requires_v6(&self) -> bool {
        self.controller_seat.is_some()
            || self.owner.is_some()
            || !self.excluded_controllers.is_empty()
            || self.types_all.contains(&CardType::Kindred)
            || self.types_any.contains(&CardType::Kindred)
            || self.types_none.contains(&CardType::Kindred)
            || !self.kindred.is_empty()
            || !self.subtypes_all.is_empty()
            || !self.subtypes_none.is_empty()
            || !self.supertypes_all.is_empty()
            || !self.supertypes_none.is_empty()
            || !self.colors_any.is_empty()
            || !self.colors_none.is_empty()
            || self.colorless.is_some()
            || self.minimum_color_count.is_some()
            || self
                .keywords_all
                .iter()
                .any(|keyword| keyword.requires_v6())
            || !self.keywords_none.is_empty()
            || self.commander.is_some()
            || self.tapped.is_some()
            || self.combat_state.is_some()
            || self.include_phased_out
            || self.known_to_actor.is_some()
            || self.controlled_by_nonowner
            || self.counter_absence.is_some()
            || self.state_predicate.is_some()
            || !self.any_of.is_empty()
            || self.is_source
            || self.exclude_attached_object
            || self.is_source_attached_object.is_some()
            || self.damage_history.is_some()
            || self.target_predicate.is_some()
            || self.literal_name.is_some()
            || self.toughness.is_some()
            || self.equal_power_toughness
            || matches!(
                self.power,
                Some(PowerBound::GreaterThanSource | PowerBound::LessThanSource)
            )
            || matches!(
                self.mana_value,
                Some(ManaValueFilter::AtMostSourcePower | ManaValueFilter::LessThanSourcePower)
            )
    }

    pub fn needs_completed_facts(&self) -> bool {
        self.power.is_some()
            || self.toughness.is_some()
            || self.equal_power_toughness
            || matches!(
                self.mana_value,
                Some(ManaValueFilter::AtMostSourcePower | ManaValueFilter::LessThanSourcePower)
            )
            || !self.keywords_all.is_empty()
            || !self.keywords_none.is_empty()
            || self.any_of.iter().any(Self::needs_completed_facts)
    }

    pub fn matches_stable(
        &self,
        subject: &PredicateSubject<'_>,
        context: PredicateMatchContext,
    ) -> bool {
        if !self.zones.is_empty() && !self.zones.contains(&subject.zone) {
            return false;
        }
        if self.is_source && context.source != Some(subject.reference) {
            return false;
        }
        if self.exclude_source && context.source == Some(subject.reference) {
            return false;
        }
        // Fail closed until `PredicateSubject` carries attachment/combat/damage-history/name facts.
        if self.exclude_attached_object
            || self.is_source_attached_object.is_some()
            || self.combat_state.is_some()
            || self.damage_history.is_some()
            || self.target_predicate.is_some()
            || self.literal_name.is_some()
        {
            return false;
        }
        if !self
            .controller
            .matches(context.controller, subject.controller)
        {
            return false;
        }
        if let Some(binding) = self.controller_seat {
            let matched = match binding {
                ControllerSeatBinding::TargetPlayer => {
                    context.target_player == Some(subject.controller)
                }
                ControllerSeatBinding::ContextPlayer => subject.controller == context.controller,
                // Fail closed until `PredicateMatchContext` carries `defending_player`.
                ControllerSeatBinding::DefendingPlayer => false,
            };
            if !matched {
                return false;
            }
        }
        if let Some(owner_rel) = self.owner
            && !subject.owner.is_some_and(|owner| {
                owner_rel.matches(
                    context.controller,
                    context.source_owner,
                    context.target_player,
                    owner,
                )
            })
        {
            return false;
        }
        if self.excluded_controllers.iter().any(|relation| {
            relation.matches(
                context.controller,
                context.source_owner,
                context.target_player,
                subject.controller,
            )
        }) {
            return false;
        }
        if self.controlled_by_nonowner
            && !subject
                .owner
                .is_some_and(|owner| owner != subject.controller)
        {
            return false;
        }
        if !self.include_phased_out && subject.phased_out == Some(true) {
            return false;
        }
        if !self.types_all.iter().all(|req| subject.types.contains(req))
            || self
                .types_none
                .iter()
                .any(|exc| subject.types.contains(exc))
        {
            return false;
        }
        let types_any_matched = self.types_any.iter().any(|opt| subject.types.contains(opt));
        let is_kindred = subject.is_kindred || subject.types.contains(&CardType::Kindred);
        if !self
            .kindred
            .matches_types(is_kindred, types_any_matched, self.types_any.is_empty())
        {
            return false;
        }
        if !self.subtypes_all.iter().all(|req| subject.has_subtype(req))
            || (!self.subtypes_any.is_empty()
                && !self.subtypes_any.iter().any(|opt| subject.has_subtype(opt)))
            || self
                .subtypes_none
                .iter()
                .any(|exc| subject.has_subtype(exc))
        {
            return false;
        }
        if !self
            .supertypes_all
            .iter()
            .all(|req| subject.has_supertype(req))
            || self
                .supertypes_none
                .iter()
                .any(|exc| subject.has_supertype(exc))
        {
            return false;
        }
        if !self.colors_all.iter().all(|req| subject.has_color(*req))
            || (!self.colors_any.is_empty()
                && !self.colors_any.iter().any(|opt| subject.has_color(*opt)))
            || self.colors_none.iter().any(|exc| subject.has_color(*exc))
        {
            return false;
        }
        let color_count = subject.distinct_color_count();
        if self
            .colorless
            .is_some_and(|required| required != (color_count == 0))
            || self
                .minimum_color_count
                .is_some_and(|min| color_count < usize::from(min))
        {
            return false;
        }
        if self.legendary.is_some_and(|req| req != subject.legendary)
            || self
                .commander
                .is_some_and(|req| subject.commander != Some(req))
            || self.token.is_some_and(|req| subject.token != Some(req))
            || self.tapped.is_some_and(|req| subject.tapped != Some(req))
            || self
                .known_to_actor
                .is_some_and(|req| subject.known_to_actor != Some(req))
        {
            return false;
        }
        if self.mana_value.is_some_and(|filter| {
            !subject
                .mana_value
                .is_some_and(|actual| filter.matches(actual))
        }) {
            return false;
        }
        if let Some(name) = self.counter_absence.as_deref()
            && !subject
                .state
                .counters
                .is_some_and(|counters| counters.get(name).copied().unwrap_or(0) == 0)
        {
            return false;
        }
        if let Some(state_pred) = &self.state_predicate
            && !state_pred.matches(subject.state)
        {
            return false;
        }
        if !self.any_of.is_empty()
            && !self
                .any_of
                .iter()
                .any(|branch| branch.matches_stable(subject, context))
        {
            return false;
        }
        true
    }

    pub fn matches_completed(&self, subject: &PredicateSubject<'_>) -> bool {
        if let Some(bound) = self.power
            && !subject.power.is_some_and(|actual| bound.matches(actual))
        {
            return false;
        }
        // Fail closed until `PredicateSubject` carries toughness.
        if self.toughness.is_some() || self.equal_power_toughness {
            return false;
        }
        if !self
            .keywords_all
            .iter()
            .all(|required| subject.keywords.contains(required))
            || self
                .keywords_none
                .iter()
                .any(|excluded| subject.keywords.contains(excluded))
        {
            return false;
        }
        true
    }

    pub fn matches(&self, subject: &PredicateSubject<'_>, context: PredicateMatchContext) -> bool {
        if !self.any_of.is_empty()
            && !self
                .any_of
                .iter()
                .any(|branch| branch.matches(subject, context))
        {
            return false;
        }
        self.matches_stable(subject, context) && self.matches_completed(subject)
    }
}

/// Caller-supplied actor/source context for `ObjectPredicate::matches`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct PredicateMatchContext {
    pub controller: SeatId,
    pub source: Option<ObjectRef>,
    pub source_owner: Option<SeatId>,
    pub target_player: Option<SeatId>,
}

/// Typed object facts evaluated directly by `ObjectPredicate::matches`.
#[derive(Clone, Copy, Debug)]
pub struct PredicateSubject<'a> {
    pub reference: ObjectRef,
    pub zone: Zone,
    pub controller: SeatId,
    pub owner: Option<SeatId>,
    pub types: &'a [CardType],
    pub is_kindred: bool,
    pub subtypes: &'a [String],
    pub supertypes: &'a [String],
    pub colors: &'a [ManaColor],
    pub keywords: &'a [Keyword],
    pub legendary: bool,
    pub commander: Option<bool>,
    pub token: Option<bool>,
    pub tapped: Option<bool>,
    pub phased_out: Option<bool>,
    pub known_to_actor: Option<bool>,
    pub power: Option<i32>,
    pub mana_value: Option<u32>,
    pub state: ObjectStateFacts<'a>,
}

impl<'a> PredicateSubject<'a> {
    fn has_subtype(&self, expected: &str) -> bool {
        self.subtypes
            .iter()
            .any(|subtype| subtype.eq_ignore_ascii_case(expected))
    }

    fn has_supertype(&self, expected: &str) -> bool {
        if expected.eq_ignore_ascii_case("legendary") && self.legendary {
            return true;
        }
        self.supertypes
            .iter()
            .any(|supertype| supertype.eq_ignore_ascii_case(expected))
    }

    fn has_color(&self, color: ManaColor) -> bool {
        color != ManaColor::Colorless && self.colors.contains(&color)
    }

    fn distinct_color_count(&self) -> usize {
        ManaColor::ALL
            .into_iter()
            .filter(|color| *color != ManaColor::Colorless && self.colors.contains(color))
            .count()
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use np_game_types::identity::ObjectId;

    #[test]
    fn counter_absence_requires_v6_and_normalized_battlefield_name() {
        let valid = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            counter_absence: Some("fate".into()),
            ..ObjectPredicate::default()
        };
        assert!(valid.validate().is_ok());
        assert!(valid.requires_v6());
        assert!(!valid.requires_v4());
        assert!(!valid.requires_v5());
        assert!(!valid.needs_completed_facts());

        let wrong_zone = ObjectPredicate {
            zones: vec![Zone::Graveyard],
            counter_absence: Some("fate".into()),
            ..ObjectPredicate::default()
        };
        assert!(wrong_zone.validate().is_err());

        for bad in ["", " Fate", "Fate"] {
            let pred = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                counter_absence: Some(bad.into()),
                ..ObjectPredicate::default()
            };
            assert!(pred.validate().is_err(), "{bad:?} should be rejected");
        }
    }

    #[test]
    fn legacy_v4_json_deserializes_and_omits_default_new_fields() {
        let legacy = r#"{
            "zones": ["battlefield"],
            "controller": "context_controller",
            "types_all": ["creature"],
            "types_any": [],
            "types_none": ["artifact"],
            "subtypes_any": ["elf"],
            "colors_all": ["green"],
            "legendary": true,
            "power": null,
            "mana_value": {"at_most": 3},
            "exclude_source": false
        }"#;
        let parsed: ObjectPredicate = serde_json::from_str(legacy).unwrap();
        assert!(parsed.validate().is_ok());
        assert!(parsed.requires_v4());
        assert!(!parsed.requires_v5());
        assert!(!parsed.requires_v6());
        let encoded = serde_json::to_value(&parsed).unwrap();
        let obj = encoded.as_object().unwrap();
        for omitted in [
            "controller_seat",
            "owner",
            "excluded_controllers",
            "kindred",
            "commander",
            "tapped",
            "combat_state",
            "include_phased_out",
            "known_to_actor",
            "controlled_by_nonowner",
            "subtypes_all",
            "subtypes_none",
            "supertypes_all",
            "supertypes_none",
            "colors_any",
            "colors_none",
            "colorless",
            "minimum_color_count",
            "keywords_none",
            "state_predicate",
            "any_of",
            "is_source",
            "exclude_attached_object",
            "is_source_attached_object",
            "damage_history",
            "target_predicate",
            "literal_name",
            "toughness",
            "equal_power_toughness",
        ] {
            assert!(!obj.contains_key(omitted), "{omitted} should be omitted");
        }
    }

    #[test]
    fn owner_and_excluded_controllers_validate_strictly() {
        let valid = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::Opponent,
            owner: Some(SeatRelation::ContextController),
            excluded_controllers: vec![SeatRelation::TargetPlayer],
            ..ObjectPredicate::default()
        };
        assert!(valid.validate().is_ok());
        assert!(valid.requires_v6());

        let any_owner = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            owner: Some(SeatRelation::Any),
            ..ObjectPredicate::default()
        };
        assert!(any_owner.validate().is_err());

        let contradictory = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            excluded_controllers: vec![SeatRelation::ContextController],
            ..ObjectPredicate::default()
        };
        assert!(contradictory.validate().is_err());
    }

    #[test]
    fn kindred_colors_keywords_and_state_predicate_invariants() {
        let kindred = ObjectPredicate {
            zones: vec![Zone::Graveyard],
            kindred: KindredTypeFilter {
                required: true,
                allowed_in_any: false,
                excluded: false,
            },
            ..ObjectPredicate::default()
        };
        assert!(kindred.validate().is_ok());
        assert!(kindred.requires_v6());

        let bad_kindred = ObjectPredicate {
            zones: vec![Zone::Graveyard],
            kindred: KindredTypeFilter {
                required: true,
                allowed_in_any: false,
                excluded: true,
            },
            ..ObjectPredicate::default()
        };
        assert!(bad_kindred.validate().is_err());

        let colorless_conflict = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            colorless: Some(true),
            colors_any: vec![ManaColor::Red],
            ..ObjectPredicate::default()
        };
        assert!(colorless_conflict.validate().is_err());

        let impossible_min_colors = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            colors_none: vec![ManaColor::White, ManaColor::Blue, ManaColor::Black],
            minimum_color_count: Some(3),
            ..ObjectPredicate::default()
        };
        assert!(impossible_min_colors.validate().is_err());

        let kw_none = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            keywords_none: vec![Keyword::Flying],
            ..ObjectPredicate::default()
        };
        assert!(kw_none.validate().is_ok());
        assert!(kw_none.requires_v6());
        assert!(kw_none.needs_completed_facts());

        let state_ok = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            state_predicate: Some(ObjectStatePredicate {
                equipped: Some(true),
                goaded: Some(false),
                has_any_counter: Some(true),
                ..ObjectStatePredicate::default()
            }),
            ..ObjectPredicate::default()
        };
        assert!(state_ok.validate().is_ok());
        assert!(state_ok.requires_v6());

        let empty_state = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            state_predicate: Some(ObjectStatePredicate::default()),
            ..ObjectPredicate::default()
        };
        assert!(empty_state.validate().is_err());
    }

    #[test]
    fn any_of_is_bounded_flat_and_propagates_requirements() {
        let branch = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            keywords_all: vec![Keyword::Flying],
            ..ObjectPredicate::default()
        };
        let union = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            any_of: vec![branch.clone()],
            ..ObjectPredicate::default()
        };
        assert!(union.validate().is_ok());
        assert!(union.requires_v5());
        assert!(union.requires_v6());
        assert!(union.needs_completed_facts());

        let nested = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            any_of: vec![union],
            ..ObjectPredicate::default()
        };
        assert!(nested.validate().is_err());

        let too_many = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            any_of: vec![branch; MAX_ANY_OF_BRANCHES + 1],
            ..ObjectPredicate::default()
        };
        assert!(too_many.validate().is_err());

        let out_of_scope = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            any_of: vec![ObjectPredicate {
                zones: vec![Zone::Graveyard],
                ..ObjectPredicate::default()
            }],
            ..ObjectPredicate::default()
        };
        assert!(out_of_scope.validate().is_err());
    }

    #[test]
    fn predicate_matches_kindred_state_owner_and_any_of() {
        let mut counters = BTreeMap::new();
        counters.insert("+1/+1".into(), 1);
        let subject = PredicateSubject {
            reference: ObjectRef {
                id: ObjectId(1),
                incarnation: 1,
            },
            zone: Zone::Battlefield,
            controller: SeatId(1),
            owner: Some(SeatId(0)),
            types: &[CardType::Instant],
            is_kindred: true,
            subtypes: &["elf".into()],
            supertypes: &[],
            colors: &[ManaColor::Green],
            keywords: &[Keyword::Flying],
            legendary: false,
            commander: Some(false),
            token: Some(false),
            tapped: Some(false),
            phased_out: Some(false),
            known_to_actor: Some(true),
            power: Some(3),
            mana_value: Some(2),
            state: ObjectStateFacts {
                equipped: Some(true),
                enchanted: Some(false),
                goaded: Some(false),
                modified: None,
                monstrous: None,
                face_down: None,
                suspended: None,
                entered_this_turn: Some(true),
                counters: Some(&counters),
            },
        };
        let ctx = PredicateMatchContext {
            controller: SeatId(0),
            source: None,
            source_owner: Some(SeatId(0)),
            target_player: None,
        };
        let predicate = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::Opponent,
            owner: Some(SeatRelation::ContextController),
            types_any: vec![CardType::Creature],
            kindred: KindredTypeFilter {
                required: true,
                allowed_in_any: true,
                excluded: false,
            },
            controlled_by_nonowner: true,
            colorless: Some(false),
            minimum_color_count: Some(1),
            power: Some(PowerBound::AtLeast(3)),
            state_predicate: Some(ObjectStatePredicate {
                equipped: Some(true),
                has_any_counter: Some(true),
                counter_absence: Some("stun".into()),
                ..ObjectStatePredicate::default()
            }),
            ..ObjectPredicate::default()
        };
        assert!(predicate.validate().is_ok());
        assert!(predicate.matches(&subject, ctx));

        let excluded_kindred = ObjectPredicate {
            kindred: KindredTypeFilter {
                excluded: true,
                ..KindredTypeFilter::default()
            },
            ..predicate
        };
        assert!(!excluded_kindred.matches(&subject, ctx));
    }

    #[test]
    fn combat_state_validates_requires_v6_and_roundtrips_snake_case() {
        let all_variants = [
            (CombatStateFilter::Attacking, "attacking"),
            (CombatStateFilter::Blocking, "blocking"),
            (
                CombatStateFilter::AttackingOrBlocking,
                "attacking_or_blocking",
            ),
            (CombatStateFilter::Nonattacking, "nonattacking"),
            (CombatStateFilter::AttackingAlone, "attacking_alone"),
            (CombatStateFilter::UnblockedAttacking, "unblocked_attacking"),
            (CombatStateFilter::BlockedAttacking, "blocked_attacking"),
            (CombatStateFilter::BlockingSource, "blocking_source"),
            (CombatStateFilter::BlockedBySource, "blocked_by_source"),
            (
                CombatStateFilter::BlockingOrBlockedBySource,
                "blocking_or_blocked_by_source",
            ),
            (CombatStateFilter::AttackingActor, "attacking_actor"),
            (
                CombatStateFilter::AttackingActorOrPlaneswalker,
                "attacking_actor_or_planeswalker",
            ),
            (CombatStateFilter::BlockingOrTapped, "blocking_or_tapped"),
            (CombatStateFilter::AttackingOrTapped, "attacking_or_tapped"),
        ];
        for (variant, expected_wire) in all_variants {
            let pred = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                combat_state: Some(variant),
                ..ObjectPredicate::default()
            };
            assert!(pred.validate().is_ok());
            assert!(pred.requires_v6());
            assert!(!pred.requires_v4());
            assert!(!pred.requires_v5());
            let encoded = serde_json::to_value(&pred).unwrap();
            assert_eq!(encoded["combat_state"], expected_wire);
            let decoded: ObjectPredicate = serde_json::from_value(encoded).unwrap();
            assert_eq!(decoded, pred);
        }

        let wrong_zone = ObjectPredicate {
            zones: vec![Zone::Graveyard],
            combat_state: Some(CombatStateFilter::Attacking),
            ..ObjectPredicate::default()
        };
        assert!(wrong_zone.validate().is_err());

        let subject = PredicateSubject {
            reference: ObjectRef {
                id: ObjectId(1),
                incarnation: 1,
            },
            zone: Zone::Battlefield,
            controller: SeatId(0),
            owner: Some(SeatId(0)),
            types: &[CardType::Creature],
            is_kindred: false,
            subtypes: &[],
            supertypes: &[],
            colors: &[],
            keywords: &[],
            legendary: false,
            commander: Some(false),
            token: Some(false),
            tapped: Some(false),
            phased_out: Some(false),
            known_to_actor: Some(true),
            power: Some(2),
            mana_value: Some(2),
            state: ObjectStateFacts::default(),
        };
        let ctx = PredicateMatchContext {
            controller: SeatId(0),
            source: None,
            source_owner: Some(SeatId(0)),
            target_player: None,
        };
        let pred = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            combat_state: Some(CombatStateFilter::Attacking),
            ..ObjectPredicate::default()
        };
        assert!(!pred.matches(&subject, ctx));
    }

    #[test]
    fn counter_minimum_validates_matches_and_omits_when_none() {
        let legacy_state: ObjectStatePredicate =
            serde_json::from_str(r#"{"equipped": true}"#).unwrap();
        assert!(legacy_state.counter_minimum.is_none());
        let encoded_legacy = serde_json::to_value(&legacy_state).unwrap();
        assert!(
            !encoded_legacy
                .as_object()
                .unwrap()
                .contains_key("counter_minimum")
        );

        let pred = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            state_predicate: Some(ObjectStatePredicate {
                counter_minimum: Some(CounterMinimumFilter {
                    counter_name: "+1/+1".into(),
                    minimum: 2,
                }),
                ..ObjectStatePredicate::default()
            }),
            ..ObjectPredicate::default()
        };
        assert!(pred.validate().is_ok());
        assert!(pred.requires_v6());
        let encoded = serde_json::to_value(&pred).unwrap();
        assert_eq!(
            encoded["state_predicate"]["counter_minimum"],
            serde_json::json!({"counter_name": "+1/+1", "minimum": 2})
        );
        let decoded: ObjectPredicate = serde_json::from_value(encoded).unwrap();
        assert_eq!(decoded, pred);

        let mut counters = BTreeMap::new();
        counters.insert("+1/+1".into(), 1);
        let state_pred = pred.state_predicate.as_ref().unwrap();
        assert!(!state_pred.matches(ObjectStateFacts::default()));
        assert!(!state_pred.matches(ObjectStateFacts {
            counters: Some(&counters),
            ..ObjectStateFacts::default()
        }));
        counters.insert("+1/+1".into(), 2);
        assert!(state_pred.matches(ObjectStateFacts {
            counters: Some(&counters),
            ..ObjectStateFacts::default()
        }));

        for (bad_name, bad_min) in [("", 1), (" +1/+1", 1), ("Charge", 1), ("+1/+1", 0)] {
            let invalid = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                state_predicate: Some(ObjectStatePredicate {
                    counter_minimum: Some(CounterMinimumFilter {
                        counter_name: bad_name.into(),
                        minimum: bad_min,
                    }),
                    ..ObjectStatePredicate::default()
                }),
                ..ObjectPredicate::default()
            };
            assert!(
                invalid.validate().is_err(),
                "{bad_name:?}/{bad_min} should fail"
            );
        }

        let wrong_zone = ObjectPredicate {
            zones: vec![Zone::Graveyard],
            state_predicate: pred.state_predicate.clone(),
            ..ObjectPredicate::default()
        };
        assert!(wrong_zone.validate().is_err());

        let conflict_nested = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            state_predicate: Some(ObjectStatePredicate {
                counter_absence: Some("+1/+1".into()),
                counter_minimum: Some(CounterMinimumFilter {
                    counter_name: "+1/+1".into(),
                    minimum: 1,
                }),
                ..ObjectStatePredicate::default()
            }),
            ..ObjectPredicate::default()
        };
        assert!(conflict_nested.validate().is_err());

        let conflict_direct = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            counter_absence: Some("+1/+1".into()),
            state_predicate: pred.state_predicate.clone(),
            ..ObjectPredicate::default()
        };
        assert!(conflict_direct.validate().is_err());

        let conflict_has_any = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            state_predicate: Some(ObjectStatePredicate {
                has_any_counter: Some(false),
                counter_minimum: Some(CounterMinimumFilter {
                    counter_name: "+1/+1".into(),
                    minimum: 1,
                }),
                ..ObjectStatePredicate::default()
            }),
            ..ObjectPredicate::default()
        };
        assert!(conflict_has_any.validate().is_err());
    }

    #[test]
    fn exclude_attached_object_requires_v6_and_omits_when_false() {
        let default_pred = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            ..ObjectPredicate::default()
        };
        assert!(!default_pred.exclude_attached_object);
        assert!(!default_pred.requires_v6());
        let encoded_default = serde_json::to_value(&default_pred).unwrap();
        assert!(
            !encoded_default
                .as_object()
                .unwrap()
                .contains_key("exclude_attached_object")
        );

        let pred = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            exclude_attached_object: true,
            ..ObjectPredicate::default()
        };
        assert!(pred.validate().is_ok());
        assert!(pred.requires_v6());
        assert!(!pred.requires_v4());
        assert!(!pred.requires_v5());
        let encoded = serde_json::to_value(&pred).unwrap();
        assert_eq!(encoded["exclude_attached_object"], true);
        let decoded: ObjectPredicate = serde_json::from_value(encoded).unwrap();
        assert_eq!(decoded, pred);

        let subject = PredicateSubject {
            reference: ObjectRef {
                id: ObjectId(1),
                incarnation: 1,
            },
            zone: Zone::Battlefield,
            controller: SeatId(0),
            owner: Some(SeatId(0)),
            types: &[CardType::Creature],
            is_kindred: false,
            subtypes: &[],
            supertypes: &[],
            colors: &[],
            keywords: &[],
            legendary: false,
            commander: Some(false),
            token: Some(false),
            tapped: Some(false),
            phased_out: Some(false),
            known_to_actor: Some(true),
            power: Some(2),
            mana_value: Some(2),
            state: ObjectStateFacts::default(),
        };
        let ctx = PredicateMatchContext {
            controller: SeatId(0),
            source: None,
            source_owner: Some(SeatId(0)),
            target_player: None,
        };
        assert!(!pred.matches(&subject, ctx));
    }

    #[test]
    fn state_predicate_modified_monstrous_face_down_round_trip_and_match() {
        let legacy: ObjectStatePredicate = serde_json::from_str(r#"{"equipped": true}"#).unwrap();
        assert!(legacy.modified.is_none());
        assert!(legacy.monstrous.is_none());
        assert!(legacy.face_down.is_none());
        let encoded_legacy = serde_json::to_value(&legacy).unwrap();
        let obj = encoded_legacy.as_object().unwrap();
        assert!(!obj.contains_key("modified"));
        assert!(!obj.contains_key("monstrous"));
        assert!(!obj.contains_key("face_down"));

        let state_pred = ObjectStatePredicate {
            modified: Some(true),
            monstrous: Some(false),
            face_down: Some(true),
            ..ObjectStatePredicate::default()
        };
        assert!(!state_pred.is_empty());
        assert!(state_pred.validate(&[Zone::Battlefield]).is_ok());
        assert!(state_pred.validate(&[Zone::Graveyard]).is_err());

        let encoded = serde_json::to_value(&state_pred).unwrap();
        let decoded: ObjectStatePredicate = serde_json::from_value(encoded).unwrap();
        assert_eq!(decoded, state_pred);

        // Fails closed when live facts are None.
        assert!(!state_pred.matches(ObjectStateFacts::default()));
        assert!(!state_pred.matches(ObjectStateFacts {
            modified: Some(true),
            monstrous: Some(false),
            face_down: None,
            ..ObjectStateFacts::default()
        }));
        assert!(state_pred.matches(ObjectStateFacts {
            modified: Some(true),
            monstrous: Some(false),
            face_down: Some(true),
            ..ObjectStateFacts::default()
        }));
    }

    #[test]
    fn is_source_validates_roundtrips_and_allows_any_of() {
        let default_pred = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            ..ObjectPredicate::default()
        };
        assert!(!default_pred.is_source);
        assert!(!default_pred.requires_v6());
        let encoded_default = serde_json::to_value(&default_pred).unwrap();
        assert!(
            !encoded_default
                .as_object()
                .unwrap()
                .contains_key("is_source")
        );

        let self_pred = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            is_source: true,
            ..ObjectPredicate::default()
        };
        assert!(self_pred.validate().is_ok());
        assert!(self_pred.requires_v6());
        assert!(!self_pred.requires_v4());
        assert!(!self_pred.requires_v5());
        let encoded = serde_json::to_value(&self_pred).unwrap();
        assert_eq!(encoded["is_source"], true);
        let decoded: ObjectPredicate = serde_json::from_value(encoded).unwrap();
        assert_eq!(decoded, self_pred);

        let conflict = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            is_source: true,
            exclude_source: true,
            ..ObjectPredicate::default()
        };
        assert!(conflict.validate().is_err());

        let conflict_branch = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            any_of: vec![conflict],
            ..ObjectPredicate::default()
        };
        assert!(conflict_branch.validate().is_err());

        let ally_union = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            any_of: vec![
                self_pred.clone(),
                ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    subtypes_all: vec!["ally".into()],
                    ..ObjectPredicate::default()
                },
            ],
            ..ObjectPredicate::default()
        };
        assert!(ally_union.validate().is_ok());
        assert!(ally_union.requires_v6());

        let self_ref = ObjectRef {
            id: ObjectId(10),
            incarnation: 1,
        };
        let ally_ref = ObjectRef {
            id: ObjectId(11),
            incarnation: 1,
        };
        let other_ref = ObjectRef {
            id: ObjectId(12),
            incarnation: 1,
        };
        fn make_subject<'a>(reference: ObjectRef, subtypes: &'a [String]) -> PredicateSubject<'a> {
            PredicateSubject {
                reference,
                zone: Zone::Battlefield,
                controller: SeatId(0),
                owner: Some(SeatId(0)),
                types: &[CardType::Creature],
                is_kindred: false,
                subtypes,
                supertypes: &[],
                colors: &[],
                keywords: &[],
                legendary: false,
                commander: Some(false),
                token: Some(false),
                tapped: Some(false),
                phased_out: Some(false),
                known_to_actor: Some(true),
                power: Some(2),
                mana_value: Some(2),
                state: ObjectStateFacts::default(),
            }
        }
        let ally_subtypes = ["ally".into()];
        let self_subject = make_subject(self_ref, &[]);
        let ally_subject = make_subject(ally_ref, &ally_subtypes);
        let other_subject = make_subject(other_ref, &[]);

        let ctx_with_source = PredicateMatchContext {
            controller: SeatId(0),
            source: Some(self_ref),
            source_owner: Some(SeatId(0)),
            target_player: None,
        };
        let ctx_no_source = PredicateMatchContext {
            controller: SeatId(0),
            source: None,
            source_owner: None,
            target_player: None,
        };

        assert!(self_pred.matches(&self_subject, ctx_with_source));
        assert!(!self_pred.matches(&other_subject, ctx_with_source));
        assert!(!self_pred.matches(&self_subject, ctx_no_source));

        assert!(ally_union.matches(&self_subject, ctx_with_source));
        assert!(ally_union.matches(&ally_subject, ctx_with_source));
        assert!(!ally_union.matches(&other_subject, ctx_with_source));
        assert!(!ally_union.matches(&self_subject, ctx_no_source));
        assert!(ally_union.matches(&ally_subject, ctx_no_source));
    }

    #[test]
    fn controller_seat_validates_requires_v6_roundtrips_and_matches() {
        for (binding, expected_wire) in [
            (ControllerSeatBinding::DefendingPlayer, "defending_player"),
            (ControllerSeatBinding::TargetPlayer, "target_player"),
            (ControllerSeatBinding::ContextPlayer, "context_player"),
        ] {
            let pred = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller_seat: Some(binding),
                ..ObjectPredicate::default()
            };
            assert!(pred.validate().is_ok());
            assert!(pred.requires_v6());
            assert!(!pred.requires_v4());
            assert!(!pred.requires_v5());
            let encoded = serde_json::to_value(&pred).unwrap();
            assert_eq!(encoded["controller_seat"], expected_wire);
            let decoded: ObjectPredicate = serde_json::from_value(encoded).unwrap();
            assert_eq!(decoded, pred);
        }

        let conflict_controller = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::Opponent,
            controller_seat: Some(ControllerSeatBinding::TargetPlayer),
            ..ObjectPredicate::default()
        };
        assert!(conflict_controller.validate().is_err());

        let conflict_excluded = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller_seat: Some(ControllerSeatBinding::TargetPlayer),
            excluded_controllers: vec![SeatRelation::TargetPlayer],
            ..ObjectPredicate::default()
        };
        assert!(conflict_excluded.validate().is_err());

        let subject_seat1 = PredicateSubject {
            reference: ObjectRef {
                id: ObjectId(1),
                incarnation: 1,
            },
            zone: Zone::Battlefield,
            controller: SeatId(1),
            owner: Some(SeatId(1)),
            types: &[CardType::Creature],
            is_kindred: false,
            subtypes: &[],
            supertypes: &[],
            colors: &[],
            keywords: &[],
            legendary: false,
            commander: Some(false),
            token: Some(false),
            tapped: Some(false),
            phased_out: Some(false),
            known_to_actor: Some(true),
            power: Some(2),
            mana_value: Some(2),
            state: ObjectStateFacts::default(),
        };
        let ctx_target1 = PredicateMatchContext {
            controller: SeatId(0),
            source: None,
            source_owner: Some(SeatId(0)),
            target_player: Some(SeatId(1)),
        };
        let ctx_target0 = PredicateMatchContext {
            controller: SeatId(0),
            source: None,
            source_owner: Some(SeatId(0)),
            target_player: Some(SeatId(0)),
        };

        let target_pred = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller_seat: Some(ControllerSeatBinding::TargetPlayer),
            ..ObjectPredicate::default()
        };
        assert!(target_pred.matches(&subject_seat1, ctx_target1));
        assert!(!target_pred.matches(&subject_seat1, ctx_target0));

        let ctx_pred = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller_seat: Some(ControllerSeatBinding::ContextPlayer),
            ..ObjectPredicate::default()
        };
        assert!(!ctx_pred.matches(&subject_seat1, ctx_target1));
        let subject_seat0 = PredicateSubject {
            controller: SeatId(0),
            ..subject_seat1
        };
        assert!(ctx_pred.matches(&subject_seat0, ctx_target1));

        // DefendingPlayer fails closed until `PredicateMatchContext` carries `defending_player`.
        let defending_pred = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller_seat: Some(ControllerSeatBinding::DefendingPlayer),
            ..ObjectPredicate::default()
        };
        assert!(!defending_pred.matches(&subject_seat1, ctx_target1));
    }

    #[test]
    fn is_source_attached_object_validates_requires_v6_roundtrips_and_fails_closed() {
        for flag in [true, false] {
            let pred = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                is_source_attached_object: Some(flag),
                ..ObjectPredicate::default()
            };
            assert!(pred.validate().is_ok());
            assert!(pred.requires_v6());
            assert!(!pred.requires_v4());
            assert!(!pred.requires_v5());
            let encoded = serde_json::to_value(&pred).unwrap();
            assert_eq!(encoded["is_source_attached_object"], flag);
            let decoded: ObjectPredicate = serde_json::from_value(encoded).unwrap();
            assert_eq!(decoded, pred);
        }

        let wrong_zone = ObjectPredicate {
            zones: vec![Zone::Graveyard],
            is_source_attached_object: Some(true),
            ..ObjectPredicate::default()
        };
        assert!(wrong_zone.validate().is_err());

        let conflict_exclude = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            exclude_attached_object: true,
            is_source_attached_object: Some(true),
            ..ObjectPredicate::default()
        };
        assert!(conflict_exclude.validate().is_err());

        let conflict_is_source = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            is_source: true,
            is_source_attached_object: Some(true),
            ..ObjectPredicate::default()
        };
        assert!(conflict_is_source.validate().is_err());

        // `Some(false)` is compatible with `exclude_attached_object: true`.
        let compatible_false = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            exclude_attached_object: true,
            is_source_attached_object: Some(false),
            ..ObjectPredicate::default()
        };
        assert!(compatible_false.validate().is_ok());

        let subject = PredicateSubject {
            reference: ObjectRef {
                id: ObjectId(1),
                incarnation: 1,
            },
            zone: Zone::Battlefield,
            controller: SeatId(0),
            owner: Some(SeatId(0)),
            types: &[CardType::Creature],
            is_kindred: false,
            subtypes: &[],
            supertypes: &[],
            colors: &[],
            keywords: &[],
            legendary: false,
            commander: Some(false),
            token: Some(false),
            tapped: Some(false),
            phased_out: Some(false),
            known_to_actor: Some(true),
            power: Some(2),
            mana_value: Some(2),
            state: ObjectStateFacts::default(),
        };
        let ctx = PredicateMatchContext {
            controller: SeatId(0),
            source: Some(ObjectRef {
                id: ObjectId(2),
                incarnation: 1,
            }),
            source_owner: Some(SeatId(0)),
            target_player: None,
        };
        let pred = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            is_source_attached_object: Some(true),
            ..ObjectPredicate::default()
        };
        assert!(!pred.matches(&subject, ctx));
    }

    #[test]
    fn damage_history_validates_requires_v6_roundtrips_and_fails_closed() {
        let default_pred = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            ..ObjectPredicate::default()
        };
        assert_eq!(default_pred.damage_history, None);
        assert!(!default_pred.requires_v6());
        let encoded_default = serde_json::to_value(&default_pred).unwrap();
        assert!(
            !encoded_default
                .as_object()
                .unwrap()
                .contains_key("damage_history")
        );

        for (variant, expected_wire) in [
            (DamageHistoryFilter::WasDealtDamage, "was_dealt_damage"),
            (
                DamageHistoryFilter::DealtDamageToActor,
                "dealt_damage_to_actor",
            ),
            (DamageHistoryFilter::DealtDamage, "dealt_damage"),
        ] {
            let pred = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                damage_history: Some(variant),
                ..ObjectPredicate::default()
            };
            assert!(pred.validate().is_ok());
            assert!(pred.requires_v6());
            assert!(!pred.requires_v4());
            assert!(!pred.requires_v5());
            let encoded = serde_json::to_value(&pred).unwrap();
            assert_eq!(encoded["damage_history"], expected_wire);
            let decoded: ObjectPredicate = serde_json::from_value(encoded).unwrap();
            assert_eq!(decoded, pred);
        }

        let multi_zone_with_bf = ObjectPredicate {
            zones: vec![Zone::Battlefield, Zone::Graveyard],
            damage_history: Some(DamageHistoryFilter::WasDealtDamage),
            ..ObjectPredicate::default()
        };
        assert!(multi_zone_with_bf.validate().is_ok());

        let wrong_zone = ObjectPredicate {
            zones: vec![Zone::Graveyard],
            damage_history: Some(DamageHistoryFilter::WasDealtDamage),
            ..ObjectPredicate::default()
        };
        assert!(wrong_zone.validate().is_err());

        let subject = PredicateSubject {
            reference: ObjectRef {
                id: ObjectId(1),
                incarnation: 1,
            },
            zone: Zone::Battlefield,
            controller: SeatId(0),
            owner: Some(SeatId(0)),
            types: &[CardType::Creature],
            is_kindred: false,
            subtypes: &[],
            supertypes: &[],
            colors: &[],
            keywords: &[],
            legendary: false,
            commander: Some(false),
            token: Some(false),
            tapped: Some(false),
            phased_out: Some(false),
            known_to_actor: Some(true),
            power: Some(2),
            mana_value: Some(2),
            state: ObjectStateFacts::default(),
        };
        let ctx = PredicateMatchContext {
            controller: SeatId(0),
            source: None,
            source_owner: Some(SeatId(0)),
            target_player: None,
        };
        let pred = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            damage_history: Some(DamageHistoryFilter::DealtDamageToActor),
            ..ObjectPredicate::default()
        };
        assert!(!pred.matches(&subject, ctx));
    }

    #[test]
    fn literal_name_validates_requires_v6_roundtrips_and_fails_closed() {
        let default_pred = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            ..ObjectPredicate::default()
        };
        assert_eq!(default_pred.literal_name, None);
        assert!(!default_pred.requires_v6());
        let encoded_default = serde_json::to_value(&default_pred).unwrap();
        assert!(
            !encoded_default
                .as_object()
                .unwrap()
                .contains_key("literal_name")
        );

        let pred = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            literal_name: Some("Sol Ring".into()),
            ..ObjectPredicate::default()
        };
        assert!(pred.validate().is_ok());
        assert!(pred.requires_v6());
        assert!(!pred.requires_v4());
        assert!(!pred.requires_v5());
        let encoded = serde_json::to_value(&pred).unwrap();
        assert_eq!(encoded["literal_name"], "Sol Ring");
        let decoded: ObjectPredicate = serde_json::from_value(encoded).unwrap();
        assert_eq!(decoded, pred);

        for bad in ["", "   ", " Sol Ring", "Sol Ring "] {
            let invalid = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                literal_name: Some(bad.into()),
                ..ObjectPredicate::default()
            };
            assert!(invalid.validate().is_err(), "{bad:?} should be rejected");
        }

        let subject = PredicateSubject {
            reference: ObjectRef {
                id: ObjectId(1),
                incarnation: 1,
            },
            zone: Zone::Battlefield,
            controller: SeatId(0),
            owner: Some(SeatId(0)),
            types: &[CardType::Artifact],
            is_kindred: false,
            subtypes: &[],
            supertypes: &[],
            colors: &[],
            keywords: &[],
            legendary: false,
            commander: Some(false),
            token: Some(false),
            tapped: Some(false),
            phased_out: Some(false),
            known_to_actor: Some(true),
            power: None,
            mana_value: Some(1),
            state: ObjectStateFacts::default(),
        };
        let ctx = PredicateMatchContext {
            controller: SeatId(0),
            source: None,
            source_owner: Some(SeatId(0)),
            target_player: None,
        };
        assert!(!pred.matches(&subject, ctx));
    }

    #[test]
    fn wave5a_toughness_equal_pt_source_bounds_and_suspended() {
        // ToughnessBound
        assert!(ToughnessBound::AtLeast(3).matches(3));
        assert!(!ToughnessBound::AtLeast(3).matches(2));
        assert!(ToughnessBound::AtMost(3).matches(3));
        assert!(!ToughnessBound::AtMost(3).matches(4));

        let t_pred = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            toughness: Some(ToughnessBound::AtMost(4)),
            ..ObjectPredicate::default()
        };
        assert!(t_pred.validate().is_ok());
        assert!(t_pred.requires_v6());
        assert!(t_pred.needs_completed_facts());
        let t_json = serde_json::to_value(&t_pred).unwrap();
        assert_eq!(t_json["toughness"], serde_json::json!({"at_most": 4}));
        assert_eq!(
            serde_json::from_value::<ObjectPredicate>(t_json).unwrap(),
            t_pred
        );

        // equal_power_toughness
        let eq_pred = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            equal_power_toughness: true,
            ..ObjectPredicate::default()
        };
        assert!(eq_pred.validate().is_ok());
        assert!(eq_pred.requires_v6());
        assert!(eq_pred.needs_completed_facts());
        let eq_json = serde_json::to_value(&eq_pred).unwrap();
        assert_eq!(eq_json["equal_power_toughness"], true);
        assert_eq!(
            serde_json::from_value::<ObjectPredicate>(eq_json).unwrap(),
            eq_pred
        );

        // PowerBound source-relative variants fail closed without source power.
        assert!(!PowerBound::GreaterThanSource.matches(100));
        assert!(!PowerBound::LessThanSource.matches(0));
        for (variant, expected) in [
            (PowerBound::GreaterThanSource, "greater_than_source"),
            (PowerBound::LessThanSource, "less_than_source"),
        ] {
            let pred = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                power: Some(variant),
                ..ObjectPredicate::default()
            };
            assert!(pred.validate().is_ok());
            assert!(pred.requires_v6());
            assert!(pred.needs_completed_facts());
            let json = serde_json::to_value(&pred).unwrap();
            assert_eq!(json["power"], expected);
            assert_eq!(
                serde_json::from_value::<ObjectPredicate>(json).unwrap(),
                pred
            );
        }

        // ManaValueFilter source-relative variants fail closed without source power.
        assert!(!ManaValueFilter::AtMostSourcePower.matches(0));
        assert!(!ManaValueFilter::LessThanSourcePower.matches(0));
        assert!(!ManaValueFilter::AtMostSourcePower.matches_with_source_power(0, None));
        assert!(!ManaValueFilter::LessThanSourcePower.matches_with_source_power(0, None));
        // Positive, zero, and negative source power comparisons.
        assert!(ManaValueFilter::AtMostSourcePower.matches_with_source_power(2, Some(3)));
        assert!(ManaValueFilter::AtMostSourcePower.matches_with_source_power(3, Some(3)));
        assert!(!ManaValueFilter::AtMostSourcePower.matches_with_source_power(4, Some(3)));
        assert!(ManaValueFilter::AtMostSourcePower.matches_with_source_power(0, Some(0)));
        assert!(!ManaValueFilter::AtMostSourcePower.matches_with_source_power(1, Some(0)));
        assert!(!ManaValueFilter::AtMostSourcePower.matches_with_source_power(0, Some(-1)));
        assert!(ManaValueFilter::LessThanSourcePower.matches_with_source_power(2, Some(3)));
        assert!(!ManaValueFilter::LessThanSourcePower.matches_with_source_power(3, Some(3)));
        assert!(!ManaValueFilter::LessThanSourcePower.matches_with_source_power(0, Some(0)));
        assert!(!ManaValueFilter::LessThanSourcePower.matches_with_source_power(0, Some(-1)));
        for (variant, expected) in [
            (ManaValueFilter::AtMostSourcePower, "at_most_source_power"),
            (
                ManaValueFilter::LessThanSourcePower,
                "less_than_source_power",
            ),
        ] {
            let pred = ObjectPredicate {
                zones: vec![Zone::Battlefield],
                mana_value: Some(variant),
                ..ObjectPredicate::default()
            };
            assert!(pred.validate().is_ok());
            assert!(pred.requires_v6());
            assert!(pred.needs_completed_facts());
            let json = serde_json::to_value(&pred).unwrap();
            assert_eq!(json["mana_value"], expected);
            assert_eq!(
                serde_json::from_value::<ObjectPredicate>(json).unwrap(),
                pred
            );
        }

        // ObjectStatePredicate::suspended
        let susp_exile = ObjectStatePredicate {
            suspended: Some(true),
            ..ObjectStatePredicate::default()
        };
        assert!(!susp_exile.is_empty());
        assert!(susp_exile.validate(&[Zone::Exile]).is_ok());
        assert!(
            susp_exile
                .validate(&[Zone::Battlefield, Zone::Exile])
                .is_ok()
        );
        assert!(susp_exile.validate(&[Zone::Battlefield]).is_err());
        assert!(susp_exile.validate(&[Zone::Graveyard]).is_err());
        assert!(!susp_exile.matches(ObjectStateFacts::default()));
        assert!(!susp_exile.matches(ObjectStateFacts {
            suspended: Some(false),
            ..ObjectStateFacts::default()
        }));
        assert!(susp_exile.matches(ObjectStateFacts {
            suspended: Some(true),
            ..ObjectStateFacts::default()
        }));
        let susp_json = serde_json::to_value(&susp_exile).unwrap();
        assert_eq!(susp_json["suspended"], true);
        assert_eq!(
            serde_json::from_value::<ObjectStatePredicate>(susp_json).unwrap(),
            susp_exile
        );

        let subject = PredicateSubject {
            reference: ObjectRef {
                id: ObjectId(1),
                incarnation: 1,
            },
            zone: Zone::Battlefield,
            controller: SeatId(0),
            owner: Some(SeatId(0)),
            types: &[CardType::Creature],
            is_kindred: false,
            subtypes: &[],
            supertypes: &[],
            colors: &[],
            keywords: &[],
            legendary: false,
            commander: Some(false),
            token: Some(false),
            tapped: Some(false),
            phased_out: Some(false),
            known_to_actor: Some(true),
            power: Some(3),
            mana_value: Some(2),
            state: ObjectStateFacts::default(),
        };
        let ctx = PredicateMatchContext {
            controller: SeatId(0),
            source: None,
            source_owner: Some(SeatId(0)),
            target_player: None,
        };
        assert!(!t_pred.matches(&subject, ctx));
        assert!(!eq_pred.matches(&subject, ctx));
    }
}
