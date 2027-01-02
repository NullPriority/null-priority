//! Pure, cycle-free leaf instruction operand specs shared by `np-program-ir`.

use np_game_types::card::{CardType, ManaColor, ManaCost};
use np_game_types::error::Error;
use np_game_types::identity::CardId;
use np_game_types::object::{ExileLinkLifetime, LibraryPosition, Zone};
use np_program_combat::PowerDamageParticipant;
use np_program_events::trigger::TriggerEvent;
use np_program_queries::Keyword;
use np_program_queries::counters::CounterKind;
use np_program_queries::land_types::BasicLandType;
use np_program_queries::object_predicate::{ControllerRelation, ObjectPredicate};
use np_program_queries::quantity::AmountExpr;
use np_program_targets::action_targets::{TargetRequirement, is_false, validate_positive_u32};
use np_program_targets::validation::invalid_artifact;
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

pub fn is_nonzero_mana_cost(cost: ManaCost) -> bool {
    cost.generic != 0 || cost.colored != [0; 6]
}

pub fn validate_nonzero_mana_cost(cost: ManaCost, detail: &'static str) -> Result<(), Error> {
    if is_nonzero_mana_cost(cost) {
        Ok(())
    } else {
        Err(invalid_artifact(detail))
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct EntryCounterOperand {
    pub kind: CounterKind,
    pub count: u32,
    pub required_type: CardType,
}

impl EntryCounterOperand {
    pub fn validate(self) -> Result<(), Error> {
        validate_positive_u32(self.count, "entry counter count must be positive")
            .map_err(invalid_artifact)
    }
}

/// Unconditional counter placed on a permanent returning via
/// `Operation::ReturnLinkedExiled` (e.g. Daydream, Salvation Swan, Planar Incision).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct LinkedEntryCounter {
    pub kind: CounterKind,
    pub count: u32,
}

impl LinkedEntryCounter {
    pub fn validate(self) -> Result<(), Error> {
        validate_positive_u32(self.count, "linked entry counter count must be positive")
            .map_err(invalid_artifact)
    }
}

/// Delayed cleanup action applied to a created token.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TokenCleanup {
    SacrificeAtEndStep,
    SacrificeCreatedGroupAtEndStep,
    ExileAtEndStep,
    ExileAtEndOfCombat,
    SacrificeAtEndOfCombat,
}

impl TokenCleanup {
    pub const fn is_end_step(self) -> bool {
        matches!(self, Self::SacrificeAtEndStep | Self::SacrificeCreatedGroupAtEndStep | Self::ExileAtEndStep)
    }

    pub const fn is_end_of_combat(self) -> bool {
        matches!(self, Self::ExileAtEndOfCombat | Self::SacrificeAtEndOfCombat)
    }

    pub const fn is_exile(self) -> bool {
        matches!(self, Self::ExileAtEndStep | Self::ExileAtEndOfCombat)
    }

    pub const fn is_sacrifice(self) -> bool {
        matches!(self, Self::SacrificeAtEndStep | Self::SacrificeCreatedGroupAtEndStep | Self::SacrificeAtEndOfCombat)
    }
}

/// Resolution-time source set for one simultaneous event of token copies (CR 707.2).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TokenCopyBatchSubjects {
    Tokens,
    CreatureTokens,
    NontokenCreaturesWithoutLegendary,
    ControlledArtifactCreatures,
    AnnouncedOpposingCreatures,
    TargetPlayerCreatures,
    AnnouncedControlledHastyCopies,
    BoundedOpposingTemporaryCopies,
    AnnouncedPermanentMulticopies,
}

impl TokenCopyBatchSubjects {
    pub fn announced_group(self) -> Option<np_program_targets::action_targets::TargetGroup> {
        use np_program_targets::action_targets::{TargetCount, TargetGroup, TargetGroupId, TargetRequirement};
        let (controller, types_any, count) = match self {
            Self::AnnouncedOpposingCreatures => return Some(Self::opposing_creature_group()),
            Self::AnnouncedControlledHastyCopies => (
                np_program_queries::object_predicate::ControllerRelation::ContextController,
                vec![CardType::Creature],
                TargetCount::AnyNumber { minimum: 0 },
            ),
            Self::BoundedOpposingTemporaryCopies => (
                np_program_queries::object_predicate::ControllerRelation::Opponent,
                vec![CardType::Creature],
                TargetCount::UpTo(2),
            ),
            Self::AnnouncedPermanentMulticopies => (
                np_program_queries::object_predicate::ControllerRelation::Any,
                Vec::new(),
                TargetCount::AnnouncedX { minimum: 0, coefficient: 1, up_to: false },
            ),
            _ => return None,
        };
        Some(TargetGroup::new(TargetGroupId(0), TargetRequirement::Object {
            predicate: ObjectPredicate { zones: vec![Zone::Battlefield], controller, types_any, ..Default::default() },
        }, count))
    }

    pub fn accepts_copy_batch_cost(self, cost: Option<&np_program_costs::cost::CostSpec>) -> bool {
        match self {
            Self::AnnouncedControlledHastyCopies =>
                cost.is_some_and(|cost| cost.per_target_mana.is_some()),
            Self::AnnouncedPermanentMulticopies =>
                cost.is_some_and(|cost| cost.x_units > 0),
            Self::TargetPlayerCreatures | Self::BoundedOpposingTemporaryCopies => cost.is_none(),
            _ => true,
        }
    }

    /// This declaration seals one current creature per originally announced opponent.
    pub fn opposing_creature_group() -> np_program_targets::action_targets::TargetGroup {
        use np_program_targets::action_targets::{TargetCount, TargetGroup, TargetGroupId, TargetRequirement};
        let mut group = TargetGroup::new(
            TargetGroupId(0),
            TargetRequirement::Object { predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_any: vec![CardType::Creature],
                controller: np_program_queries::object_predicate::ControllerRelation::Opponent,
                ..ObjectPredicate::default()
            }},
            TargetCount::AnyNumber { minimum: 0 },
        );
        group.distinct_controllers = true;
        group
    }
}

/// Entry and delayed-cleanup flags shared by `CreateToken*` operations.
#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub struct TokenCreationOptions {
    pub tapped: bool,
    pub attacking: bool,
    pub cleanup: Option<TokenCleanup>,
}

/// Source object origin for `copy_spec` token creation (CR 707.2).
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CopySpecOrigin {
    #[default]
    Target,
    GraveyardTarget,
    Source,
    EventObject,
    SourceAttachment,
}

/// Duration for `copy_spec.temporary_keywords`.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TokenKeywordDuration {
    #[default]
    ZoneObject,
    UntilEndOfTurn,
}

/// Closed CR 707.9a/b/d copy-exception overlay for `Operation::CreateTokenCopy`.
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct TokenCopyException {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub name: Option<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub add_card_types: Vec<CardType>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub add_subtypes: Vec<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub add_keywords: Vec<Keyword>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub add_colors: Vec<ManaColor>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub set_colors: Option<Vec<ManaColor>>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub set_creature_subtypes: Option<Vec<String>>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub power: Option<i32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub toughness: Option<i32>,
    #[serde(default, skip_serializing_if = "is_false")]
    pub remove_legendary: bool,
    #[serde(default, skip_serializing_if = "is_false")]
    pub add_legendary: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub remove_mana_cost: bool,
}

impl TokenCopyException {
    /// Returns `true` when no copy-exception field is active.
    pub fn is_empty(&self) -> bool {
        self.name.is_none()
            && self.add_card_types.is_empty()
            && self.add_subtypes.is_empty()
            && self.add_keywords.is_empty()
            && self.add_colors.is_empty()
            && self.set_colors.is_none()
            && self.set_creature_subtypes.is_none()
            && self.power.is_none()
            && self.toughness.is_none()
            && !self.remove_legendary
            && !self.add_legendary
            && !self.remove_mana_cost
    }

    /// Returns `Some(self)` when non-empty, or `None` when no exception applies.
    pub fn into_option(self) -> Option<Self> {
        (!self.is_empty()).then_some(self)
    }

    /// Validates all fields of a constructed `TokenCopyException`.
    pub fn validate(&self) -> Result<(), Error> {
        if self.add_legendary && self.remove_legendary {
            return Err(invalid_artifact("copy exception cannot add and remove Legendary"));
        }
        if let Some(name) = &self.name {
            if name.trim().is_empty() {
                return Err(invalid_artifact("copy_spec exception name must be non-empty"));
            }
        }
        validate_unique_card_types(&self.add_card_types)?;
        validate_unique_subtypes(&self.add_subtypes)?;
        validate_unique_keywords(&self.add_keywords)?;
        validate_unique_colors(&self.add_colors)?;
        if let Some(colors) = &self.set_colors {
            validate_unique_colors(colors)?;
        }
        if let Some(subtypes) = &self.set_creature_subtypes {
            validate_unique_subtypes(subtypes)?;
        }
        Ok(())
    }
}

fn validate_unique_card_types(types: &[CardType]) -> Result<(), Error> {
    let mut seen = BTreeSet::new();
    for card_type in types {
        if !seen.insert(*card_type) {
            return Err(invalid_artifact(
                "copy_spec exception contains duplicate card type",
            ));
        }
    }
    Ok(())
}

fn validate_unique_keywords(keywords: &[Keyword]) -> Result<(), Error> {
    let mut seen = BTreeSet::new();
    for keyword in keywords {
        if !seen.insert(*keyword) {
            return Err(invalid_artifact(
                "copy_spec exception contains duplicate keyword",
            ));
        }
    }
    Ok(())
}

fn validate_unique_colors(colors: &[ManaColor]) -> Result<(), Error> {
    let mut seen = BTreeSet::new();
    for color in colors {
        if *color == ManaColor::Colorless {
            return Err(invalid_artifact(
                "copy_spec exception colors cannot contain colorless",
            ));
        }
        if !seen.insert(*color) {
            return Err(invalid_artifact(
                "copy_spec exception contains duplicate color",
            ));
        }
    }
    Ok(())
}

fn validate_unique_subtypes(subtypes: &[String]) -> Result<(), Error> {
    let mut seen = BTreeSet::new();
    for subtype in subtypes {
        if subtype.trim().is_empty() {
            return Err(invalid_artifact(
                "copy_spec exception contains an empty subtype",
            ));
        }
        let normalized = subtype.trim().to_ascii_lowercase();
        if !seen.insert(normalized) {
            return Err(invalid_artifact(
                "copy_spec exception contains duplicate subtype",
            ));
        }
    }
    Ok(())
}

impl TokenCreationOptions {
    pub const fn is_default(self) -> bool {
        !self.tapped && !self.attacking && self.cleanup.is_none()
    }

    pub const fn requires_v6(self) -> bool {
        !self.is_default()
    }
}

/// Destination and controller policy for returning linked exiled objects.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LinkedReturnDestination {
    #[default]
    BattlefieldOwner,
    BattlefieldController,
    Hand,
}

impl LinkedReturnDestination {
    pub fn is_default(&self) -> bool {
        matches!(self, Self::BattlefieldOwner)
    }

    pub const fn is_battlefield(self) -> bool {
        matches!(self, Self::BattlefieldOwner | Self::BattlefieldController)
    }

    pub const fn returns_to_owner(self) -> bool {
        matches!(self, Self::BattlefieldOwner | Self::Hand)
    }

    pub const fn zone(self) -> np_game_types::object::Zone {
        match self {
            Self::BattlefieldOwner | Self::BattlefieldController => {
                np_game_types::object::Zone::Battlefield
            }
            Self::Hand => np_game_types::object::Zone::Hand,
        }
    }
}

/// Scope for [`Operation::ScheduleTurnSkip`].
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TurnSkipScope {
    Next,
    ThisTurn,
    AllOfNextTurn,
    AllOfThisTurn,
}

/// A condition read from the targeted spell immediately before attempting to counter it.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CounterSpellGuard {
    JacePlaneswalker,
    LegendaryCreature,
    ManaValueAtMostThree,
}

/// A resolution-time condition on the already chosen spell (CR 608.2).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CounterSpellCondition {
    AtMostGreatestControlledPermanentManaValue,
    ControllerPoisoned,
    ControlMoreCreatures,
    SharesColorWithControlledCreature,
    NoManaSpent,
}

/// Replacement destination for a countered physical spell card (CR 701.5a).
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CounterTargetDestination {
    #[default]
    Graveyard,
    Exile,
    OwnerHand,
    OwnerLibraryTop,
    OwnerLibraryBottom,
}

impl CounterTargetDestination {
    pub fn is_default(&self) -> bool {
        *self == Self::Graveyard
    }
}

/// Attachment relation for `Operation::ModifySourceAttachment`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SourceAttachmentRelation {
    EnchantedObject,
    EquippedObject,
}

/// Characteristic(s) multiplied by [`Operation::MultiplyStats`] (CR 107.1b, CR 613.4c).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum MultipliedStat {
    Power,
    Toughness,
    PowerAndToughness,
}

/// Recipient selector for [`Operation::MultiplyStats`] (CR 611.2c, CR 613.4c).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum MultiplyStatsTarget {
    Source,
    Target {
        slot: u8,
    },
    EventPermanent,
    SourceAttachment {
        relation: SourceAttachmentRelation,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        required_types: Vec<CardType>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        required_color: Option<ManaColor>,
    },
    Predicate {
        predicate: ObjectPredicate,
        #[serde(default, skip_serializing_if = "is_false")]
        exclude_source: bool,
    },
}

/// Resolution-time use of a single creature entry, including signed power.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum EntrantPowerEffect {
    DrawAtLeastThreeOtherwiseCounters,
    OpponentLosesStatDifference,
    CounterOnEntrantIfLessOtherwiseSource,
    CountersEqualPower,
}

/// Amount bound to the already-authenticated attacker or damage dealer.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum EventPlusOneCounterAmount {
    CombatDamage,
    ExistingOnAttachedAttacker,
    DamagedPlayerLands,
    CastSpellColors,
}

/// Binding for an event-carried object that receives counters from `AddEventObjectCounters`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum EventCounterBinding {
    EntryObject,
    CounterObject,
    DamageRecipientObject,
    AttachedTappedObject,
    TransformedObject,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum HandVisibility {
    Reveal,
    Look,
    RevealSelectedThree,
}

/// Closed mode for `Operation::InspectTargetLibrary`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TargetLibraryInspectionMode {
    Look,
    MayGraveyard,
    OneGraveyard,
    OneExile,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum HandInspectionAction {
    DiscardUpToVerse,
    ExileLinked { lifetime: ExileLinkLifetime },
    Observe,
    Discard,
    DiscardAll,
    Exile,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum HandInspectionTarget {
    TargetSlot { slot: u8 },
    TargetGroupClause { group: u16, slot: u8 },
    DefendingPlayer,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum HandChooser {
    Controller,
    TargetSelectsRevealThenControllerChooses,
}

/// Cost offered in `Operation::OfferOptionalPayment`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum OptionalPaymentCost {
    DiscardOneAtRandom,
    Discard {
        predicate: ObjectPredicate,
        amount: u16,
    },
    Sacrifice {
        predicate: ObjectPredicate,
        amount: u16,
    },
    ExileFromGraveyard {
        predicate: ObjectPredicate,
        amount: u16,
    },
    Tap {
        predicate: ObjectPredicate,
        amount: u16,
    },
    Blight {
        predicate: ObjectPredicate,
        amount: u16,
    },
    ReturnToOwnerHand {
        predicate: ObjectPredicate,
        amount: u16,
    },
    SacrificeSource,
    RemoveSourceCounter {
        counter: CounterKind,
        amount: u16,
    },
    PayHalfCurrentLifeRoundedUp,
    PayLifeFromGain,
    PayLife {
        amount: u16,
    },
    PayEnergy {
        amount: u16,
    },
    PayEnergyForTargetManaValue,
}

impl OptionalPaymentCost {
    pub fn validate(&self) -> Result<(), Error> {
        match self {
            Self::Discard { predicate, amount }
            | Self::Sacrifice { predicate, amount }
            | Self::ExileFromGraveyard { predicate, amount }
            | Self::Tap { predicate, amount }
            | Self::Blight { predicate, amount }
            | Self::ReturnToOwnerHand { predicate, amount } => {
                predicate.validate()?;
                if *amount == 0 {
                    return Err(invalid_artifact(
                        "optional payment cost amount must be positive",
                    ));
                }
                Ok(())
            }
            Self::DiscardOneAtRandom | Self::SacrificeSource | Self::PayHalfCurrentLifeRoundedUp
            | Self::PayEnergyForTargetManaValue | Self::PayLifeFromGain => Ok(()),
            Self::RemoveSourceCounter { amount, .. }
            | Self::PayLife { amount }
            | Self::PayEnergy { amount } => {
                if *amount == 0 {
                    return Err(invalid_artifact(
                        "optional payment cost amount must be positive",
                    ));
                }
                Ok(())
            }
        }
    }
}

/// Closed owner-zone destinations for a spell-or-permanent target.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum MixedOwnerDestination {
    Hand,
    LibrarySecondFromTop,
}

impl MixedOwnerDestination {
    pub fn zone_and_position(self) -> (Zone, Option<LibraryPosition>) {
        match self {
            Self::Hand => (Zone::Hand, None),
            Self::LibrarySecondFromTop => (Zone::Library, Some(LibraryPosition::FromTop(2))),
        }
    }
}

/// Recipient scope for `Operation::CreateDamagePreventionShield`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum DamagePreventionSubject {
    Any,
    /// Snapshot the creatures and live seats at resolution, with one finite shield each.
    TargetAndCreaturesSharingColor { slot: u8 },
    CurrentCreaturesAndPlayers,
    Controller,
    Source,
    EnchantedCreature,
    Target { slot: u8 },
}

/// Amount mode for `Operation::CreateDamagePreventionShield`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum DamagePreventionMode {
    All,
    NextInstance,
    Amount { amount: AmountExpr },
}

/// Damage filter for `Operation::CreateDamagePreventionShield`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum DamagePreventionKind {
    Any,
    Combat,
}

/// Aftermath effect tied to prevented damage from `Operation::CreateDamagePreventionShield`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum ShieldAftermath {
    /// Shield controller gains `per_prevented * prevented` life (Candles' Glow, Awe Strike, Chant of Vitu-Ghazi).
    GainLifeToController { per_prevented: u32 },
    /// Recipient permanent receives `per_prevented * prevented` counters (Test of Faith, Temper, Gatta and Luzzu).
    PutCountersOnRecipient {
        counter: CounterKind,
        per_prevented: u32,
    },
    /// Shield controller creates `per_prevented * prevented` tokens of `token` (Inkshield).
    CreateTokens {
        token: CardId,
        per_prevented: u32,
    },
    /// Shield source deals `per_prevented * prevented` damage to the prevented source
    /// if it is a creature, otherwise to that source's controller (Comeuppance).
    DealDamageToPreventedSourceCreatureOrController { per_prevented: u32 },
}

impl ShieldAftermath {
    pub fn validate(&self, subject: DamagePreventionSubject) -> Result<(), Error> {
        match self {
            Self::GainLifeToController { per_prevented } => {
                if *per_prevented != 1 {
                    return Err(invalid_artifact(
                        "damage prevention gain-life aftermath currently requires per_prevented == 1",
                    ));
                }
                Ok(())
            }
            Self::PutCountersOnRecipient { per_prevented, .. } => {
                if *per_prevented == 0 {
                    return Err(invalid_artifact(
                        "damage prevention counter aftermath per_prevented must be positive",
                    ));
                }
                if subject == DamagePreventionSubject::Any {
                    return Err(invalid_artifact(
                        "damage prevention counter aftermath requires a single permanent recipient",
                    ));
                }
                Ok(())
            }
            Self::CreateTokens {
                token,
                per_prevented,
            } => {
                if token.trim().is_empty() {
                    return Err(invalid_artifact(
                        "damage prevention token aftermath requires a non-empty token id",
                    ));
                }
                if *per_prevented == 0 {
                    return Err(invalid_artifact(
                        "damage prevention token aftermath per_prevented must be positive",
                    ));
                }
                Ok(())
            }
            Self::DealDamageToPreventedSourceCreatureOrController { per_prevented } => {
                if *per_prevented == 0 {
                    return Err(invalid_artifact(
                        "damage prevention damage aftermath per_prevented must be positive",
                    ));
                }
                Ok(())
            }
        }
    }
}

/// Recipient scope for `Operation::CreateDamageRedirection`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum DamageRedirectionScope {
    Subject { subject: DamagePreventionSubject },
    ControllerAndControlledCreatures,
    ControllerAndControlledPermanents,
}

/// Destination for `Operation::CreateDamageRedirection`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum DamageRedirectionDestination {
    Source,
    Controller,
    Target { slot: u8 },
    EnchantedCreature,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SameNameExileScope {
    Opponents,
    AnchorController,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LinkedBattlefieldSet {
    OtherControlledPermanents,
    AllLands,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LinkedBlinkArrival {
    None,
    PlusOneCounter,
    CreatureCounter,
    CreatureAndPlaneswalkerCounters,
    Haste,
}

/// Scope of permanents to untap immediately when executing
/// `Operation::ScheduleExtraCombat`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ExtraCombatUntapScope {
    /// No immediate untap (for example, Full Throttle and World at War untap
    /// at the beginning of combat instead).
    None,
    /// All live battlefield creatures currently controlled by the controller.
    ControlledCreatures,
    /// All live battlefield creatures currently controlled by the controller
    /// except the resolving ability's source object (Combat Celebrant).
    ControlledCreaturesExcludingSource,
    /// All currently modified creatures controlled by the ability's controller.
    ControlledModifiedCreatures,
    /// The exact source of the resolving trigger, if still on the battlefield.
    Source,
    /// The single announced creature target of the resolving spell.
    TargetCreature,
    /// The exact battlefield object that was the equipped attacker
    /// at declaration, independent of later attachment changes.
    EquippedCreature,
    /// The resolving ability's source permanent (if still on the battlefield)
    /// and all live battlefield Samurai permanents currently controlled by the
    /// controller (Godo, Bandit Warlord).
    SourceAndControlledSamurai,
    /// All live battlefield creatures currently attacking (`combat::current_attackers`).
    AttackingCreatures,
    /// Current attackers after the source's first attack at a highest-life player.
    AttackingCreaturesAfterFirstMostLifeAttack,
    /// All live battlefield creatures that were declared as attackers this turn.
    TurnAttackers,
    /// All live battlefield creatures controlled by the controller that were
    /// declared as attackers this turn.
    ControlledTurnAttackers,
}

/// The closed keyword cohorts that can be shared by a step trigger.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CombatKeywordSuite {
    BeginningCombat,
    Upkeep,
}

impl CombatKeywordSuite {
    pub fn step(self) -> np_game_types::turn::Step {
        use np_game_types::turn::Step;
        match self {
            Self::BeginningCombat => Step::BeginningCombat,
            Self::Upkeep => Step::Upkeep,
        }
    }
}

/// Phase-insertion timing mode for `Operation::ScheduleExtraCombat`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ExtraCombatPhaseMode {
    /// One additional combat phase after the current phase.
    OneCombatAfterCurrent,
    /// One additional combat phase after the current phase, only on the
    /// controller's turn.
    OneCombatAfterCurrentOwnTurn,
    /// One additional combat phase after the current phase, only during the
    /// first combat phase of the controller's turn.
    OneCombatAfterFirstOwnCombat,
    /// One additional combat phase after the current main phase, only on the
    /// controller's main phase.
    OneCombatAfterOwnMain,
    /// One additional combat phase followed by an additional main phase after
    /// the current main phase.
    CombatAndMainAfterMain,
    /// One additional combat phase followed by an additional main phase after
    /// the current main phase, only on the controller's main phase.
    CombatAndMainAfterOwnMain,
    /// Two additional combat phases after the current main phase; at the
    /// beginning of each combat phase this turn, untap all creatures that
    /// attacked this turn.
    TwoCombatsAfterMainUntapTurnAttackersEachCombat,
    /// After the first postcombat main phase this turn, one additional combat
    /// phase followed by one additional main phase; at the beginning of that
    /// combat, untap all creatures that attacked this turn.
    CombatAndMainAfterFirstPostcombatMainUntapTurnAttackers,
}

/// Optional rider applied to the matched creature set during
/// `Operation::ScheduleExtraCombat`.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ExtraCombatRider {
    #[default]
    None,
    /// Attacking creatures gain trample, lifelink, and haste until end of turn.
    GrantTrampleLifelinkHasteUntilEndOfTurn,
    /// Attacking creatures gain first strike until end of turn.
    GrantFirstStrikeUntilEndOfTurn,
    /// Creatures you control gain first strike and vigilance until end of turn.
    GrantFirstStrikeVigilanceUntilEndOfTurn,
    /// Goad all attacking creatures (CR 701.38).
    GoadAttackingCreatures,
}

/// Closed payload for `Operation::ScheduleExtraCombat`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ExtraCombatPlan {
    pub untap: ExtraCombatUntapScope,
    pub phase_mode: ExtraCombatPhaseMode,
    #[serde(default)]
    pub rider: ExtraCombatRider,
}

impl ExtraCombatPlan {
    pub fn modified_attack_predicate() -> ObjectPredicate {
        use np_program_queries::object_predicate::ObjectStatePredicate;
        ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            state_predicate: Some(ObjectStatePredicate { modified: Some(true), ..Default::default() }),
            ..Default::default()
        }
    }

    pub fn is_first_attack_at_most_life(event: &np_program_events::trigger::TriggerEvent) -> bool {
        use np_program_events::event_spec::{AttackSubject, Cardinality, SourceRoster, Subscription, Timing};
        matches!(event, np_program_events::trigger::TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Attack { subject: AttackSubject::SourceFirstAttackAtMostLife },
            cardinality: Cardinality::EachMember, limit: None, intervening: None,
        }))
    }

    pub fn is_limited_modified_attack(event: &np_program_events::trigger::TriggerEvent) -> bool {
        use np_program_events::event_spec::{AttackSubject, Cardinality, SourceRoster, Subscription, Timing, UsageLimit};
        matches!(event, np_program_events::trigger::TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Attack { subject: AttackSubject::QualifiedBatch { predicate, controller_only: true } },
            cardinality: Cardinality::OneOrMore,
            limit: Some(UsageLimit::OncePerTurnLiveIncarnation),
            intervening: None,
        }) if *predicate == Self::modified_attack_predicate())
    }

    pub fn validate(&self) -> Result<(), Error> {
        if matches!(self.untap, ExtraCombatUntapScope::ControlledModifiedCreatures
            | ExtraCombatUntapScope::AttackingCreaturesAfterFirstMostLifeAttack)
            && (self.rider != ExtraCombatRider::None
                || self.phase_mode != ExtraCombatPhaseMode::OneCombatAfterCurrent)
        {
            return Err(invalid_artifact("this attack untap requires one additional combat after this phase"));
        }
        if matches!(self.untap, ExtraCombatUntapScope::Source | ExtraCombatUntapScope::TargetCreature)
            && (self.rider != ExtraCombatRider::None
                || !matches!((self.untap, self.phase_mode),
                    (ExtraCombatUntapScope::Source, ExtraCombatPhaseMode::OneCombatAfterCurrent)
                    | (ExtraCombatUntapScope::TargetCreature, ExtraCombatPhaseMode::CombatAndMainAfterMain)))
        {
            return Err(invalid_artifact("extra combat untap role and phase mode disagree"));
        }
        match self.rider {
            ExtraCombatRider::GrantTrampleLifelinkHasteUntilEndOfTurn
            | ExtraCombatRider::GrantFirstStrikeUntilEndOfTurn
            | ExtraCombatRider::GoadAttackingCreatures
                if self.untap != ExtraCombatUntapScope::AttackingCreatures =>
            {
                return Err(invalid_artifact(
                    "attacking-creature extra-combat rider requires AttackingCreatures untap scope",
                ));
            }
            ExtraCombatRider::GrantFirstStrikeVigilanceUntilEndOfTurn
                if self.untap != ExtraCombatUntapScope::None =>
            {
                return Err(invalid_artifact(
                    "controlled keyword main-pair rider must not untap creatures",
                ));
            }
            _ => {}
        }
        Ok(())
    }
}

/// Spell filter scope for a CR 603.7 same-turn cast-watcher delayed trigger.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum NextCastSpellScope {
    Creature,
    Noncreature,
    InstantOrSorcery,
    Lesson,
    Any,
}

/// Timing window for `Operation::ScheduleDelayedTrigger`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum DelayedScheduleTiming {
    SameTurnNextAttack,
    /// Watch every matching creature spell until the current turn ends.
    SameTurnCreatureCasts,
    SameTurnCreatureOrEnchantmentEntries,
    SagaCastRider { rider: crate::cast_watch::SagaCastRider },
    NextAnyUpkeep,
    NextOwnUpkeep,
    EndOfCombat,
    NextEndStep,
    LinkedReturnNextEndStep,
    LinkedReturnNextCombat,
    SameTurnNextSpellCast {
        scope: NextCastSpellScope,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        maximum_mana_value: Option<u32>,
    },
}

/// Event or source binding for the exact `ObjectRef` incarnation captured in
/// `DelayedRegistration.referred` when `Operation::ScheduleDelayedTrigger` runs.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum DelayedObjectBinding {
    SourceDeathArrival,
    ObservedCreatureDeathArrival,
    EquippedCreatureDeathArrival,
    PaidSacrificeArrival,
    SmallOwnedDeathArrival,
    Source,
    EventBlockCounterpart,
    EventDamagedPermanent,
    EventPermanentObject,
}

/// Expiration boundary for mana produced by `Operation::AddMana`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ManaRetention {
    EndOfStep,
    EndOfCombat,
    EndOfTurn,
}

/// Seat filter for `PublicZoneSelection::Filtered`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum PublicZoneSeatScope {
    Any,
    Actor,
    Opponents,
    TargetPlayer { slot: u8 },
    TargetOwner { slot: u8 },
}

/// Ownership/control axis for `PublicZoneSelection::Filtered`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum PublicZoneRelationAxis {
    Controller,
    Owner,
}

/// Source object copied by `Operation::CopyStackItem` (CR 707.10).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum StackCopySource {
    Target { slot: u8 },
    EventSpellCopySource,
    ActivationCopySource,
    DeclaredAttackCopySource,
}

/// Target selection policy for `Operation::CopyStackItem` (CR 707.10c).
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum StackCopyTargetMode {
    #[default]
    Retarget,
    RetainTargetsOnly,
}

impl StackCopyTargetMode {
    pub fn is_default(&self) -> bool {
        *self == Self::Retarget
    }
}

/// Library placement policy for `Operation::RecycleGraveyardsIntoLibraries`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum RecycleLibraryPlacement {
    Shuffle,
    RandomBottom,
    ShuffleGainLifePerArrival,
}

/// Count policy for `Operation::ReturnRandomGraveyardCards`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields, rename_all = "snake_case")]
pub enum RandomGraveyardCount {
    Fixed(u32),
    CastXEffectAmount { coefficient: u32 },
}

/// Subject filter for `Operation::ReturnRandomGraveyardCards`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum RandomGraveyardSubject {
    Card,
    CreatureCard,
    InstantCard,
    InstantOrSorceryCard,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Hash, Serialize, Deserialize)]
#[serde(deny_unknown_fields, tag = "kind", rename_all = "snake_case")]
pub enum ConniveCardRef {
    Source,
    EquippedCombatDealer,
    Target { slot: u8 },
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Hash, Serialize, Deserialize)]
#[serde(deny_unknown_fields, tag = "kind", rename_all = "snake_case")]
pub enum ConnivePlayerRef {
    SourceConniveController,
    TargetCurrentController { slot: u8 },
}

/// Permanent endpoint for `Operation::ExchangePermanentControl` (CR 701.10a/b).
#[derive(Clone, Copy, Debug, Eq, PartialEq, Hash, Serialize, Deserialize)]
#[serde(deny_unknown_fields, tag = "kind", rename_all = "snake_case")]
pub enum ExchangePermanentRef {
    Source,
    EntryObject,
    Target { slot: u8 },
}

/// Dynamic repetition count for `Operation::InvestigateSequential` (CR 701.35).
#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case", tag = "kind", deny_unknown_fields)]
pub enum InvestigateCount {
    Amount { expr: AmountExpr },
    /// CR 701.35 / Wojek Investigator: count opponents who currently have
    /// strictly more cards in hand than the ability's controller.
    OpponentsWithLargerHands,
    /// Count the controller's goaded creatures, investigate in order, then clear
    /// the controller's current creatures' goad designations.
    GoadedCreaturesThenClear,
}

/// Permanent subject of `Operation::GiveControl`.
#[derive(Clone, Copy, Debug, Eq, PartialEq, Hash, Serialize, Deserialize)]
#[serde(deny_unknown_fields, tag = "kind", rename_all = "snake_case")]
pub enum ControlTarget {
    Source,
    Target { slot: u8 },
}

const MAX_CREATURE_TYPE_LEN: usize = 256;

/// Target set affected by `CreatureTypeChoiceEffect::SetSubtypes`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum CreatureTypeTargetSet {
    SourceZoneObject,
    Target0,
    SourceEnchantedPermanent,
    BattlefieldCreatures { controller_only: bool },
}

/// Stat delta amount for `CreatureTypeChoiceEffect::ModifyMatching`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum CreatureTypeAmount {
    Fixed(i32),
    CastX { coefficient: i32 },
}

/// Closed set of observed `chosen_creature_type_result` outcomes.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ChosenCreatureTypeResult {
    ControlledPermanentDraw,
    NonmatchingCreatureStats,
    NonmatchingCreatureReturn,
    ControlledCreaturePowerIndestructible,
    ControlledCreatureTreasure,
    OtherControlledPermanentProtection,
    TargetPlayerCreatureDrawAndLoss,
    OwnGraveyardCreatureReturn,
    RevealUntilEntry,
    ControlledCountRevealEntry,
}

/// Recipient set for `Operation::ChooseBasicLandType` (CR 305.7).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum BasicLandTypeTargetSet {
    /// `$target.0` (schema v1/v2/v3).
    Target0,
    /// Each land controlled by the resolving ability's controller (schema v4).
    ControlledLands,
}

/// Target life total value expression for `Operation::SetLifeTotal`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SetLifeTotalValue {
    Fixed(u32),
    TwiceCurrent,
    LowestActiveLife,
    HighestActiveLife,
    StartingLife,
    StartingLifeHalfRoundedUp,
    ControlledCreaturesCount,
    ControlledPermanentsCount,
    LibraryCount,
    ControlledCreatureMaxToughness,
    ControlledCreatureTotalToughness,
    SourceChargeCounters,
}

/// Which source characteristic is exchanged with a player's life total
/// under CR 701.12g (Tree of Perdition, Tree of Redemption, Evra, Halcyon Witness).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SourceLifeExchangeCharacteristic {
    Power,
    Toughness,
}

/// Each instruction reads the declared span of one creature clause.
/// Optional groups never create phantom slots or shift the following clause.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CreatureClauseAction {
    PlacePlusOneCounters { amount: u32 },
    ModifyFixedStats { power: i32, toughness: i32 },
    GainControlUntilEndOfTurn,
    Untap,
    HasteUntilEndOfTurn,
    CantBlockUntilEndOfTurn,
    CantBeBlockedUntilEndOfTurn,
}

/// Counter count mode for `Operation::AddCountersToTargets`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum MultiTargetCounterAmount {
    Fixed(u32),
    SplitTwo,
    /// Put announced X counters on each target (e.g. Strength of the Tajuru).
    AnnouncedX,
}

/// Source context for support-style counter distribution in `Operation::AddCountersToTargets`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SupportSourceContext {
    Permanent,
    Spell,
}

/// Delayed departure action scheduled by a reanimation followup.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ReanimateDeparture {
    Exile,
    Bounce,
    Sacrifice,
}

/// End-step timing for delayed departure triggers in a reanimation followup.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ReanimateEndStep {
    Next,
    ControllersNext,
}

/// Duration of haste granted by a reanimation followup.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ReanimateHasteDuration {
    ZoneObject,
    UntilEndOfTurn,
}

/// Delayed departure schedule attached to a reanimated permanent.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ReanimateDelayedDeparture {
    pub departure: ReanimateDeparture,
    pub end_step: ReanimateEndStep,
    #[serde(default, skip_serializing_if = "is_false")]
    pub exile_on_leave: bool,
}

/// Additive characteristics installed with the exact returned permanent (CR 611.2e).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ReanimatedForm {
    BlackZombie,
    Phyrexian,
    FlyingSpiritCreature,
}

impl ReanimatedForm {
    pub fn subtype(self) -> &'static str {
        match self {
            Self::BlackZombie => "zombie",
            Self::Phyrexian => "phyrexian",
            Self::FlyingSpiritCreature => "spirit",
        }
    }
}

/// A single creature return and its printed destination or post-arrival rider.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ReanimateCreatureRider {
    ExperienceThreshold,
    AngelCounters,
    DragonCounters,
    Suspect,
    LegendaryKeywordChoice,
    ChosenCreatureTypeFinality,
}

/// Subtype-matching bonus token payload for a reanimation followup.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ReanimateSubtypeBonusTokens {
    pub count: u32,
    pub subtype: String,
    pub token: CardId,
}

impl ReanimateSubtypeBonusTokens {
    pub fn validate(&self) -> Result<(), Error> {
        validate_positive_u32(
            self.count,
            "reanimate subtype bonus token count must be positive",
        )
        .map_err(invalid_artifact)?;
        if self.subtype.trim().is_empty() || self.subtype.trim() != self.subtype {
            return Err(invalid_artifact(
                "reanimate subtype bonus token subtype must be non-empty and trimmed",
            ));
        }
        if self.token.is_empty() {
            return Err(invalid_artifact(
                "reanimate subtype bonus token id must be non-empty",
            ));
        }
        Ok(())
    }
}

/// Base stat, entry counter, keyword, and subtype override for a reanimation followup.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ReanimateTransformOverride {
    pub base_power: i32,
    pub base_toughness: i32,
    pub entry_counter: EntryCounterOperand,
    pub keyword: Keyword,
    pub subtype: String,
}

impl ReanimateTransformOverride {
    pub fn validate(&self) -> Result<(), Error> {
        if self.base_power < 0 || self.base_toughness < 0 {
            return Err(invalid_artifact(
                "reanimate transform override base stats must be non-negative",
            ));
        }
        self.entry_counter.validate()?;
        if self.subtype.trim().is_empty() || self.subtype.trim() != self.subtype {
            return Err(invalid_artifact(
                "reanimate transform override subtype must be non-empty and trimmed",
            ));
        }
        Ok(())
    }
}

fn is_zero_i32(value: &i32) -> bool {
    *value == 0
}

/// Followup clauses applied when returning a card via reanimation.
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ReanimateFollowup {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub delayed_departure: Option<ReanimateDelayedDeparture>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub haste_duration: Option<ReanimateHasteDuration>,
    #[serde(default, skip_serializing_if = "is_false")]
    pub indestructible_own_turn_scry: bool,
    #[serde(default, skip_serializing_if = "is_zero_i32")]
    pub power_boost: i32,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub entry_counter: Option<EntryCounterOperand>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub subtype_bonus_tokens: Option<ReanimateSubtypeBonusTokens>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub transform_override: Option<ReanimateTransformOverride>,
}

impl ReanimateFollowup {
    pub fn is_empty(&self) -> bool {
        self.delayed_departure.is_none()
            && self.haste_duration.is_none()
            && !self.indestructible_own_turn_scry
            && self.power_boost == 0
            && self.entry_counter.is_none()
            && self.subtype_bonus_tokens.is_none()
            && self.transform_override.is_none()
    }

    pub fn validate(&self) -> Result<(), Error> {
        if self.is_empty() {
            return Err(invalid_artifact("reanimate followup must be non-empty"));
        }
        if let Some(entry) = self.entry_counter {
            entry.validate()?;
        }
        if let Some(bonus) = &self.subtype_bonus_tokens {
            bonus.validate()?;
        }
        if let Some(override_spec) = &self.transform_override {
            override_spec.validate()?;
        }
        Ok(())
    }
}

/// Controller policy for `$context.card` LKI reanimation.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ReanimateReturnController {
    ContextOwner,
    Controller,
}

/// Graveyard scope for attachment departure return instructions.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AttachmentReturnGraveyardScope {
    Any,
    Controller,
}

/// Return timing for attachment departure return instructions.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AttachmentReturnTiming {
    Immediate,
    NextEndStep,
}

/// Token source for `Operation::ChooseAttackingTokenDestinations`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum AttackingTokenSource {
    Fixed {
        token: CardId,
    },
    CopyOf {
        target: u8,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        copy_exception: Option<TokenCopyException>,
    },
}

/// Allowed attack destination scope for `Operation::ChooseAttackingTokenDestinations`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AttackDestinationScope {
    AnyOpponentOrPlaneswalker,
    OpponentPlayer,
    OpponentPlayerOrPlaneswalker,
    /// CR 508.4. Each token may independently attack a player, a
    /// planeswalker that player controls, or a battle they protect.
    ChooseAnyDefender,
    /// One group for each live opponent. Each group must attack its player.
    EachOpponentPlayer,
    /// One group per opponent. Members may also attack that player's planeswalkers.
    EachOpponentOrTheirPlaneswalker,
}

/// Event-carried object reference for `Operation::TapEventObject`,
/// `Operation::ProhibitNextUntapEventObject`, and `Operation::DestroyEventObject`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum EventObjectRef {
    PermanentObject,
    AttackingSource,
    DamagedPermanent,
    BlockCounterpart,
    DamageDealer,
    DamageDealerPermanent,
    EntryObject,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum NextUncounterableScope {
    Any,
    Creature,
    InstantOrSorcery,
}

/// Duration for a granted spell cost reduction or free-cast permission from
/// `Operation::GrantNextSpellCostReduction`.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum NextSpellCostDuration {
    /// Expires at the cleanup step of the current turn.
    #[default]
    UntilEndOfTurn,
    /// Expires at the beginning of the controller's next turn.
    UntilNextTurn,
}

impl NextSpellCostDuration {
    pub const fn is_default(&self) -> bool {
        matches!(self, Self::UntilEndOfTurn)
    }
}

/// Source creature characteristic read when resolving `NextSpellCostAmount::SourceCharacteristic`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SourceCostCharacteristic {
    Power,
    Toughness,
}

/// Amount producer for `Operation::GrantNextSpellCostReduction`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields, rename_all = "snake_case", tag = "kind")]
pub enum NextSpellCostAmount {
    /// Fixed generic mana reduction `{amount}`.
    Fixed { amount: u16 },
    /// Public query count resolved as this ability resolves (battlefield, controller scope).
    PublicQuery { query: ObjectPredicate },
    /// Source creature's current-or-last-known characteristic resolved as this ability resolves.
    SourceCharacteristic { characteristic: SourceCostCharacteristic },
    /// Undaunted (CR 702.125a): `{1}` less for each live opponent.
    OpponentCount,
    /// One-shot free cast (CR 118.9): cast without paying its mana cost.
    WithoutManaCost,
}

impl NextSpellCostAmount {
    pub fn validate(&self) -> Result<(), Error> {
        match self {
            Self::Fixed { .. } | Self::SourceCharacteristic { .. } | Self::OpponentCount | Self::WithoutManaCost => Ok(()),
            Self::PublicQuery { query } => {
                query.validate()?;
                if query.zones != [Zone::Battlefield] {
                    return Err(invalid_artifact(
                        "grant_next_spell_cost_reduction public_query requires battlefield zone",
                    ));
                }
                Ok(())
            }
        }
    }
}

/// A bounded cast-trigger grant or the payment keyword on the next cast.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CastBenefit {
    CreatureCascade,
    NoncreatureCascade,
    InstantCascade,
    SorceryCascade,
    HandCascadeThisTurn,
    Improvise,
}

pub fn validate_cast_benefits(benefits: &[CastBenefit]) -> Result<(), Error> {
    use CastBenefit::*;
    if matches!(benefits,
        [CreatureCascade | NoncreatureCascade | HandCascadeThisTurn | Improvise]
        | [InstantCascade, SorceryCascade])
    {
        Ok(())
    } else {
        Err(invalid_artifact("unsupported cast benefit composition"))
    }
}

/// Single granted spell cost modifier entry inside `Operation::GrantNextSpellCostReduction`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct NextSpellCostGrant {
    pub predicate: ObjectPredicate,
    pub amount: NextSpellCostAmount,
    #[serde(default, skip_serializing_if = "is_false")]
    pub face_down_only: bool,
    /// When `false`, consumed by the next matching spell cast.
    /// When `true`, applies to every matching spell cast until expiration.
    #[serde(default, skip_serializing_if = "is_false")]
    pub recurring: bool,
    #[serde(default, skip_serializing_if = "NextSpellCostDuration::is_default")]
    pub duration: NextSpellCostDuration,
}

impl NextSpellCostGrant {
    pub fn validate(&self) -> Result<(), Error> {
        self.predicate.validate()?;
        if self.predicate.zones != [np_game_types::object::Zone::Stack]
            || self.predicate.owner.is_some() || self.predicate.exclude_source
        {
            return Err(invalid_artifact("next spell grants require the projected stack subject"));
        }
        self.amount.validate()?;
        if matches!(self.amount, NextSpellCostAmount::WithoutManaCost)
            && (self.recurring || self.duration != NextSpellCostDuration::UntilEndOfTurn || self.face_down_only)
        {
            return Err(invalid_artifact(
                "grant_next_spell_cost_reduction without_mana_cost must be one-shot until end of turn",
            ));
        }
        Ok(())
    }
}

/// Subject binding for `Operation::RemoveFromCombat` (CR 506.4).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum RemoveFromCombatSubject {
    /// The same battlefield occurrence that attacked and produced this trigger.
    AttackingSource,
    /// An announced target permanent slot (e.g. Labyrinth of Skophos, Spires of Orazca).
    Target { slot: u8 },
    /// The blocked attacking creature carried by a `creature.becomes_blocked` trigger
    /// (`$event.permanent_object`, e.g. Gustcloak Runner / Gustcloak Savior).
    EventBlockedAttacker,
}

/// Follow-up action applied after `Operation::DestroyAllWithFollowup` destroys permanents.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum DestroyAllFollowup {
    GainLifePerDestroyed { multiplier: u32 },
    GainLifeEqualToDestroyedCreatureToughness,
    LoseLifePerDestroyed { multiplier: u32 },
    CreateTokenPerDestroyed { token: CardId, tapped: bool },
    AddSourceCountersPerDestroyed { counter: CounterKind, amount: u32 },
    DrawPerDestroyed { amount: u32 },
    CullingRitualMana,
    SeedsOfInnocenceLife,
    DeadlyTempestLifeLoss,
    NecromanticSelectionReturn,
}

impl DestroyAllFollowup {
    pub fn validate(&self) -> Result<(), Error> {
        match self {
            Self::GainLifePerDestroyed { multiplier } | Self::LoseLifePerDestroyed { multiplier } => validate_positive_u32(
                *multiplier,
                "destroy-all life multiplier must be positive",
            )
            .map_err(invalid_artifact),
            Self::CreateTokenPerDestroyed { token, .. } => {
                if token.is_empty() {
                    return Err(invalid_artifact(
                        "destroy-all followup token definition id must be non-empty",
                    ));
                }
                Ok(())
            }
            Self::AddSourceCountersPerDestroyed { amount, .. } => validate_positive_u32(
                *amount,
                "destroy-all counter amount must be positive",
            )
            .map_err(invalid_artifact),
            Self::DrawPerDestroyed { amount } => {
                validate_positive_u32(*amount, "destroy-all draw amount must be positive")
                    .map_err(invalid_artifact)
            }
            Self::GainLifeEqualToDestroyedCreatureToughness
            | Self::CullingRitualMana
            | Self::SeedsOfInnocenceLife
            | Self::DeadlyTempestLifeLoss
            | Self::NecromanticSelectionReturn => Ok(()),
        }
    }
}

/// Incarnation scope whose subsequent death is replaced with exile by
/// `Operation::DamageWithDeathExile`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum DeathExileScope {
    TargetIncarnation,
    TargetCreatureOrPlaneswalkerIncarnation,
    DealtCreatureIncarnations,
    DealtPermanentIncarnations,
}

/// Serde-serializable mirror of [`PowerDamageParticipant`] for
/// `Operation::CreaturePowerDamageBy`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum PowerDamageParticipantRef {
    Target { slot: u8 },
    ControllerOfTarget { slot: u8 },
    Source,
    EachCreature,
    EachOtherCreature,
    /// The individual source of each hit in a simultaneous self-damage cohort.
    Itself,
}

impl PowerDamageParticipantRef {
    pub const fn target_slot(self) -> Option<usize> {
        match self {
            Self::Target { slot } | Self::ControllerOfTarget { slot } => Some(slot as usize),
            Self::Source | Self::EachCreature | Self::EachOtherCreature | Self::Itself => None,
        }
    }
}

impl From<PowerDamageParticipantRef> for PowerDamageParticipant {
    fn from(value: PowerDamageParticipantRef) -> Self {
        match value {
            PowerDamageParticipantRef::Target { slot } => Self::Target(slot),
            PowerDamageParticipantRef::ControllerOfTarget { slot } => Self::ControllerOfTarget(slot),
            PowerDamageParticipantRef::Source => Self::Source,
            PowerDamageParticipantRef::EachCreature => Self::EachCreature,
            PowerDamageParticipantRef::EachOtherCreature => Self::EachOtherCreature,
            PowerDamageParticipantRef::Itself => Self::Itself,
        }
    }
}

impl From<PowerDamageParticipant> for PowerDamageParticipantRef {
    fn from(value: PowerDamageParticipant) -> Self {
        match value {
            PowerDamageParticipant::Target(slot) => Self::Target { slot },
            PowerDamageParticipant::ControllerOfTarget(slot) => Self::ControllerOfTarget { slot },
            PowerDamageParticipant::Source => Self::Source,
            PowerDamageParticipant::EachCreature => Self::EachCreature,
            PowerDamageParticipant::EachOtherCreature => Self::EachOtherCreature,
            PowerDamageParticipant::Itself => Self::Itself,
        }
    }
}

/// Source predicate for `Operation::ChooseDamageSource`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum ChooseDamageSourcePredicate {
    Object { predicate: ObjectPredicate },
    SourceEntryDesignation { designation: String },
}

impl ChooseDamageSourcePredicate {
    pub fn validate(&self) -> Result<(), Error> {
        match self {
            Self::Object { predicate } => predicate.validate(),
            Self::SourceEntryDesignation { designation } => {
                if designation.trim().is_empty() {
                    return Err(invalid_artifact(
                        "choose_damage_source designation must be non-empty",
                    ));
                }
                Ok(())
            }
        }
    }
}

/// Receiver and model scope for `Operation::CopyUntilEndOfTurn` (CR 707.2).
///
/// Mirrors the primary closed families observed in `w9_copy_clone_phase.rs` and
/// `w9_exact_copy_phase_ops.rs`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum PublicObjectChoice {
    ControlledCreatureIndestructible,
    EquippedCreatureTapState,
    OwnedFaceUpArtifactToHand,
    GreatestPowerDestroyEachOpponent,
    LeastPowerDestroy,
    GreatestPowerExileTargetOpponent,
    OpponentLoneBlocker,
    ControllerDamageRedirection,
    ControlledLandToHand,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum TemporaryCopyScope {
    SourceFromTarget {
        model: u8,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        copy_exception: Option<TokenCopyException>,
    },
    SourceFromGraveyardTarget {
        model: u8,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        copy_exception: Option<TokenCopyException>,
    },
    TargetFromTarget {
        receiver: u8,
        model: u8,
    },
    OtherControlledCreaturesNonlegendary {
        model: u8,
    },
    AllOtherCreatures {
        model: u8,
    },
    AllOtherCreaturesNonlegendary {
        model: u8,
    },
    OtherControlledArtifacts {
        model: u8,
    },
}

impl TemporaryCopyScope {
    pub fn validate(&self) -> Result<(), Error> {
        match self {
            Self::SourceFromTarget { copy_exception, .. }
            | Self::SourceFromGraveyardTarget { copy_exception, .. } => {
                if let Some(exc) = copy_exception {
                    exc.validate()?;
                }
                Ok(())
            }
            Self::TargetFromTarget { .. }
            | Self::OtherControlledCreaturesNonlegendary { .. }
            | Self::AllOtherCreatures { .. }
            | Self::AllOtherCreaturesNonlegendary { .. }
            | Self::OtherControlledArtifacts { .. } => Ok(()),
        }
    }

    pub const fn target_slot(&self) -> Option<usize> {
        match self {
            Self::SourceFromTarget { model, .. }
            | Self::SourceFromGraveyardTarget { model, .. }
            | Self::OtherControlledCreaturesNonlegendary { model }
            | Self::AllOtherCreatures { model }
            | Self::AllOtherCreaturesNonlegendary { model }
            | Self::OtherControlledArtifacts { model } => Some(*model as usize),
            Self::TargetFromTarget { receiver, .. } => Some(*receiver as usize),
        }
    }

    pub fn target_slots(&self) -> Vec<usize> {
        match self {
            Self::TargetFromTarget { receiver, model } => {
                let first = usize::from(*receiver);
                let second = usize::from(*model);
                if first == second {
                    vec![first]
                } else {
                    vec![first, second]
                }
            }
            _ => self.target_slot().into_iter().collect(),
        }
    }
}

/// Target-bound battlefield selection scope for
/// [`Operation::ModifyTargetBoundSelection`] (CR 201.2, CR 611.2c).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum TargetBoundSelection {
    /// Target permanent and every other battlefield permanent matching `predicate`
    /// that shares its current name (CR 201.2; face-down permanents have no name).
    SameNameAsTarget {
        target: u8,
        predicate: ObjectPredicate,
    },
    /// Every battlefield permanent matching `predicate` currently controlled by
    /// the targeted player (CR 611.2c).
    ControlledByTargetPlayer {
        target: u8,
        predicate: ObjectPredicate,
    },
}

/// Controller filter for `Operation::ChooseUntapLands` (CR 701.26b).
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum UntapLandsControllerScope {
    Any,
    Controller,
    ScheduledUpkeepPlayer,
}

/// Follow-up effect for `Operation::RevealColoredHandThenEffect`:
/// - Schema v1 (5 *Scent* spells + 5 *Seer* creatures): reveal any number of
///   cards matching `color`, scaling the follow-up by the revealed count `N`.
/// - Schema v2 (*Vault 21: House Gambit*): reveal up to `maximum` nonland cards
///   from hand; create a Treasure for each revealed card sharing a mana value
///   with another revealed card.
/// - Schema v3 (*Sarkhan, Dragon Ascendant*): optionally behold a permanent
///   you control or hand card with `subtype` to create a Treasure token.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum ColoredHandFollowup {
    ModifyTargetStatsUntilEndOfTurn {
        target: u8,
        power_coefficient: i32,
        toughness_coefficient: i32,
    },
    GainLife {
        coefficient: i32,
    },
    DealDamage {
        target: u8,
        coefficient: i32,
    },
    CounterUnlessPay {
        target: u8,
        generic_coefficient: u32,
    },
    MatchingManaValueTreasures {
        maximum: u8,
        treasure_token: CardId,
    },
    BeholdSubtypeTreasure {
        subtype: String,
        treasure_token: CardId,
    },
}

/// Owner scope for `Operation::PutGraveyardTargetsInLibrary`.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum GraveyardTargetScope {
    /// Cards in the resolving controller's graveyard (`owner == controller`).
    #[default]
    Own,
    /// Cards in an opponent's graveyard (`owner != controller`).
    Opponent,
    /// A required player target and an optional group from that player's graveyard.
    AnnouncedPlayer,
}

impl GraveyardTargetScope {
    pub fn is_own(&self) -> bool {
        matches!(self, Self::Own)
    }
}

/// Closed scope for temporary instant-timing cast/play permissions (`grant_cast_permission`).
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TemporaryCastTimingScope {
    Spells,
    CreatureSpells,
    SorcerySpells,
    NextSorcery,
    NextCreatureCard,
    NextChosenType,
}

/// Phase discriminator for paired controlled-subtype death-to-linked-exile cast grants.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LinkedDeathCastPhase {
    Exile,
    Grant,
}

/// Closed typed operand for `Operation::GrantCastPermission` (schema v6+).
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum CastPermissionGrant {
    ProhibitOpponentSpellsThisTurn,
    ProhibitOpponentNoncreatureSpellsThisTurn,
    ProhibitAllNoncreatureSpellsThisTurn,
    ProhibitTargetPlayerSpellsThisTurn { creature_only: bool },
    ProhibitDefendingPlayerSpellsThisTurn,
    ProhibitCounterTargetControllerSpellsThisTurn,
    /// Controller may cast/play matching cards as though they had flash.
    TemporaryTiming {
        scope: TemporaryCastTimingScope,
        #[serde(default, skip_serializing_if = "is_false")]
        until_controller_next_turn: bool,
    },
    /// Controller may cast one creature spell from their own graveyard this turn.
    OneOwnedGraveyardCreature,
    /// Dynamic permission for the controller's graveyard paired with an exile replacement.
    OwnedGraveyardTurnWithExile,
    /// Dynamic casting permission paired with an exile replacement.
    OwnedGraveyardCastTurnWithExile,
    /// Only legendary card incarnations present at resolution receive this permission.
    CurrentOwnedLegendaryGraveyardCards,
    /// Flashback at printed face mana cost for the selected card or currently present spell set.
    GrantOwnGraveyardFlashback { target: Option<u8> },
    /// Controller may cast the targeted owned graveyard card this turn (timing rules apply).
    OwnedGraveyardCard {
        target: u8,
        types_any: Vec<CardType>,
    },
    /// Until end of turn, controller may look at and play cards from the top of their library,
    /// paying life equal to a spell's mana value rather than its mana cost.
    LibraryTopLifePlayTurn,
    /// Paired controlled-subtype death exile and one-use linked-exile creature cast grant.
    LinkedSubtypeDeathCast {
        binding_id: String,
        phase: LinkedDeathCastPhase,
    },
}

impl CastPermissionGrant {
    pub fn validate(&self) -> Result<(), Error> {
        match self {
            Self::TemporaryTiming {
                scope,
                until_controller_next_turn,
            } => {
                if *until_controller_next_turn && *scope != TemporaryCastTimingScope::SorcerySpells
                {
                    return Err(invalid_artifact(
                        "until_controller_next_turn temporary cast timing requires sorcery_spells scope",
                    ));
                }
                Ok(())
            }
            Self::ProhibitOpponentSpellsThisTurn
            | Self::ProhibitOpponentNoncreatureSpellsThisTurn
            | Self::ProhibitAllNoncreatureSpellsThisTurn
            | Self::ProhibitTargetPlayerSpellsThisTurn { .. }
            | Self::ProhibitDefendingPlayerSpellsThisTurn
            | Self::ProhibitCounterTargetControllerSpellsThisTurn
            | Self::OneOwnedGraveyardCreature
            | Self::OwnedGraveyardTurnWithExile
            | Self::OwnedGraveyardCastTurnWithExile
            | Self::CurrentOwnedLegendaryGraveyardCards
            | Self::LibraryTopLifePlayTurn
            | Self::GrantOwnGraveyardFlashback { target: None | Some(0) } => Ok(()),
            Self::GrantOwnGraveyardFlashback { .. } =>
                Err(invalid_artifact("graveyard flashback may bind target zero only")),
            Self::OwnedGraveyardCard { types_any, .. } => {
                if types_any.is_empty() {
                    return Err(invalid_artifact(
                        "OwnedGraveyardCard grant requires non-empty types_any",
                    ));
                }
                let mut seen = BTreeSet::new();
                for &card_type in types_any {
                    if card_type == CardType::Land {
                        return Err(invalid_artifact(
                            "OwnedGraveyardCard grant cannot include Land in types_any",
                        ));
                    }
                    if !seen.insert(card_type) {
                        return Err(invalid_artifact(
                            "OwnedGraveyardCard grant repeats a card type in types_any",
                        ));
                    }
                }
                Ok(())
            }
            Self::LinkedSubtypeDeathCast { binding_id, .. } => {
                let trimmed = binding_id.trim();
                if trimmed.is_empty()
                    || trimmed != binding_id
                    || trimmed.chars().count() > 256
                    || trimmed.chars().any(char::is_control)
                {
                    return Err(invalid_artifact(
                        "LinkedSubtypeDeathCast binding_id must be a non-empty trimmed string without control characters",
                    ));
                }
                Ok(())
            }
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum CreatureDestructionCondition {
    Tapped,
    ManaValueWithBattlefieldDeparture { maximum: u8, raised_maximum: u8 },
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AttachedDestructionScope {
    EquipmentOnCreature,
    AurasOnLand,
    AurasEquipmentOnCreature,
    FlyingCreatureAndEquipment,
    CreaturesAndAttached,
}

impl AttachedDestructionScope {
    pub fn accepts_targets(self, targets: &[TargetRequirement]) -> bool {
        if self == Self::CreaturesAndAttached {
            return targets.is_empty();
        }
        match targets {
            [TargetRequirement::Creature] => matches!(self,
                Self::EquipmentOnCreature | Self::AurasEquipmentOnCreature),
            [TargetRequirement::Object { predicate }] if predicate.zones == [Zone::Battlefield] => {
                let host = if self == Self::AurasOnLand { CardType::Land } else { CardType::Creature };
                (predicate.types_all.contains(&host) || predicate.types_any == [host])
                    && (self != Self::FlyingCreatureAndEquipment
                        || predicate.keywords_all.contains(&Keyword::Flying))
            }
            _ => false,
        }
    }
}

/// The player relation is resolved once, immediately before selecting creatures.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum GoadCreatureScope {
    Opponents,
    TargetPlayer,
    CombatDamageRecipient,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CounterSetFollowup {
    Vigilance,
    Untap,
    Trample,
    FlyingUntilNextTurn,
    EnteredCreaturesDrawAtTwo,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AttackerCount {
    OtherControlledCreatures,
    OtherAttackersSharingCreatureType,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TokenPlayerMeasure {
    TotalRadCounters,
    OpponentsWithLessLife,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CreatureSubtypeSet {
    All,
    None,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SubtypeSetRecipients {
    OneCreature,
    UpToTwoCreatures,
    TargetPlayersCreatures,
}

/// Closed changes whose lifetime is tied to the ability controller, not the creature.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum NextTurnCreatureChange {
    PowerPenaltyFour,
    CantAttack,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TombChoiceRoom {
    VeilsOfFear,
    SandfallCell,
    Oubliette,
}

/// A simultaneous public graveyard exile followed by copies of the committed arrivals.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum GraveyardExileCopies {
    OneZombie,
    OptionalDemon,
    AnnouncedZombies,
}

impl GraveyardExileCopies {
    pub fn target_group(self) -> np_program_targets::action_targets::TargetGroup {
        use np_program_targets::action_targets::{TargetCount, TargetGroup, TargetGroupId, TargetRequirement};
        use np_game_types::object::Zone;
        let predicate = ObjectPredicate {
            zones: vec![Zone::Graveyard],
            types_any: vec![CardType::Creature],
            ..Default::default()
        };
        let public = || TargetRequirement::AnyGraveyard {
            predicate: predicate.clone(), maximum_mana_value: None,
        };
        let (requirement, count) = match self {
            Self::OneZombie => (public(), TargetCount::Fixed(1)),
            Self::OptionalDemon => (public(), TargetCount::UpTo(1)),
            Self::AnnouncedZombies => (
                TargetRequirement::OwnGraveyard { predicate: predicate.clone(), maximum_mana_value: None },
                TargetCount::AnnouncedX { minimum: 0, coefficient: 1, up_to: false },
            ),
        };
        TargetGroup::new(TargetGroupId(0), requirement, count)
    }

    pub fn exception(self) -> TokenCopyException {
        let (toughness, subtype) = match self {
            Self::OneZombie | Self::AnnouncedZombies => (4, "zombie"),
            Self::OptionalDemon => (5, "demon"),
        };
        TokenCopyException {
            set_colors: Some(vec![ManaColor::Black]),
            set_creature_subtypes: Some(vec![subtype.to_owned()]),
            power: Some(toughness),
            toughness: Some(toughness),
            ..Default::default()
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AirbendSubjects {
    Nonland,
    OptionalCreature,
    OtherCreature,
    ControlledCreature,
    OtherControlledNonlands,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum DrawResultSource {
    OtherCreatureDiedThisTurn,
    CombatHitPlayers,
    UpkeepSourceCounters,
    RevealedOpponentHand { land: np_program_queries::land_types::BasicLandType },
}

impl DrawResultSource {
    pub fn land_color(land: np_program_queries::land_types::BasicLandType) -> np_game_types::card::ManaColor {
        use np_program_queries::land_types::BasicLandType;
        use np_game_types::card::ManaColor;
        match land {
            BasicLandType::Plains => ManaColor::White,
            BasicLandType::Island => ManaColor::Blue,
            BasicLandType::Swamp => ManaColor::Black,
            BasicLandType::Mountain => ManaColor::Red,
            BasicLandType::Forest => ManaColor::Green,
        }
    }
}

/// Scalar creature modifiers that carry a second consequence or require an
/// exact game-state quantity at resolution.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum CreatureModifierPlan {
    TrampleAndMustBeBlocked,
    FlyingAndSpiderLife,
    GrowAndDrawIfToxic,
    CombatGrowthIfToxic,
    FlyingAndAllSubtypesBaseFour,
    ShrinkByTargetControllerHand,
    ShrinkAndExileOnDeath { amount: u8 },
    ShrinkByGraveyardCreaturesAndExileOnDeath,
    GrowBySameNameInGraveyard { name: String },
}

/// Modifier packages on the resolving controller's current creatures.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CreatureCohortModifierPlan {
    GrowAndMustBeBlocked,
    GrowWithCitizenVigilance,
    IndestructibleWithMainPhaseGrowth,
}

/// Fixed set captured by a resolving untap prohibition.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum UntapSnapshotScope {
    AttackingCreatures,
    TargetPlayerLands,
    TargetOpponentCreaturesAndLands,
}

/// One unit of a cumulative upkeep price. A selectable unit may repeat a recipient.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum UpkeepUnitCost {
    PlaceMinusCounterOnSource,
    PlacePlusCounterOnOpposingCreature,
    OpponentGainsLife,
}

/// Individual resolution mana symbols whose payment is still chosen by the controller.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum FlexibleManaPrice {
    Hybrid { colors: [ManaColor; 2], count: u16 },
    ManaAndLife { mana: ManaCost, life: u32 },
}

impl FlexibleManaPrice {
    pub fn validate(self) -> Result<(), Error> {
        match self {
            Self::Hybrid { colors, count } if (1..=2).contains(&count)
                && colors[0] < colors[1] && !colors.contains(&ManaColor::Colorless) => Ok(()),
            Self::ManaAndLife { mana, life } if life > 0 && life <= i32::MAX as u32 =>
                validate_nonzero_mana_cost(mana, "combined mana and life must include mana"),
            _ => Err(invalid_artifact("invalid flexible resolution mana price")),
        }
    }
}

/// Quantity for the paired base power and toughness of an animated land.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LandAnimationBase {
    PaidX,
    GreatestOwnedCommanderManaValue,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum PublicDrawCount {
    TargetBasicLandTypes,
    TargetGraveyardCreaturesThenControllerLifeLoss,
    ControllerArtifactsThenTargetLifeLoss,
    TargetHalfLibraryThenHalfLife,
    OpponentsWithAtMostOneCard,
    DepartingCreatureToken,
    ControllerToughnessThresholds,
}

impl PublicDrawCount {
    pub const fn uses_player_target(self) -> bool {
        !matches!(self, Self::OpponentsWithAtMostOneCard | Self::DepartingCreatureToken
            | Self::ControllerToughnessThresholds)
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum DrawOfferSeats {
    All,
    ControllerOpponents,
    CasterOpponents,
    TargetOpponent,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum DrawOfferResult {
    Draw,
    DrawThenGainLife,
    MatchedTokens { token: CardId, paid_x: bool },
    MatchedDrawAndTokens { token: CardId },
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DrawOffer {
    pub seats: DrawOfferSeats,
    pub result: DrawOfferResult,
}

impl DrawOffer {
    pub fn token(&self) -> Option<&CardId> {
        match &self.result {
            DrawOfferResult::MatchedTokens { token, .. } | DrawOfferResult::MatchedDrawAndTokens { token } =>
                Some(token),
            _ => None,
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum OptionalHandRedrawPlan {
    Table { draw: u16, #[serde(default, skip_serializing_if = "Option::is_none")]
        damage_to_discarding_opponents: Option<u16> },
    ControllerForTargetDamage { target: u8 },
}

/// Destination zone for `Operation::ChooseGraveyardCardToZone`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum GraveyardReturnDestination {
    Hand,
    Battlefield,
    ExileWithLifeForType { card_type: CardType, amount: u32 },
}

/// Player whose graveyard is searched and who makes the card selection.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields, rename_all = "snake_case", tag = "kind")]
pub enum GraveyardReturnActor {
    Controller,
    BoundTarget { slot: u8 },
    ChosenOpponent,
}

/// Closed typed specification for `Operation::ChooseGraveyardCardToZone`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct ChooseGraveyardReturnSpec {
    pub actor: GraveyardReturnActor,
    pub destination: GraveyardReturnDestination,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub types_any: Vec<CardType>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub types_all: Vec<CardType>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub alternate_subtype: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub excluded_creature_subtype: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub mana_value_max: Option<u32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub total_mana_value_max: Option<u32>,
    /// Maximum number of cards to choose; `None` means any number.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub max_count: Option<u32>,
    #[serde(default, skip_serializing_if = "is_false")]
    pub tapped: bool,
    #[serde(default, skip_serializing_if = "is_false")]
    pub optional: bool,
    #[serde(default, skip_serializing_if = "is_false")]
    pub greatest_power_only: bool,
    #[serde(default, skip_serializing_if = "is_false")]
    pub different_names: bool,
    #[serde(default, skip_serializing_if = "is_false")]
    pub draw_if_none_returned: bool,
}

impl ChooseGraveyardReturnSpec {
    pub fn exile_with_life(card_type: CardType, amount: u32) -> Self {
        Self {
            actor: GraveyardReturnActor::BoundTarget { slot: 0 },
            destination: GraveyardReturnDestination::ExileWithLifeForType { card_type, amount },
            types_any: Vec::new(),
            types_all: Vec::new(),
            alternate_subtype: None,
            excluded_creature_subtype: None,
            mana_value_max: None,
            total_mana_value_max: None,
            max_count: Some(1),
            tapped: false,
            optional: false,
            greatest_power_only: false,
            different_names: false,
            draw_if_none_returned: false,
        }
    }

    pub fn validate(&self) -> Result<(), Error> {
        if let GraveyardReturnDestination::ExileWithLifeForType { card_type, amount } = self.destination
            && (amount == 0 || *self != Self::exile_with_life(card_type, amount))
        {
            return Err(invalid_artifact("conditional graveyard exile requires a mandatory target-player choice of one unfiltered card"));
        }
        if self.max_count == Some(0) {
            return Err(invalid_artifact(
                "choose_graveyard_card_to_zone max_count must be positive",
            ));
        }
        if self.tapped && self.destination != GraveyardReturnDestination::Battlefield {
            return Err(invalid_artifact(
                "choose_graveyard_card_to_zone cannot return cards to hand tapped",
            ));
        }
        if let Some(sub) = self.alternate_subtype.as_deref()
            && sub.trim().is_empty()
        {
            return Err(invalid_artifact(
                "choose_graveyard_card_to_zone alternate_subtype must not be empty",
            ));
        }
        if let Some(sub) = self.excluded_creature_subtype.as_deref()
            && sub.trim().is_empty()
        {
            return Err(invalid_artifact(
                "choose_graveyard_card_to_zone excluded_creature_subtype must not be empty",
            ));
        }
        if self.greatest_power_only {
            let includes_creature = self.types_any.contains(&CardType::Creature)
                || self.types_all.contains(&CardType::Creature);
            if !includes_creature || self.max_count != Some(1) {
                return Err(invalid_artifact(
                    "choose_graveyard_card_to_zone greatest_power_only requires creature filter and max_count == 1",
                ));
            }
        }
        if self.different_names && self.max_count == Some(1) {
            return Err(invalid_artifact(
                "choose_graveyard_card_to_zone different_names requires multi-card selection",
            ));
        }
        if self.total_mana_value_max.is_some() && self.max_count == Some(1) {
            return Err(invalid_artifact(
                "choose_graveyard_card_to_zone total_mana_value_max requires multi-card selection",
            ));
        }
        if self.draw_if_none_returned && self.destination != GraveyardReturnDestination::Hand {
            return Err(invalid_artifact(
                "choose_graveyard_card_to_zone draw_if_none_returned requires hand destination",
            ));
        }
        if matches!(self.actor, GraveyardReturnActor::ChosenOpponent)
            && self.destination != GraveyardReturnDestination::Hand
        {
            return Err(invalid_artifact(
                "choose_graveyard_card_to_zone chosen_opponent requires hand destination",
            ));
        }
        Ok(())
    }
}

/// Owner relation for cards cast from a graveyard during resolution.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum GraveyardSpellOwner {
    You,
    Opponent,
    Any,
}

/// Exile-replacement policy for a spell cast from a graveyard (CR 608.2g / CR 614.1a).
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum GraveyardSpellExile {
    #[default]
    None,
    SpellToGraveyard,
    NonpermanentSpellToGraveyard,
}

/// Payment mode for a spell cast from a graveyard during resolution.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum GraveyardSpellPayment {
    #[default]
    WithoutManaCost,
    PaidAnyManaType,
    FirstSpellThisTurnPaid,
}

/// How the graveyard card to cast is selected.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum GraveyardSpellSource {
    Target {
        slot: u8,
    },
    ChooseFromGraveyard {
        types_any: Vec<CardType>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        mana_value_max: Option<u32>,
    },
}

/// Origin zone for `Operation::BoundedHandCast`.
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum BoundedHandCastOrigin {
    #[default]
    ControllerHand,
    ControllerCommandCommander,
}

impl BoundedHandCastOrigin {
    pub fn is_default(&self) -> bool {
        *self == Self::ControllerHand
    }
}

/// Mana-value ceiling for `Operation::BoundedHandCast`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum BoundedHandCastLimit {
    None,
    Amount(AmountExpr),
    SourceCounter { counter: String },
    CommittedCastManaValue,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CurrentTurnGraveyardReturn {
    OwnCardsToHand,
    OwnCreaturesToHand,
    AllCreaturesToBattlefield,
    OwnPermanentsToOwnerBattlefield,
    AllArtifactsCreaturesEnchantmentsLandsToOwnerBattlefield,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum PublicZoneFollowupAction {
    GrantHasteToArrivals,
    GainLifePerCard { amount_per_card: u32 },
    AddSourceCountersPerCard {
        counter: CounterKind,
        amount_per_card: u32,
    },
    CreateTokenPerCard {
        token: CardId,
        quantity_per_card: u32,
    },
    LoseLifeEachOpponentPerCard { amount_per_card: u32 },
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CreatureDamageCohort {
    SameControllerForOne,
    SharesColorWithLifeGain,
}
