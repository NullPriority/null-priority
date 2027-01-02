//! Closed operands for the one native instruction executor.

use np_program_queries::land_types::BasicLandType;
use super::action_targets::{
    TargetGroup, TargetRequirement, is_false, validate_positive_u32,
};
use super::allocated_damage::AllocatedDamage;
use super::emblem::CreateEmblemSpec;
use super::instruction_path::EffectCondition;
use super::library::LibraryInstruction;
use super::private_selection::{ApnapSelection, HandSelection};
use super::quantity::{AmountExpr, BoundAmountRef};
pub use super::recipient::RecipientRef;
use super::recipient::{
    CompanionGain, DamageBatch, DestructionBatch, LifeBatch, OptionalControlled,
    RegenerationPolicy,
};
use super::token::TokenDefinition;
use super::{
    AbilityId, CardId, CardType, ControllerRelation, Keyword, ManaColor, ManaCost,
    ManaSpendRestriction, ObjectPredicate,
};
use np_program_combat::{CreatureDamageMode, PowerDamageParticipant};
use crate::layer_spec::{Duration, Modifier};
use np_game_types::object::{ExileLinkLifetime, LibraryPosition, Zone};
use np_game_types::counter::PlayerCounterName;
use np_game_types::error::Error;
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;



fn validate_token_recipient_and_flags(
    recipient: Option<&RecipientRef>,
    attacking: bool,
) -> Result<(), Error> {
    if let Some(recipient) = recipient {
        recipient.validate()?;
        if !is_player_recipient(recipient) {
            return Err(invalid_artifact(
                "token creation recipient must be a player recipient",
            ));
        }
        if attacking && *recipient != RecipientRef::Controller {
            return Err(invalid_artifact(
                "attacking token creation requires controller recipient",
            ));
        }
    }
    Ok(())
}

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

fn one_entry_counter() -> u32 {
    1
}

fn is_one_entry_counter(count: &u32) -> bool {
    *count == one_entry_counter()
}


pub use np_program_queries::counters::{CounterKind, CounterKeyword};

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
    pub fn announced_group(self) -> Option<super::action_targets::TargetGroup> {
        use super::action_targets::{TargetCount, TargetGroup, TargetGroupId, TargetRequirement};
        let (controller, types_any, count) = match self {
            Self::AnnouncedOpposingCreatures => return Some(Self::opposing_creature_group()),
            Self::AnnouncedControlledHastyCopies => (
                super::ControllerRelation::ContextController,
                vec![CardType::Creature],
                TargetCount::AnyNumber { minimum: 0 },
            ),
            Self::BoundedOpposingTemporaryCopies => (
                super::ControllerRelation::Opponent,
                vec![CardType::Creature],
                TargetCount::UpTo(2),
            ),
            Self::AnnouncedPermanentMulticopies => (
                super::ControllerRelation::Any,
                Vec::new(),
                TargetCount::AnnouncedX { minimum: 0, coefficient: 1, up_to: false },
            ),
            _ => return None,
        };
        Some(TargetGroup::new(TargetGroupId(0), TargetRequirement::Object {
            predicate: ObjectPredicate { zones: vec![Zone::Battlefield], controller, types_any, ..Default::default() },
        }, count))
    }

    pub fn accepts_copy_batch_cost(self, cost: Option<&super::CostSpec>) -> bool {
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
    pub fn opposing_creature_group() -> super::action_targets::TargetGroup {
        use super::action_targets::{TargetCount, TargetGroup, TargetGroupId, TargetRequirement};
        let mut group = TargetGroup::new(
            TargetGroupId(0),
            TargetRequirement::Object { predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_any: vec![CardType::Creature],
                controller: super::ControllerRelation::Opponent,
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
    pub(super) fn is_default(&self) -> bool {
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

/// A conditional counter either replaces its successful destination or
/// schedules exactly one authenticated child after the payer answers.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "when", rename_all = "snake_case", deny_unknown_fields)]
pub enum CounterPaymentResult {
    Exile,
    Always { effect: Box<Operation> },
    Paid { effect: Box<Operation> },
}

impl CounterPaymentResult {
    pub fn effect(&self) -> Option<&Operation> {
        match self {
            Self::Exile => None,
            Self::Always { effect } | Self::Paid { effect } => Some(effect.as_ref()),
        }
    }

    pub fn validate_with(
        &self,
        amount: &AmountExpr,
        validate_op: impl FnOnce(&Operation) -> Result<(), Error>,
    ) -> Result<(), Error> {
        use super::private_selection::{ApnapAction, ApnapZone};
        let fixed = matches!(amount, AmountExpr::Fixed(1..=65535));
        let announced = matches!(amount, AmountExpr::Captured(BoundAmountRef::AnnouncedX));
        let supported = match self {
            Self::Exile => fixed || announced,
            Self::Paid { effect } => fixed && matches!(effect.as_ref(),
                Operation::Library { instruction: LibraryInstruction::Surveil { count: 2 } }
                | Operation::CreateToken { count: 1, recipient: None, tapped: false,
                    attacking: false, cleanup: None, .. }),
            Self::Always { effect } => match effect.as_ref() {
                Operation::DamageToAmount { amount: child, recipient: RecipientRef::TargetController { slot: 0 } }
                | Operation::GainLifeAmount { amount: child, recipient: RecipientRef::Controller } =>
                    announced && child == amount,
                Operation::ChooseCardsApnap { selection } => fixed
                    && selection.players == RecipientRef::TargetController { slot: 0 }
                    && selection.zone == ApnapZone::Hand && selection.hidden
                    && selection.action == ApnapAction::Discard && selection.count == 1
                    && selection.count_expr.is_none() && selection.minimum.is_none()
                    && selection.alternative_discard.is_none()
                    && selection.predicate == ObjectPredicate {
                        zones: vec![Zone::Hand], ..ObjectPredicate::default()
                    },
                _ => false,
            },
        };
        if !supported {
            return Err(invalid_artifact("conditional counter has an unsupported payment result"));
        }
        if let Some(effect) = self.effect() {
            validate_op(effect)?;
        }
        Ok(())
    }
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
    pub(super) fn is_default(&self) -> bool {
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

/// Target domains created only after the exact death arrival is exiled.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum DeathExileResult {
    ReturnOwnCreature,
    ExileCreaturePerOpponent,
}

impl DeathExileResult {
    pub fn trigger(self) -> Operation {
        use super::action_targets::{TargetCount, TargetGroupId};
        use super::object_predicate::ControllerRelation;
        let (targets, target_groups, effect) = match self {
            Self::ReturnOwnCreature => (
                vec![TargetRequirement::OwnGraveyard {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Graveyard], types_any: vec![CardType::Creature],
                        ..Default::default()
                    },
                    maximum_mana_value: None,
                }],
                Vec::new(), Operation::ReturnToHand { target: 0 },
            ),
            Self::ExileCreaturePerOpponent => {
                let mut group = TargetGroup::new(TargetGroupId(0),
                    TargetRequirement::Object { predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield], controller: ControllerRelation::Opponent,
                        types_any: vec![CardType::Creature], ..Default::default()
                    }},
                    TargetCount::AnyNumber { minimum: 0 });
                group.distinct_controllers = true;
                (Vec::new(), vec![group], Operation::ExileDistinctControllerTargets)
            }
        };
        Operation::ReflexiveTrigger {
            controller: RecipientRef::Controller, target_schema_present: true, targets,
            target_groups, body: vec![effect], paid_x_binding: false, mechanic_ids: vec![],
        }
    }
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

/// Subject exiled and linked to the source in `Operation::LinkedExileSetup`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum LinkedExileSubject {
    Targets { slots: Vec<u8> },
    SourceObject,
    BattlefieldSet { selection: LinkedBattlefieldSet },
    SameNameNonlands { scope: SameNameExileScope },
    CombatDamageSource,
    ZoneEntrant,
    AnnouncedOpponentNonlands,
    AnnouncedNonSagaNonlands,
    DelayedBlinkSet { selection: LinkedBlinkSubject },
    GraveyardCreatures,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum SameNameExileScope {
    Opponents,
    AnchorController,
}

impl LinkedExileSubject {
    pub fn matches_controlled_creature(requirement: &TargetRequirement) -> bool {
        let TargetRequirement::Object { predicate } = requirement else {
            return false;
        };
        let base = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            controller: ControllerRelation::ContextController,
            ..ObjectPredicate::default()
        };
        *predicate == (ObjectPredicate { types_any: vec![CardType::Creature], ..base.clone() })
            || *predicate == (ObjectPredicate { types_all: vec![CardType::Creature], ..base })
    }

    pub fn matches_same_name_anchor(requirement: &TargetRequirement) -> bool {
        use super::object_predicate::ControllerRelation;
        matches!(requirement, TargetRequirement::Object { predicate }
            if *predicate == ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_none: vec![CardType::Land],
                controller: ControllerRelation::Opponent,
                ..ObjectPredicate::default()
            })
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LinkedBattlefieldSet {
    OtherControlledPermanents,
    AllLands,
}

/// Exact battlefield selection for a linked end-step exile and return.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LinkedBlinkSubject {
    AllCreatures,
    ControlledCreatures,
    ControlledCreaturesNextCombat,
    PlayerNonlands,
    ControlledPermanent,
    AnnouncedControlledCreaturesOrPlaneswalkers,
    AnnouncedNontokenCreature,
}

impl LinkedBlinkSubject {
    pub fn target_group(self) -> Option<super::action_targets::TargetGroup> {
        use super::action_targets::{TargetCount, TargetGroup, TargetGroupId, TargetRequirement};
        (self == Self::AnnouncedControlledCreaturesOrPlaneswalkers).then(|| TargetGroup::new(
            TargetGroupId(0), TargetRequirement::Object { predicate: super::ObjectPredicate {
                zones: vec![np_game_types::object::Zone::Battlefield],
                controller: super::ControllerRelation::ContextController,
                types_any: vec![super::CardType::Creature, super::CardType::Planeswalker],
                ..Default::default()
            }}, TargetCount::AnyNumber { minimum: 0 }
        ))
    }

    pub fn matches_source(self, parent: &super::AbilityDefinition) -> bool {
        use super::action_targets::TargetRequirement;
        use super::{AbilityKind, ActivationResult, ControllerRelation, ObjectPredicate};
        use np_game_types::object::Zone;
        if parent.has_mode_shape() {
            return false;
        }
        match self {
            Self::AllCreatures | Self::ControlledCreaturesNextCombat => parent.targets.is_empty() && parent.target_groups.is_empty()
                && matches!(&parent.kind, AbilityKind::Activated { activation }
                    if activation.result == ActivationResult::Stack && activation.cost.exile_source),
            Self::ControlledCreatures => matches!(parent.kind, AbilityKind::Spell)
                && parent.targets.is_empty() && parent.target_groups.is_empty(),
            Self::PlayerNonlands => matches!(parent.kind, AbilityKind::Spell)
                && parent.targets == [TargetRequirement::Player] && parent.target_groups.is_empty(),
            Self::AnnouncedNontokenCreature => matches!(parent.kind, AbilityKind::Spell)
                && parent.target_groups.is_empty()
                && parent.targets == [TargetRequirement::Object { predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_any: vec![super::CardType::Creature],
                    token: Some(false), ..Default::default()
                }}],
            Self::ControlledPermanent => matches!(parent.kind, AbilityKind::Spell)
                && parent.target_groups.is_empty()
                && parent.targets == [TargetRequirement::Object { predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
                    ..Default::default()
                }}],
            Self::AnnouncedControlledCreaturesOrPlaneswalkers => matches!(parent.kind, AbilityKind::Spell)
                && parent.targets.is_empty() && self.target_group().is_some_and(|group| parent.target_groups == [group]),
        }
    }

    pub fn timing(self) -> DelayedScheduleTiming {
        if self == Self::ControlledCreaturesNextCombat {
            DelayedScheduleTiming::LinkedReturnNextCombat
        } else {
            DelayedScheduleTiming::LinkedReturnNextEndStep
        }
    }

    pub fn arrival(self) -> LinkedBlinkArrival {
        match self {
            Self::ControlledPermanent => LinkedBlinkArrival::CreatureCounter,
            Self::AnnouncedNontokenCreature => LinkedBlinkArrival::PlusOneCounter,
            Self::AnnouncedControlledCreaturesOrPlaneswalkers => LinkedBlinkArrival::CreatureAndPlaneswalkerCounters,
            Self::ControlledCreaturesNextCombat => LinkedBlinkArrival::Haste,
            _ => LinkedBlinkArrival::None,
        }
    }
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
        use super::object_predicate::ObjectStatePredicate;
        ObjectPredicate {
            zones: vec![Zone::Battlefield],
            types_all: vec![CardType::Creature],
            state_predicate: Some(ObjectStatePredicate { modified: Some(true), ..Default::default() }),
            ..Default::default()
        }
    }

    pub fn is_first_attack_at_most_life(event: &super::TriggerEvent) -> bool {
        use np_program_events::event_spec::{AttackSubject, Cardinality, SourceRoster, Subscription, Timing};
        matches!(event, super::TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Attack { subject: AttackSubject::SourceFirstAttackAtMostLife },
            cardinality: Cardinality::EachMember, limit: None, intervening: None,
        }))
    }

    pub fn is_limited_modified_attack(event: &super::TriggerEvent) -> bool {
        use np_program_events::event_spec::{AttackSubject, Cardinality, SourceRoster, Subscription, Timing, UsageLimit};
        matches!(event, super::TriggerEvent::Subscription(Subscription {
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
    SagaCastRider { rider: super::cast_watch::SagaCastRider },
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

/// Closed action applied by a `DelayedBoundary` companion ability to the exact
/// `ObjectRef` incarnation carried in `EventKind::DelayedTriggerFired.referred`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum DelayedFixedObjectAction {
    ReturnDeathArrivalToOwnerHand,
    ReturnDeathArrivalToOwnerBattlefield,
    ReturnSacrificeArrivalToOwnerBattlefield,
    ReturnWhileSourcePresent,
    SacrificeCreatedTokenGroup,
    Destroy { regeneration: RegenerationPolicy },
    Exile,
    Sacrifice,
    ReturnToOwnerHand,
    PhaseOut,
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
    pub(super) fn is_default(&self) -> bool {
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

/// Typed effect payload for `Operation::ChooseCreatureType`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum CreatureTypeChoiceEffect {
    SetSubtypes {
        targets: CreatureTypeTargetSet,
    },
    ModifyMatching {
        power: CreatureTypeAmount,
        toughness: CreatureTypeAmount,
        trample: bool,
    },
    Destroy {
        matching: bool,
    },
    Result {
        kind: ChosenCreatureTypeResult,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        target_player: Option<RecipientRef>,
    },
    TreasureForControlledCreatures { token: CardId },
    ApnapGraveyardReturn,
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

/// Outcome applied against the player's chosen damage source in
/// `Operation::ChooseDamageSource`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum ChooseDamageSourceOutcome {
    Shield {
        subject: DamagePreventionSubject,
        mode: DamagePreventionMode,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        duration: Option<Duration>,
    },
    ReflectNextToSourceController,
    Redirection {
        subject: DamagePreventionSubject,
        destination: DamagePreventionSubject,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        duration: Option<Duration>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        chosen_source_redirection_version: Option<u32>,
    },
}

impl ChooseDamageSourceOutcome {
    pub fn validate(&self) -> Result<(), Error> {
        match self {
            Self::Shield { subject: DamagePreventionSubject::CurrentCreaturesAndPlayers
                | DamagePreventionSubject::TargetAndCreaturesSharingColor { .. }
                | DamagePreventionSubject::EnchantedCreature, .. }
            | Self::Redirection { subject: DamagePreventionSubject::CurrentCreaturesAndPlayers
                | DamagePreventionSubject::TargetAndCreaturesSharingColor { .. }
                | DamagePreventionSubject::EnchantedCreature, .. }
            | Self::Redirection { destination: DamagePreventionSubject::CurrentCreaturesAndPlayers
                | DamagePreventionSubject::TargetAndCreaturesSharingColor { .. }
                | DamagePreventionSubject::EnchantedCreature, .. } => Err(
                invalid_artifact("choose_damage_source does not support a recipient snapshot")
            ),
            Self::ReflectNextToSourceController => Ok(()),
            Self::Shield { subject, mode, .. } => match mode {
                DamagePreventionMode::All | DamagePreventionMode::NextInstance => Ok(()),
                DamagePreventionMode::Amount { amount } => {
                    if *subject == DamagePreventionSubject::Any {
                        return Err(invalid_artifact(
                            "finite choose_damage_source prevention shield requires a single recipient",
                        ));
                    }
                    validate_positive_amount_expr(
                        amount,
                        "choose_damage_source shield amount must be positive",
                    )
                }
            },
            Self::Redirection {
                destination,
                chosen_source_redirection_version,
                ..
            } => {
                if *destination == DamagePreventionSubject::Any {
                    return Err(invalid_artifact(
                        "choose_damage_source redirection destination must be a single recipient",
                    ));
                }
                if let Some(version) = chosen_source_redirection_version {
                    if *version != 1 && *version != 2 {
                        return Err(invalid_artifact(
                            "choose_damage_source redirection version must be 1 or 2",
                        ));
                    }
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
pub enum SweepManaValue {
    ChargeCounters,
    FuseCounters,
    EqualPaidX,
    AtMostPaidX,
    CastSpell,
    SourceCounter {
        counter: CounterKind,
        regeneration: RegenerationPolicy,
    },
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
    pub fn target_group(self) -> super::TargetGroup {
        use super::action_targets::{TargetCount, TargetGroupId};
        use super::{ObjectPredicate, TargetGroup, TargetRequirement};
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

/// Closed zone moves applied simultaneously to the declared target group.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum GraveyardExileLife {
    DrainTwoIfCreature,
    GainOnePerCreature,
    GainTwoIfCreatureOtherwiseBoostSource,
}

impl GraveyardExileLife {
    pub fn maximum(self) -> u16 {
        match self {
            Self::DrainTwoIfCreature | Self::GainTwoIfCreatureOtherwiseBoostSource => 1,
            Self::GainOnePerCreature => 2,
        }
    }

    pub fn target_group(self) -> super::TargetGroup {
        super::TargetGroup::graveyard_cards_up_to(self.maximum())
    }

    pub fn matches_ability(self, kind: &super::AbilityKind) -> bool {
        use super::{AbilityKind, ActivationAccess, ActivationResult, TriggerEvent};
        match self {
            Self::DrainTwoIfCreature =>
                matches!(kind, AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield }),
            Self::GainTwoIfCreatureOtherwiseBoostSource => false,
            Self::GainOnePerCreature => match kind {
                AbilityKind::Activated { activation } => activation.access == ActivationAccess::BattlefieldController
                    && activation.result == ActivationResult::Stack,
                AbilityKind::Triggered { event: TriggerEvent::SagaChapter { chapter: 2 } } => true,
                _ => false,
            },
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TopLibraryCast {
    RevealFourSharedName,
    RevealAtHandCastManaValue,
    LookSixAfterEnergy,
    ExileOwnUntilNonland,
    ExileEachTop,
    ExileEachUntilNonland,
    ExileEachUntilNonlandWithElection,
    ExileFirstOpposingCasterTop,
}

impl TopLibraryCast {
    pub fn hand_cast_subscription() -> np_program_events::event_spec::Subscription {
        use np_program_events::event_spec::{Cardinality, SourceRoster, Subscription, Timing};
        use np_game_types::object::Zone;
        let mut timing = Timing::case_controller_instant_or_sorcery_cast();
        if let Timing::SpellCast { predicate, from_zone, .. } = &mut timing {
            predicate.types_any.clear();
            *from_zone = Some(Zone::Hand);
        }
        Subscription {
            source: SourceRoster::Battlefield, timing, cardinality: Cardinality::EachMember,
            limit: None, intervening: None,
        }
    }

    pub fn uses_exile(self) -> bool {
        matches!(self, Self::ExileOwnUntilNonland | Self::ExileEachTop
            | Self::ExileEachUntilNonland | Self::ExileEachUntilNonlandWithElection
            | Self::ExileFirstOpposingCasterTop)
    }

    pub fn upkeep_election_subscription() -> np_program_events::event_spec::Subscription {
        use np_program_events::event_spec::{Cardinality, SourceRoster, StepPlayer, Subscription, Timing};
        use np_game_types::turn::Step;
        use super::trigger::PlayerRelation;
        Subscription {
            source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember,
            timing: Timing::Step { step: Step::Upkeep, player: StepPlayer::Controller(PlayerRelation::Controller), only_first_postcombat_main: false },
            limit: None, intervening: None,
        }
    }

    pub fn matches_ability(self, ability: &super::AbilityDefinition) -> bool {
        use super::{AbilityKind, ActivationAccess, ActivationResult, ActivationTiming, TriggerEvent};
        ability.targets.is_empty() && ability.target_groups.is_empty()
            && !ability.has_mode_shape()
            && (ability.costs.is_none() || self == Self::ExileOwnUntilNonland
                && matches!(ability.kind, AbilityKind::Activated { .. }))
            && ability.instructions == [Operation::CastFromTopLibrary { plan: self }]
            && match (&ability.kind, self) {
                (AbilityKind::Triggered { event: TriggerEvent::SelfSpellCast }, Self::RevealFourSharedName) => true,
                (AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) },
                    Self::RevealAtHandCastManaValue) => *sub == Self::hand_cast_subscription(),
                (AbilityKind::Activated { activation }, Self::ExileOwnUntilNonland) =>
                    activation.access == ActivationAccess::BattlefieldController
                        && activation.result == ActivationResult::Stack,
                (AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield },
                    Self::ExileEachUntilNonland) => true,
                (AbilityKind::Triggered { event: TriggerEvent::SelfAttacked }, Self::ExileEachTop) => true,
                (AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) },
                    Self::ExileEachUntilNonlandWithElection) => *sub == Self::upkeep_election_subscription(),
                (AbilityKind::Triggered { event: TriggerEvent::SpellCastObserved {
                    caster, targets_source: false, spell_number: Some(ordinal), spell_number_min: None,
                    off_turn: false, caster_not_active_player: false, caster_is_active_player: false,
                    own_turn: false,
                } }, _) => {
                    use super::trigger::PlayerRelation;
                    matches!((self, *caster, *ordinal),
                        (Self::ExileOwnUntilNonland, PlayerRelation::Controller, 2)
                        | (Self::ExileFirstOpposingCasterTop, PlayerRelation::Opponent, 1))
                }
                (AbilityKind::Activated { activation }, Self::LookSixAfterEnergy) =>
                    activation.access == ActivationAccess::BattlefieldController
                        && activation.timing == ActivationTiming::Priority
                        && activation.result == ActivationResult::Stack
                        && activation.cost.tap_source && activation.cost.energy_payment == 6
                        && !activation.cost.costs_mana() && !activation.cost.untap_source
                        && !activation.cost.sacrifice_source && !activation.cost.exile_source
                        && !activation.cost.discard_source && activation.cost.life_payment == 0
                        && activation.cost.loyalty_delta.is_none() && activation.cost.crew_power.is_none()
                        && activation.cost.selected_cost.is_none() && activation.cost.station.is_none()
                        && activation.requirements.is_empty() && activation.spend_restriction.is_none(),
                _ => false,
            }
    }

    pub fn quota(self, members: usize) -> usize {
        match self {
            Self::RevealFourSharedName | Self::ExileEachTop | Self::ExileEachUntilNonland => members,
            Self::ExileEachUntilNonlandWithElection => 2,
            _ => 1,
        }
    }
}

pub use np_program_targets::AnnouncedTargetMove;
pub use np_program_targets::validation::{invalid_artifact, validate_positive_amount_expr};
pub use np_program_targets::recipient::is_player_recipient;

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
    pub fn land_color(land: np_program_queries::land_types::BasicLandType) -> super::ManaColor {
        use np_program_queries::land_types::BasicLandType;
        use super::ManaColor;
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

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "op", rename_all = "snake_case", deny_unknown_fields)]
pub enum Operation {
    DrawFromResult { result: DrawResultSource },
    /// Reveal the card actually drawn, then discard it if it is a nonland card.
    DrawRevealDiscardNonland,
    EncodeCipher,
    CastEncodedCopy,
    TombChoice { room: TombChoiceRoom },
    SoulbondChoice,
    ChooseChampionExile {
        pair: np_game_types::object::ChampionPairKey,
        predicate: ObjectPredicate,
    },
    AllocatedDamage {
        allocation: AllocatedDamage,
    },
    CounterUnlessPaid {
        target: u8,
        price: super::ManaCost,
    },
    CounterUnlessPaidAmount {
        target: u8,
        amount: AmountExpr,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        result: Option<CounterPaymentResult>,
    },
    UntapTarget {
        target: u8,
    },
    UntapSource,
    UntapTappedEntrant,
    AdditionalLandPlay,
    AdditionalLandPlays { count: u8 },
    ControllerHexproofUntilEndOfTurn,
    /// Grant a turn- or next-turn-scoped cast/play permission (schema v6+).
    GrantCastPermission {
        grant: CastPermissionGrant,
    },
    AddOneMana,
    MovePublicZoneSet {
        selection: PublicZoneSelection,
    },
    MovePublicZoneSetWithFollowup {
        selection: PublicZoneSelection,
        followup: PublicZoneFollowup,
    },
    /// Only this damage event ignores prevention, not the entire source.
    UnpreventableDamage { amount: u32, target: u8 },
    Damage {
        amount: u32,
        target: u8,
    },
    Draw {
        amount: u32,
    },
    DrawAmount {
        amount: AmountExpr,
    },
    ReceivedCombatLife { controller_gains:bool },
    DrawForSourceDeathCounter {
        counter: CounterKind,
    },
    LoseLifeForSourceDeathCounter {
        counter: CounterKind,
    },
    DrawForAttackAvoidingController,
    DrawFor {
        amount: u32,
        recipient: RecipientRef,
    },
    DrawForAmount {
        amount: AmountExpr,
        target: u8,
    },
    DrawByPublicCount { quantity: PublicDrawCount },
    OfferSeatDraw { offer: DrawOffer },
    GainLife {
        amount: u32,
    },
    GainLifeForSliverDamageDealer,
    /// Return a spell or nonland permanent controlled by an opponent.
    ReturnOpponentSpellOrNonlandToHand,
    MoveSpellOrPermanent { destination: MixedOwnerDestination },
    ReturnSpellToHand {
        or_creature: bool,
    },
    ReturnToHand {
        target: u8,
    },
    ReturnElfCardAndGainPowerLife { target: u8 },
    ExileCreatureAndLoseToughnessLifeWithoutHuman { target: u8 },
    ReturnToHandTargets {
        targets: Vec<u8>,
    },
    Destroy {
        target: u8,
    },
    Exile {
        target: u8,
    },
    ExileOwnGraveyardPermanentForPlay,
    GainLifeAmount {
        amount: AmountExpr,
        recipient: RecipientRef,
    },
    GainLifeFromDestroyTargetSubtype { subtype: String },
    DamageNonbasicDestroyTargetController { amount: u32 },
    ReanimateWithSubtypeEntryCounter {
        subtype: String,
        #[serde(default = "one_entry_counter", skip_serializing_if = "is_one_entry_counter")]
        count: u32,
    },
    Reanimate {
        target: u8,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        entry_counter: Option<EntryCounterOperand>,
    },
    ReanimateThenGainToughness,
    ReanimateTargetToOwner {
        target: u8,
    },
    ReanimateOwnCreatureWithRider { rider: ReanimateCreatureRider },
    ReanimateWithForm { target: u8, form: ReanimatedForm },
    ReanimateObservedDeathWithForm { form: ReanimatedForm },
    ReanimateOpposingGraveyardCohort,
    ReanimateSmallGraveyardCreaturesThenCounter,
    ReanimateTargets {
        targets: Vec<u8>,
        #[serde(default, skip_serializing_if = "is_false")]
        tapped: bool,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        entry_counter: Option<EntryCounterOperand>,
    },
    ReanimateSourceTapped,
    /// Return the exact public graveyard/exile arrival of the triggering
    /// departure under the ability controller's control.
    ReanimateDepartedPermanent,
    ReanimateSourceUntapped,
    /// Non-targeted Aura entry onto the exact committed qualifying creature arrival.
    ReturnGraveyardAuraAttached { minimum_mana_value: u32 },
    ReanimateSourceWithCounter { tapped: bool, counter: LinkedEntryCounter },
    ReturnDeathArrivalTappedToOwner,
    ReanimateDeathArrivalAndAttachEquipment,
    ReturnControlledDeathWithFlyingCounter,
    /// Return the source after a counterless death, tapped with two stun counters.
    ReturnCounterlessDeathTapped,
    UnearthSource,
    ReturnLinkedExiled {
        lifetime: ExileLinkLifetime,
        #[serde(default, skip_serializing_if = "LinkedReturnDestination::is_default")]
        destination: LinkedReturnDestination,
        #[serde(default, skip_serializing_if = "is_false")]
        tapped: bool,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        delayed_next_end_step: bool,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        entry_counters: Vec<LinkedEntryCounter>,
        #[serde(default, skip_serializing_if = "is_false")]
        transformed: bool,
    },
    SacrificeAllBattlefieldCreatures,
    SacrificeOtherBattlefieldCreatures,
    ReturnGraveyardCreaturesExceptSacrificed,
    ReturnDelayedLinkedCohort { arrival: LinkedBlinkArrival },
    ReturnLinkedWithFirstStrike,
    ReturnLinkedWithSubtypeDraw { subtypes: Vec<String> },
    ReturnLinkedExiledWithSubtypeCounter {
        subtype: String,
        counter: LinkedEntryCounter,
    },
    FlipSourcePermanent,
    SolveCase,
    Transform {
        #[serde(default, skip_serializing_if = "Option::is_none")]
        target: Option<u8>,
    },
    TransformSubtypeSet { subtype: String },
    GrantZoneObjectKeyword { target: u8, keyword: Keyword },
    ProhibitRegenerationThisTurn { target: u8 },
    MadnessCastChoice {
        mana: ManaCost,
    },
    DestroyAttachedSet {
        scope: AttachedDestructionScope,
    },
    DestroyCreatureIf {
        target: u8,
        condition: CreatureDestructionCondition,
    },
    DestroyByManaValue {
        predicate: ObjectPredicate,
        bound: SweepManaValue,
    },
    TapTarget {
        target: u8,
    },
    /// Use the same legal target set to untap and then grant fixed stats through end of turn.
    UntapAndModifyAnnouncedCreatures { power: i32, toughness: i32 },
    /// Tap the still-legal members of the sole announced battlefield group.
    SetAnnouncedTargetsTapped { tapped: bool },
    TapAnnouncedPermanentsOfTargetPlayer,
    ApplyCreatureClause { group: u16, action: CreatureClauseAction },
    PlaceCounterKindsOnAnnouncedGroups { kinds: [CounterKind; 2] },
    /// Each still-legal member of one own-graveyard group, including X = 0.
    ReturnAnnouncedGraveyardTargetsToHand,
    MoveAnnouncedTargets { movement: AnnouncedTargetMove },
    Regenerate {
        target: u8,
    },
    RegenerateSource,
    RegenerateControlledCreatures,
    ModifyCreatureUntilControllerNextTurn {
        target: u8,
        change: NextTurnCreatureChange,
    },
    /// None binds the sole optional target group. A slot binds one required target.
    ModifyTargetThroughNextTurn {
        target: Option<u8>,
        modifier: Modifier,
    },
    ModifySelectionThroughNextTurn {
        predicate: ObjectPredicate,
        modifier: Modifier,
    },
    ApplyCreatureModifierPlan { plan: CreatureModifierPlan },
    ApplyCreatureCohortModifierPlan { plan: CreatureCohortModifierPlan },
    ProtectCounteredPermanents,
    GrantDeclarationRestriction {
        target: u8,
        restriction: np_program_combat::DeclarationRestriction,
    },
    GrantSelfDeclarationRestriction {
        restriction: np_program_combat::DeclarationRestriction,
    },
    Echo {
        price: super::ManaCost,
    },
    CreaturePowerDamage {
        source: u8,
        recipient: u8,
        mode: CreatureDamageMode,
    },
    AddCounters {
        target: u8,
        kind: CounterKind,
        count: u32,
    },
    AddSourceCounters {
        kind: CounterKind,
        count: u32,
    },
    Monstrosity {
        amount: u32,
    },
    MonstrosityFromControlledCreatureCounters,
    Renown {
        amount: u32,
    },
    SpellAscend,
    BecomeSaddled,
    AddCountersAmount {
        target: u8,
        kind: CounterKind,
        amount: AmountExpr,
    },
    AddSourceCountersAmount {
        kind: CounterKind,
        amount: AmountExpr,
    },
    EntrantPower { effect: EntrantPowerEffect },
    AddEventPlusOneCounters { amount: EventPlusOneCounterAmount },
    AddEventObjectCounters {
        binding: EventCounterBinding,
        kind: CounterKind,
        count: u32,
    },
    CreateToken {
        token: CardId,
        count: u32,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        recipient: Option<RecipientRef>,
        #[serde(default, skip_serializing_if = "is_false")]
        tapped: bool,
        #[serde(default, skip_serializing_if = "is_false")]
        attacking: bool,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        cleanup: Option<TokenCleanup>,
    },
    CreateTokenWithTemporaryHaste {
        token: CardId,
        count: u32,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        cleanup: Option<TokenCleanup>,
    },
    CreateTokenAttackThisCombat {
        token: CardId,
    },
    CreateAttachedArmorToken { token: CardId, target: u8 },
    CreateAttachedRoleToken {
        token: CardId,
        target: u8,
    },
    /// Create an Aura Role attached to the triggering source's incarnation.
    CreateRoleOnSource { token: CardId },
    CreateTokenThenAttachSource {
        token: CardId,
    },
    CreateTokenFightOpponents {
        token: CardId,
    },
    CreateTokenCopyBatch {
        subjects: TokenCopyBatchSubjects,
    },
    CreateTokenCopy {
        target: u8,
        amount: AmountExpr,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        recipient: Option<RecipientRef>,
        #[serde(default, skip_serializing_if = "is_false")]
        tapped: bool,
        #[serde(default, skip_serializing_if = "is_false")]
        attacking: bool,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        cleanup: Option<TokenCleanup>,
        #[serde(default)]
        origin: CopySpecOrigin,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        copy_exception: Option<TokenCopyException>,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        temporary_keywords: Vec<Keyword>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        keyword_duration: Option<TokenKeywordDuration>,
    },
    Explore,
    RemoveChosenCounters { target: u8, up_to_three: bool },
    RemoveAllSourceCounters {
        counter: CounterKind,
    },
    ClearSourceCountersThenUntap { counter: CounterKind, minimum: u32 },
    RemoveAllTargetCounters {
        target: u8,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        counter: Option<CounterKind>,
    },
    RemoveAllOpponentPlayerCounters,
    RemoveAllCounters {
        predicate: ObjectPredicate,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        counter: Option<CounterKind>,
    },
    DrawEachPlayer {
        amount: u32,
    },
    DrawEachPlayerAmount {
        amount: AmountExpr,
    },
    DrawControllerAndOpponents {
        controller_amount: u32,
        opponent_amount: u32,
    },
    /// Create all indexed groups from the same committed entry X at once.
    EntryXTokenCohort { body: Vec<Operation> },
    AnnouncedXTokenThreshold { minimum: u32, body: Vec<Operation> },
    CreateTokenAmount {
        token: CardId,
        amount: AmountExpr,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        recipient: Option<RecipientRef>,
        #[serde(default, skip_serializing_if = "is_false")]
        tapped: bool,
        #[serde(default, skip_serializing_if = "is_false")]
        attacking: bool,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        cleanup: Option<TokenCleanup>,
    },
    /// Roll a d20 once for the resolved occurrence, then create its result's tokens.
    DrawBySelfCombatD20,
    GrantUnlimitedHandSizeForGame,
    CreateTokensFromD20 {
        token: CardId,
        result: super::token_die::D20TokenResult,
    },
    /// Create two Food instead of one if the sacrificed creature's last toughness was at least four.
    CreateFoodByPaidToughness {
        token: CardId,
        amount: AmountExpr,
    },
    CreateTokenDynamicPT {
        token: CardId,
        amount: AmountExpr,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        power_expr: Option<AmountExpr>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        toughness_expr: Option<AmountExpr>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        recipient: Option<RecipientRef>,
        #[serde(default, skip_serializing_if = "is_false")]
        tapped: bool,
        #[serde(default, skip_serializing_if = "is_false")]
        attacking: bool,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        cleanup: Option<TokenCleanup>,
    },
    FightWithEnchantedCreature { target: Option<u8> },
    TargetPowerToOtherCreaturesAndOpponents { target: u8 },
    CreatureCohortDamageToControllers { amount: u32 },
    DamageFromBlockedAttacker { target: u8 },
    GoadedAttackerDamagesItsController,
    DamageAttackedPlayerOrPlaneswalker,
    EquippedAttackerDealsPowerToAttackedPlayerOrPlaneswalker,
    SuppressOccurrenceCombatDamage,
    DamageFromOccurrence {
        amount: AmountExpr,
        target: u8,
    },
    DamageAmount {
        amount: AmountExpr,
        target: u8,
    },
    TargetedDamageWithLifeGain { amount: AmountExpr, target: u8 },
    TargetedDamageWithExcessPowerAndTrample { amount: u32, target: u8 },
    TargetedDamageWithExcessLifeGain { amount: AmountExpr, target: u8 },
    /// Different doses in one damage transaction, bound to one player target.
    DamagePlayerAndCreatures { target: u8, player_damage: u32, creature_damage: u32 },
    /// X damage to one creature plus a simultaneous live cohort.
    AnnouncedXCreatureCohortDamage { cohort: CreatureDamageCohort },
    DoubleTargetPowerAnnouncedX,
    CreateTreasureForDamagedPlayersArtifacts { token: CardId },
    TargetedDamageWithExcessTreasure {
        amount: AmountExpr,
        target: u8,
        token: CardId,
        /// Limit the result to the announced creature's exact incarnation.
        announced_creature_only: bool,
    },
    /// Non-targeted damage to the opposing member of the sealed blocking pair.
    TappedCreatureDamageEachOpponent { amount: u32 },
    AttackerDamageEachOpponent { amount: u32 },
    RepeatCombatDamageToOtherOpponents,
    DamageBlockCounterpart { amount: u32 },
    /// Non-targeted damage to the exact permanent that caused the entry trigger.
    DamageEntryObject { amount: u32 },
    DamageEntrantWithDinosaurPower,
    DamageCombatParticipant { amount: u32 },
    /// Non-targeted damage from an Aura to its current or departed attachment.
    DamageSourceAttachment { amount: u32 },
    DamageSourceAttachmentController { amount: u32, required_type: CardType },
    /// Damage the exact live recipient from a committed damage occurrence.
    DamageToCommittedTarget { amount: u32 },
    DamageToDamagedCreatureController { amount: AmountExpr, include_ability_controller: bool },
    /// Destroy both members of the blocker's committed pair in one event batch.
    DestroySource,
    GoadAttackTargets,
    DestroyBlockingPair,
    DamageTo {
        amount: u32,
        recipient: RecipientRef,
    },
    DamageToAmount {
        amount: AmountExpr,
        recipient: RecipientRef,
    },
    DamageEachPlayerHalfLife,
    /// Evaluate a public battlefield count separately for each affected player.
    DamageByPlayerCount {
        predicate: ObjectPredicate,
        multiplier: u32,
        opponents_only: bool,
    },
    DamageOpponentsByArrivalCount,
    ReflexiveOwnDeathPowerDamage { target: u8 },
    DrawIfAnotherCreatureDiedAttacking { otherwise_damage: u32 },
    /// Every active player loses life based on their own public battlefield count.
    LoseLifeByPlayerCount { predicate: ObjectPredicate, multiplier: u32 },
    DamageBatchWithFollowup { batch: DamageBatch, followup: super::recipient::DamageBatchFollowup },
    ProhibitPreventionUntilEndOfTurn,
    /// The specified players cannot gain life until this turn's cleanup.
    ProhibitLifeGainUntilEndOfTurn { opponents_only: bool },
    LockControllerLifeTotalUntilEndOfTurn,
    DamageBatch {
        batch: DamageBatch,
    },
    LifeBatch {
        batch: LifeBatch,
    },
    DestructionBatch {
        batch: DestructionBatch,
    },
    OptionalControlled {
        optional: OptionalControlled,
    },
    OfferFlexibleManaPayment {
        cost: FlexibleManaPrice,
        then_body: Vec<Operation>,
    },
    OfferOptionalManaPayment {
        payer: RecipientRef,
        price: ManaCost,
        then_body: Vec<Operation>,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        else_body: Vec<Operation>,
    },
    Sequence {
        body: Vec<Operation>,
    },
    Conditional {
        condition: EffectCondition,
        then_body: Vec<Operation>,
        else_body: Vec<Operation>,
    },
    Library {
        instruction: LibraryInstruction,
    },
    SelectFromHand {
        instruction: HandSelection,
    },
    ChooseCardsApnap {
        selection: ApnapSelection,
    },
    /// Exile two cards for play this turn, then create the ordered rewards
    /// once per represented category (land first, nonland second).
    ExileTopWithTypeRewards { rewards: Vec<Operation> },
    CommittedSacrifice {
        spec: super::private_selection::CommittedSacrificeSpec,
    },
    ShuffleTargetIntoOwnerLibrary {
        target: u8,
    },
    RevealLibraryTopFor {
        recipient: RecipientRef,
    },
    ExtraTurn {
        recipient: RecipientRef,
    },
    ExtraTurnIfOpponentCastColor {
        color: ManaColor,
    },
    SkipNextTurn {
        recipient: RecipientRef,
    },
    ScheduleTurnSkip {
        recipient: RecipientRef,
        boundary: np_game_types::turn::SkippableBoundary,
        count: u16,
        scope: TurnSkipScope,
    },
    CounterAbilityAndDestroySource,
    CounterSpellIfColor { target: u8, color: ManaColor },
    CounterSpellIf { target: u8, condition: CounterSpellCondition },
    /// Exile the paid targets in group zero, ignoring counter prohibition.
    ExileAnnouncedSpells,
    /// Exile every other spell together, then counter each remaining ability.
    ExileOtherSpellsThenCounterAbilities,
    CounterOpponentsStackAbilities,
    CounterStackTarget {
        target: u8,
        #[serde(default, skip_serializing_if = "CounterTargetDestination::is_default")]
        destination: CounterTargetDestination,
    },
    AttachSource {
        target: u8,
    },
    UnattachSource,
    ControlledAttachmentSet {
        target: u8,
    },
    ModifyTarget {
        target: u8,
        modifier: Modifier,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        condition: Option<ObjectPredicate>,
    },
    SuppressSourceSelfPrevention { ability: String },
    ModifyCreatureSelectionWhileSourceTapped { modifier: Modifier },
    ModifyCreatureWhileSourceTapped {
        target: u8,
        modifier: Modifier,
    },
    ModifyTargetSubtypes {
        target: u8,
        subtypes: Vec<String>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        modifier: Option<Modifier>,
    },
    ModifySourceSubtypes {
        subtypes: Vec<String>,
        modifier: Option<Modifier>,
    },
    ModifySource {
        modifier: Modifier,
    },
    SetControllerCreatureBasesToHandSize,
    SetSourceCreatureSubtypeAndLoseKeyword { subtype: String, keyword: Keyword },
    ModifyEquippedPowerByPaidX,
    AddCountersAndCreatureSubtype { target: u8, subtype: String, placements: [(CounterKind, u32); 2] },
    SetCreatureSubtypeSet {
        recipients: SubtypeSetRecipients,
        set: CreatureSubtypeSet,
        delta: Option<[i32; 2]>,
    },
    ModifyTargetDynamic {
        target: u8,
        power: AmountExpr,
        toughness: AmountExpr,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        keywords: Vec<Keyword>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        up_to: Option<u32>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        condition: Option<ObjectPredicate>,
    },
    ModifySourceDynamic {
        power: AmountExpr,
        toughness: AmountExpr,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        keywords: Vec<Keyword>,
    },
    ModifyTurnedFaceUpCreature { power: i32, toughness: i32 },
    ModifySourceCharacteristics {
        #[serde(default, skip_serializing_if = "Option::is_none")]
        protection_color: Option<ManaColor>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        base_power: Option<i32>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        base_toughness: Option<i32>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        card_types: Option<Vec<CardType>>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        colors: Option<Vec<ManaColor>>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        subtypes: Option<Vec<String>>,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        keywords: Vec<Keyword>,
        #[serde(default, skip_serializing_if = "is_false")]
        retain_types: bool,
        #[serde(default, skip_serializing_if = "is_false")]
        retain_creature_subtypes: bool,
        #[serde(default, skip_serializing_if = "is_false")]
        remove_all_abilities: bool,
        #[serde(default, skip_serializing_if = "is_false")]
        persistent: bool,
    },
    AnimateAnnouncedLand {
        base: AmountExpr,
        subtype: String,
        keywords: Vec<Keyword>,
    },
    AnimateSourceLand {
        base: LandAnimationBase,
        color: ManaColor,
        subtype: String,
        keywords: Vec<Keyword>,
    },
    SetControlledCreatureBaseToX {
        amount: AmountExpr,
        #[serde(default, skip_serializing_if = "is_false")]
        all_creature_types: bool,
    },
    ModifySelectionCharacteristics {
        predicate: ObjectPredicate,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        target_player: Option<u8>,
        #[serde(default, skip_serializing_if = "is_false")]
        until_controller_next_turn: bool,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        base_power: Option<i32>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        base_toughness: Option<i32>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        card_types: Option<Vec<CardType>>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        colors: Option<Vec<ManaColor>>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        subtypes: Option<Vec<String>>,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        keywords: Vec<Keyword>,
        #[serde(default, skip_serializing_if = "is_false")]
        retain_types: bool,
        #[serde(default, skip_serializing_if = "is_false")]
        retain_creature_subtypes: bool,
        #[serde(default, skip_serializing_if = "is_false")]
        remove_all_abilities: bool,
    },
    ModifyTargetCharacteristics {
        target: u8,
        #[serde(default, skip_serializing_if = "is_false")]
        until_controller_next_turn: bool,
        /// Evaluated once at resolution, before applying the type change.
        #[serde(default, skip_serializing_if = "Option::is_none")]
        derived_base: Option<AmountExpr>,
        #[serde(default, skip_serializing_if = "is_false")]
        persistent: bool,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        base_power: Option<i32>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        base_toughness: Option<i32>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        card_types: Option<Vec<CardType>>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        colors: Option<Vec<ManaColor>>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        subtypes: Option<Vec<String>>,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        keywords: Vec<Keyword>,
        #[serde(default, skip_serializing_if = "is_false")]
        retain_types: bool,
        #[serde(default, skip_serializing_if = "is_false")]
        retain_creature_subtypes: bool,
        #[serde(default, skip_serializing_if = "is_false")]
        remove_all_abilities: bool,
    },
    ModifySourceAttachment {
        relation: SourceAttachmentRelation,
        modifier: Modifier,
    },
    InspectHandAndAct {
        target: HandInspectionTarget,
        visibility: HandVisibility,
        chooser: HandChooser,
        action: HandInspectionAction,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        predicate: Option<ObjectPredicate>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        optional_owner_play_tax: Option<ManaCost>,
    },
    InspectTargetLibrary {
        target: u8,
        count: u16,
        mode: TargetLibraryInspectionMode,
        #[serde(default, skip_serializing_if = "is_false")]
        opponent_only: bool,
    },
    ModifySelection {
        predicate: ObjectPredicate,
        modifier: Modifier,
    },
    ModifyControllerCreaturesThenUntap {
        power: i32,
        toughness: i32,
    },
    ModifyControllerSubtypesThenUntap {
        subtypes: Vec<String>,
        power: i32,
        toughness: i32,
    },
    ModifyTargetBoundSelection {
        selector: TargetBoundSelection,
        modifier: Modifier,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        untap: bool,
    },
    ModifySelectionAsymmetric {
        predicate: ObjectPredicate,
        power: AmountExpr,
        toughness: AmountExpr,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        keywords: Vec<Keyword>,
    },
    ModifySelectionDynamic {
        predicate: ObjectPredicate,
        amount: AmountExpr,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        keywords: Vec<Keyword>,
    },
    SacrificeSourceUnlessCastWith { color: ManaColor },
    SacrificeSourceUnlessEscaped,
    SacrificeSourceByCurrentController,
    SacrificeSourceAtAttackerCounterThreshold { minimum: u32 },
    SacrificeSourceForLandSearch { subtypes: Vec<String> },
    SacrificeSourceForTokens { token: CardId, count: u32 },
    SacrificeSource,
    ReturnSourceToHand,
    ModifyBoundAttacker {
        modifier: Modifier,
    },
    ModifyBoundAttackerDynamic {
        #[serde(default, skip_serializing_if = "Option::is_none")]
        per: Option<AttackerCount>,
        power: AmountExpr,
        toughness: AmountExpr,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        keywords: Vec<Keyword>,
    },
    ModifyBoundEntryObject {
        modifier: Modifier,
    },
    GrantBoundEntrantHasteUntilNextTurn,
    /// The attacker in a once-becomes-blocked receipt.
    ModifyBlockedAttacker { modifier: Modifier },
    /// The opposing creature in a per-pair block receipt.
    ModifyBlockCounterpart { modifier: Modifier },
    GrantMenaceToAttackRecipientGroup,
    ModifyBoundPowerCostPermanent {
        modifier: Modifier,
    },
    ModifyOtherDeclaredAttackers {
        modifier: Modifier,
    },
    ModifyAttackersWithArtifactEntryBonus {
        subtype: String,
        base: Modifier,
        bonus: Modifier,
    },
    ModifyOtherCreaturesAttackingOpponents {
        modifier: Modifier,
    },
    ShareCombatKeywords {
        suite: CombatKeywordSuite,
    },
    ModifySourcePerDistinctDefendingPlayer,
    ModifySourcePerExtraBlocker {
        amount: u32,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        shrink: Option<[i32; 2]>,
    },
    OfferOptionalPayment {
        payer: RecipientRef,
        cost: OptionalPaymentCost,
        then_body: Vec<Operation>,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        else_body: Vec<Operation>,
        #[serde(default, skip_serializing_if = "is_false")]
        mandatory: bool,
    },
    /// Tap the selected battlefield snapshot and restrict its next untap.
    TapPublicSetAndProhibitUntap {
        predicate: ObjectPredicate,
        target_player: Option<u8>,
        /// If true the named player's next untap consumes the restriction,
        /// even if the permanent changes control before that step.
        use_target_player_untap: bool,
    },
    SetPublicTapState {
        predicate: ObjectPredicate,
        tapped: bool,
        #[serde(default, skip_serializing_if = "is_false")]
        exclude_source: bool,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        target_player: Option<u8>,
    },
    /// Tap one player's lands, then empty that player's mana pool.
    TapTargetPlayerLandsAndEmptyMana { target: u8 },
    ScheduleExtraCombat {
        plan: ExtraCombatPlan,
    },
    PreventCombatDamageFromTargetPlayersCreatures,
    CreateDamagePreventionShield {
        subject: DamagePreventionSubject,
        mode: DamagePreventionMode,
        damage_kind: DamagePreventionKind,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        application_group: Option<String>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        scope: Option<super::prevention_scope::DamagePreventionScope>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        aftermath: Option<ShieldAftermath>,
    },
    CreateDamageRedirection {
        scope: DamageRedirectionScope,
        destination: DamageRedirectionDestination,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        maximum_damage: Option<u32>,
        consume_on_application: bool,
    },
    MoveToOwnerLibrary {
        target: u8,
        position: LibraryPosition,
    },
    PutGraveyardTargetsInLibrary {
        position: LibraryPosition,
        #[serde(default, skip_serializing_if = "GraveyardTargetScope::is_own")]
        scope: GraveyardTargetScope,
    },
    MoveEnchantedCreature {
        destination: Zone,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        position: Option<LibraryPosition>,
    },
    MoveSourceToOwnerZone {
        destination: Zone,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        position: Option<LibraryPosition>,
    },
    LinkedExileSetup {
        lifetime: ExileLinkLifetime,
        subject: LinkedExileSubject,
    },
    ExileSourceWithAttacker,
    ExileBelowRevealedManaValue,
    ExileTargetUpToRevealedPower,
    /// CR 310.11b. Requires the intrinsic last-defense trigger and a paired reverse spell.
    SiegeDefeatCast,
    ExileTargets {
        targets: Vec<u8>,
    },
    AirbendTargets { subjects: AirbendSubjects },
    /// Exile up to two cards from one graveyard and drain once if any are creature cards.
    ExileSameGraveyardThenDrain,
    /// Exile the legal announced graveyard cards and use the committed creature results.
    ExileGraveyardGroupWithLife { outcome: GraveyardExileLife },
    ExileGraveyardGroupForClue { token: CardId },
    ExileGraveyardGroupForCopies { copies: GraveyardExileCopies },
    Bolster {
        amount: u32,
    },
    ChooseTurnMana { amount: AmountExpr },
    /// Controller main phases, optional mana of one color per Island
    /// controlled by the declared opponent, once per successful result.
    OfferManaForOpponentsIslands,
    BolsterArtifactTokenNames,
    BolsterTappedCreatures,
    ChooseManaAmount {
        amount: AmountExpr,
        combination: bool,
        colors: [bool; 5],
        #[serde(default, skip_serializing_if = "Option::is_none")]
        restriction: Option<ManaSpendRestriction>,
    },
    ChooseMana {
        amount: u32,
        #[serde(default, skip_serializing_if = "is_false")]
        combination: bool,
        colors: [bool; 5],
    },
    DiscardRandomAmount {
        amount: AmountExpr,
    },
    DiscardHands {
        players: RecipientRef,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        random_count: Option<u8>,
    },
    DiscardDrawUpTo {
        #[serde(default, skip_serializing_if = "Option::is_none")]
        maximum: Option<u32>,
        #[serde(default)]
        draw_offset: u8,
    },
    /// Simultaneously return each affected hand, shuffle, then draw each
    /// player's own committed library arrivals in APNAP order.
    ShuffleHandThenDraw { all_players: bool },
    /// All players draw the same maximum committed whole-hand discard count.
    DiscardHandsDrawGreatest,
    /// Whole-hand discard wheel (CR 701.8): discards each resolved live
    /// player's entire hand simultaneously, captures each player's actual
    /// committed discarded count, then draws `max(0, count + draw_offset)`
    /// cards for each resolved player in APNAP order.
    OptionalWholeHandRedraw { plan: OptionalHandRedrawPlan },
    DiscardHandsThenDraw {
        players: RecipientRef,
        draw_offset: i32,
    },
    /// Search the original target controller's zones for the committed prior name.
    SearchDepartedNameAcrossZones { all_matches: bool },
    SearchNamedLibraryOrGraveyard {
        name: String,
        #[serde(default, skip_serializing_if = "is_false")]
        optional: bool,
    },
    SearchTargetNamedLibrary {
        slot: u8,
        name: String,
        #[serde(default, skip_serializing_if = "is_false")]
        optional: bool,
    },
    ProhibitControllerLandsNextUntap,
    ProhibitSourceUntapDuringActorsNextUntap,
    ProhibitUntapSnapshot { scope: UntapSnapshotScope },
    ProhibitNextUntap {
        target: u8,
        steps: u8,
    },
    /// Tap one creature, suppressing step untaps while the source stays controlled.
    TapWhileSourceControlled { optional: bool },
    /// Tap the actual untapped creature and add colorless mana only on success.
    TapTargetForManaValue,
    TapSelectionWhileSourceRemainsTapped { predicate: ObjectPredicate },
    TapTargetWhileSourceRemainsTapped {
        target: u8,
    },
    Exploit,
    TemptWithTheRing,
    VentureIntoDungeon,
    VentureIntoUndercity,
    TakeInitiative,
    AcquireMonarch {
        recipient: RecipientRef,
    },
    CumulativeUpkeepLife {
        life_per_counter: u16,
    },
    CumulativeUpkeepAddMana { color: ManaColor },
    CumulativeUpkeepUnits { cost: UpkeepUnitCost },
    CumulativeUpkeepObjects {
        cost_per_counter: OptionalPaymentCost,
    },
    CumulativeUpkeep {
        cost_per_counter: ManaCost,
    },
    CumulativeUpkeepHybrid {
        colors: [ManaColor; 2],
    },
    UntapControlledCreaturesOnAttack,
    ScheduleDelayedTrigger {
        timing: DelayedScheduleTiming,
        ability_id: AbilityId,
        #[serde(default, skip_serializing_if = "is_false")]
        bind_source: bool,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        object_binding: Option<DelayedObjectBinding>,
    },
    /// Apply `action` to the exact `ObjectRef` incarnation bound in
    /// `EventKind::DelayedTriggerFired.referred`.
    ApplyDelayedReferredObject {
        action: DelayedFixedObjectAction,
    },
    CounterStackFollowup {
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        follow_if_uncounterable: bool,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        guard: Option<CounterSpellGuard>,
        target: u8,
        body: Vec<Operation>,
        #[serde(default, skip_serializing_if = "CounterTargetDestination::is_default")]
        destination: CounterTargetDestination,
    },
    PlacePlayerCounters {
        recipient: RecipientRef,
        counter: PlayerCounterName,
        amount: u32,
    },
    PlaceCountersOnTargetPlayerSet {
        target: u8,
        predicate: ObjectPredicate,
        kind: CounterKind,
        count: u32,
    },
    PlaceCountersThenFollowup { followup: CounterSetFollowup },
    PlaceCounterGroup { include_source: bool, kind: CounterKind, count: u32 },
    PlaceCounterGroups { placements: [(CounterKind, u32); 2] },
    PlaceScaledCountersOnThreeCreatures,
    PlaceCountersOnSet {
        predicate: ObjectPredicate,
        kind: CounterKind,
        count: u32,
    },
    CounterOtherCreaturesByToughness,
    CounterControlledCreaturesByPowerAboveBase,
    CounterCreaturesThatAttacked,
    CounterQualifiedAttackers,
    DoubleEnchantedPlusCounters,
    CounterEquippedCreatureBySubtype,
    CounterEnchantedPermanentByEntryX,
    CounterSourceByArrivalCount,
    DoubleCountersOnSet {
        predicate: ObjectPredicate,
        kind: CounterKind,
    },
    PlacePlayerCountersAmount {
        recipient: RecipientRef,
        counter: PlayerCounterName,
        amount: AmountExpr,
    },
    PlaceCountersOnSetAmount {
        predicate: ObjectPredicate,
        kind: CounterKind,
        amount: AmountExpr,
    },
    Proliferate,
    ProliferateForCreatureArrivals,
    AdjustTargetCounterKinds,
    AdjustOneTargetCounter { time_only_optional: bool },
    ProliferateThenPhaseOut,
    TimeTravel,
    AdjustTimeCountersAcrossZones { add: bool, amount: u16 },
    AdjustTargetTimeCountersWithX { add: bool },
    ChooseUntapLands {
        maximum: u32,
        controller_scope: UntapLandsControllerScope,
    },
    UntapControlledCreaturesAfterDungeon,
    GainControl {
        target: u8,
        duration: Duration,
        #[serde(default, skip_serializing_if = "is_false")]
        source_bound: bool,
    },
    /// CR 701.10a/b simultaneous permanent control exchange (`exchange_permanent_control`).
    ExchangePermanentControl {
        left: ExchangePermanentRef,
        right: ExchangePermanentRef,
    },
    GiveOtherControlledPermanents,
    RestoreCreatureControlToOwners,
    RestorePermanentControlToOwners,
    RestoreNontokenPermanentControlToOwners,
    /// Gain control of the legal announced creature set, then untap and grant haste.
    GainControlAnnouncedCreatures,
    /// Indefinite control of the legal members of a paid target group.
    GainControlAnnouncedPermanents,
    /// CR 613.1b Layer 2 mass permanent control-changing effect (`gain_control_set`).
    GainControlSet {
        predicate: ObjectPredicate,
        duration: Duration,
        #[serde(default, skip_serializing_if = "is_false")]
        untap: bool,
        #[serde(default, skip_serializing_if = "is_false")]
        haste: bool,
        #[serde(default, skip_serializing_if = "is_false")]
        untap_before_control: bool,
    },
    /// CR 613.1b Layer 2 control transfer to a specified player recipient
    /// (`give_control`: Donate, Harmless Offering, Wrong Turn, Humble Defector,
    /// Bazaar Trader, Starke of Rath, etc.).
    GiveControl {
        target: ControlTarget,
        recipient: RecipientRef,
        duration: Duration,
    },
    AddManaForEntryLandSubtype {
        color: ManaColor,
        subtype: String,
    },
    AddMana {
        color: ManaColor,
        amount: AmountExpr,
        retain_until: ManaRetention,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        spend_restriction: Option<ManaSpendRestriction>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        recipient: Option<RecipientRef>,
    },
    ReanimateAfterMill,
    BounceForPowerCounters,
    ReanimateAttacking,
    OfferLifeToCounterCast { half: bool },
    DrawOpponentHandSurplus,
    ChooseControlRecipient { target: ControlTarget },
    DrawTargetOpponentHandSurplus,
    SpareBeforeDestruction { include_planeswalkers: bool },
    /// A resolving controller chooses one object from each applicable public role.
    ChoosePublicObject { choice: PublicObjectChoice },
    CollectiveSourceDamage {
        amount: u32,
        opponents_only: bool,
        result: Vec<Operation>,
    },
    ChooseOption {
        player: RecipientRef,
        options: Vec<Vec<Operation>>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        target: Option<u8>,
    },
    AddSourceTypesUntilEndOfTurn {
        types: Vec<CardType>,
    },
    /// CR 702.79a (Persist) / CR 702.93a (Undying): return the departed source
    /// card from its owner's graveyard under its owner's control with one
    /// `entry_counter` if its captured departure snapshot had zero of that
    /// counter and its zone-change counter still matches.
    DeathReturnWithCounter {
        entry_counter: CounterKind,
    },
    /// CR 701.44 (Amass): if controller controls no Army, create a 0/0 black
    /// Army creature token; choose an Army they control, add `subtype` if
    /// absent, and put `amount` +1/+1 counters on it.
    Amass {
        amount: AmountExpr,
        subtype: String,
    },
    /// CR 701.30 (Populate): choose a creature token you control and create a
    /// token copy of it.
    Populate,
    PopulateWithHasteAndCleanup,
    /// Create a fixed token for the opponent selected as the spell was cast.
    CreatePromisedToken { token: CardId },
    /// CR 701.35 (Investigate sequentially): investigate N separate times,
    /// creating a predefined Clue token and publishing a distinct
    /// `TokensCreated` + `ZoneChanged` event pair for each iteration.
    InvestigateSequential {
        clue_token: CardId,
        count: InvestigateCount,
    },
    /// Second token instruction of an attached-player attack trigger.
    CreateAttackingOpponentToken { token: CardId },
    CreateDeclaredAttackerToken { token: CardId, attacking: bool },
    CreateTokenIfCastSpellAllColors { token: CardId },
    CreateTokenBySourceCounterThreshold { token: CardId, counter: CounterKind, minimum: u32 },
    /// One fixed token per +1/+1 counter on the departing creature.
    CreateTokensForDepartureCounters { token: CardId },
    CreateTokensForPlayerTotals { token: CardId, measure: TokenPlayerMeasure },
    /// CR 707.10: copy a spell or activated/triggered ability on the stack.
    ChangeSingleSpellTarget,
    ChangeSingleStackTarget,
    RedirectStackTargetToSource { optional: bool },
    ChooseNewStackTargets,
    LoseLifeForTargetSpellManaValue,
    CopyStackItem {
        source: StackCopySource,
        #[serde(default, skip_serializing_if = "StackCopyTargetMode::is_default")]
        target_mode: StackCopyTargetMode,
    },
    /// Phase the still-legal members of one announced group simultaneously.
    PhaseOutTargets {},
    /// Phase out the resolving ability controller's current lands together.
    PhaseOutControlledLands,
    /// Untap the creature cohort, phase it out until source departure and count the committed roots.
    UntapAndHoldCreaturesWithTimeCounters,
    /// Phase out the original other nonland target with a source control hold if still eligible.
    PhaseOutTargetWhileSourceControlled,
    /// Resolve the live Equipment relation or its sealed activation-time fallback.
    PhaseOutEquippedCreature,
    /// CR 702.26: phase out the targeted permanent.
    PhaseOutPermanent {
        target: u8,
    },
    GoadCreatures {
        scope: GoadCreatureScope,
    },
    /// CR 701.38: goad the targeted creature permanent until the goader's next
    /// turn (or for the rest of the game when `rest_of_game` is true).
    Goad {
        target: u8,
        #[serde(default, skip_serializing_if = "is_false")]
        rest_of_game: bool,
    },
    /// CR 701.29: detain the targeted permanent until the controller's next turn.
    Detain {
        target: u8,
    },
    DetainOpponentsNonlands { maximum_mana_value: u16 },
    /// CR 701.60: suspect the targeted creature permanent (grants menace and
    /// prevents blocking until no longer suspected or it leaves the battlefield).
    Suspect {
        target: u8,
    },
    /// CR 701.34: manifest the top card of the controller's library face down
    /// as a 2/2 creature permanent.
    ManifestTop,
    /// Place +1/+1 counters after the exact face-down arrival is committed.
    ManifestTopWithCounters { amount: AmountExpr },
    /// Attach the triggering Equipment to the chosen manifested creature.
    ManifestDreadAttachSource,
    ManifestTopTwo,
    ManifestHand,
    CloakTop,
    CloakTopFiveChooseTwo,
    /// CR 701.58 (CR 701.40b): look at the top two cards of the controller's
    /// library privately, manifest one face down as a 2/2 creature permanent,
    /// and put the other into the owner's graveyard.
    ManifestDread,
    ManifestForTargetController { dread: bool },
    /// Manifest dread, then place counters on that exact manifested occurrence.
    ManifestDreadWithCounters { count: u32 },
    /// CR 701.34 / CR 303.4: source enchantment becomes an Aura with enchant
    /// creature, manifests the top card of its controller's library, and
    /// attaches itself to that manifested creature if legal.
    ManifestTopAttachSourceAsAura,
    /// CR 207.2c (Kinship): look at the top card of the controller's library; if
    /// it shares a creature type with the source permanent, reveal it and execute
    /// `followup`.
    KinshipReveal {
        followup: Vec<Operation>,
    },
    /// Reveal matching cards from the controller's hand publicly (or behold a
    /// matching permanent/hand card for `BeholdSubtypeTreasure`), then execute
    /// `followup`. Schema v1 requires `color: Some(_)`; v2/v3 require `color: None`.
    RevealColoredHandThenEffect {
        #[serde(default, skip_serializing_if = "Option::is_none")]
        color: Option<ManaColor>,
        followup: ColoredHandFollowup,
    },
    /// CR 122.8. Put the source's pre-departure counters on a controlled creature.
    PlaceSourceDepartureCounters { target: u8, death_only: bool },
    /// Place the declared positive shares of the sole counter division.
    DistributeCounters { kind: CounterKind },
    /// CR 702.43a (Modular): optionally move the source's +1/+1 counters from
    /// its LKI departure snapshot onto the targeted artifact creature.
    OfferModularCounterTransfer {
        target: u8,
    },
    /// CR 702.54a (Graft): optionally move one +1/+1 counter from the source
    /// permanent onto the entering creature permanent carried by the trigger event.
    OfferGraftCounterMovement,
    /// CR 702.116a (Myriad): for each opponent other than the defending
    /// player, optionally create a tapped and attacking token copy of the
    /// source attacking that opponent, exiled at end of combat.
    ChooseMyriadTokenDestinations,
    /// CR 702.141a (Encore): for each living opponent, create a token copy
    /// of the exiled graveyard source card with haste that must attack that
    /// opponent this turn if able, sacrificed at the next end step.
    EncoreTokens,
    /// CR 702.101a (Extort): optionally pay {W/B}; if paid, each opponent
    /// loses 1 life and the controller gains life equal to the total lost.
    Extort,
    /// Move cards from the specified players' graveyards (and optionally hands
    /// and/or the source) into their owners' libraries, optionally returning
    /// owned commanders to the command zone.
    RecycleGraveyardsIntoLibraries {
        players: RecipientRef,
        #[serde(default, skip_serializing_if = "is_false")]
        include_hand: bool,
        #[serde(default, skip_serializing_if = "is_false")]
        include_source: bool,
        #[serde(default, skip_serializing_if = "is_false")]
        nonland_only: bool,
        #[serde(default, skip_serializing_if = "is_false")]
        return_owned_commanders: bool,
        placement: RecycleLibraryPlacement,
    },
    /// Select up to `count` matching cards uniformly at random from the
    /// controller's graveyard via the deterministic state RNG and return them
    /// to their owner's hand (or to the battlefield under the controller's
    /// control when `creature_to_battlefield` is true and the chosen card is a
    /// creature, e.g. Deadbridge Chant).
    ReturnRandomGraveyardCards {
        count: RandomGraveyardCount,
        subject: RandomGraveyardSubject,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        subtype: Option<String>,
        #[serde(default, skip_serializing_if = "is_false")]
        creature_to_battlefield: bool,
    },
    /// Mark the source permanent as prepared.
    PrepareSource,
    PrepareTarget { target: u8 },
    /// CR 716.2a (Class): advance the source Class enchantment to `level`.
    GainClassLevel {
        level: u8,
    },
    /// CR 701.47 (Connive): `player` causes `card` to connive `count` times.
    Connive {
        card: ConniveCardRef,
        player: ConnivePlayerRef,
        count: u32,
    },
    /// Untap the permanent attached to the source via `relation`.
    UntapSourceAttachment {
        relation: SourceAttachmentRelation,
    },
    /// Create a regeneration shield on the permanent attached to the source via `relation`.
    RegenerateSourceAttachment {
        relation: SourceAttachmentRelation,
    },
    /// Grant a combat declaration restriction to the permanent attached to the source via `relation`.
    GrantSourceAttachmentDeclarationRestriction {
        relation: SourceAttachmentRelation,
        restriction: np_program_combat::DeclarationRestriction,
    },
    /// Choose a creature type and apply the specified typed effect.
    ChooseCreatureType {
        #[serde(default, skip_serializing_if = "Option::is_none")]
        excluded: Option<String>,
        effect: CreatureTypeChoiceEffect,
    },
    /// Choose a basic land type (optionally restricted to `choices`) and apply
    /// Layer 4 subtype replacement until end of turn (CR 305.7).
    SetTargetBasicLandType { target: u8, basic: BasicLandType, duration: Duration },
    ChooseBasicLandType {
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        choices: Vec<np_program_queries::land_types::BasicLandType>,
        targets: BasicLandTypeTargetSet,
    },
    /// Place `amount` counters of `kind` onto the permanent attached to/by the source.
    AddCountersToAttached {
        target: SourceAttachmentRelation,
        kind: CounterKind,
        amount: u32,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        required_color: Option<ManaColor>,
    },
    /// Put counters on 1 to 3 targeted permanents (including support/split-two forms).
    AddCountersToTargets {
        targets: Vec<u8>,
        kind: CounterKind,
        count: MultiTargetCounterAmount,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        up_to: Option<u32>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        support_source_context: Option<SupportSourceContext>,
        #[serde(default, skip_serializing_if = "is_false")]
        announced_target_count: bool,
    },
    /// Counter the stack object bound in `$context.stack` (CR 701.5a).
    CounterContextStack {
        #[serde(default, skip_serializing_if = "CounterTargetDestination::is_default")]
        destination: CounterTargetDestination,
    },
    /// CR 701.60: suspect the permanent attached to the source.
    SuspectSourceAttachment,
    /// CR 701.60: suspect the source permanent.
    SuspectSource,
    /// CR 701.60: remove suspected status from matching permanents (or all if omitted).
    ClearSuspected {
        #[serde(default, skip_serializing_if = "Option::is_none")]
        predicate: Option<ObjectPredicate>,
    },
    /// CR 701.63 (Endure): put `amount` +1/+1 counters on the source or create an `amount`/`amount` Spirit token.
    Endure {
        amount: AmountExpr,
    },
    /// Reanimate a targeted graveyard card with a structured followup clause.
    ReanimateWithFollowup {
        target: u8,
        #[serde(default, skip_serializing_if = "is_false")]
        tapped: bool,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        entry_counter: Option<EntryCounterOperand>,
        followup: Box<ReanimateFollowup>,
    },
    /// Reanimate the top creature card of the controller's graveyard.
    ReanimateControllerGraveyardTop {
        #[serde(default, skip_serializing_if = "is_false")]
        tapped: bool,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        followup: Option<Box<ReanimateFollowup>>,
    },
    /// Reanimate the `$context.card` LKI snapshot under `controller`.
    ReanimateContextCardLki {
        controller: ReanimateReturnController,
        #[serde(default, skip_serializing_if = "is_false")]
        tapped: bool,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        entry_counter: Option<EntryCounterOperand>,
        #[serde(default, skip_serializing_if = "is_false")]
        return_as_enchantment: bool,
        #[serde(default, skip_serializing_if = "is_false")]
        transformed_entry: bool,
    },
    /// Return the `$context.card` LKI snapshot from its graveyard to its owner's hand (CR 400.7).
    ReturnContextCardLkiToOwnerHand {
        #[serde(default, skip_serializing_if = "is_false")]
        require_graveyard: bool,
        #[serde(default, skip_serializing_if = "is_false")]
        expected_zone_change_counter: bool,
    },
    /// Return a permanent from the scoped graveyard on attachment departure.
    ReanimateAttachmentDeparture {
        graveyard_scope: AttachmentReturnGraveyardScope,
        timing: AttachmentReturnTiming,
        #[serde(default, skip_serializing_if = "is_false")]
        transformed: bool,
    },
    /// Restrict the surviving members of the preceding damage group this turn.
    ProhibitDamageGroupBlocking,
    SetTargetGroupColorUntilEndOfTurn {
        color: ManaColor,
    },
    GrantFlyingToAnnouncedAttackers,
    SetTargetZoneColor {
        target: u8,
        colors: Vec<ManaColor>,
    },
    GrantTemporaryLandMana { grant: super::continuous::TemporaryLandMana },
    GrantTemporaryBounceActivation { ability: Box<super::AbilityDefinition> },
    AddTargetColorUntilEndOfTurn { target: u8, color: ManaColor },
    ModifyAnnouncedCreatures { modifier: Modifier },
    ModifyTargets {
        targets: Vec<u8>,
        modifier: Modifier,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        up_to: Option<u32>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        condition: Option<ObjectPredicate>,
    },
    /// Create attacking tokens with per-token destination choice (CR 508.4).
    ChooseAttackingTokenDestinations {
        source: AttackingTokenSource,
        amount: AmountExpr,
        tapped: bool,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        cleanup: Option<TokenCleanup>,
        destination_scope: AttackDestinationScope,
        #[serde(default, skip_serializing_if = "is_false")]
        declared_defender_token: bool,
        #[serde(default, skip_serializing_if = "is_false")]
        other_attacker_token_result: bool,
    },
    /// Exile the permanent attached to the source via `relation`.
    ExileSourceAttachment {
        relation: SourceAttachmentRelation,
    },
    /// Destroy the permanent attached to the source via `relation`.
    DestroySourceAttachment {
        relation: SourceAttachmentRelation,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        required_card_type: Option<CardType>,
    },
    /// Tap the permanent attached to the source via `relation`, optionally unattaching equipment.
    TapSourceAttachment {
        relation: SourceAttachmentRelation,
        #[serde(default, skip_serializing_if = "is_false")]
        unattach_equipment: bool,
    },
    /// Tap the event-carried permanent identified by `source`.
    TapEventObject {
        source: EventObjectRef,
    },
    /// Prohibit the event-carried permanent identified by `source` from untapping
    /// during its controller's next `steps` untap steps (1 or 2).
    ProhibitNextUntapEventObject {
        source: EventObjectRef,
        steps: u8,
    },
    /// Phase out the source permanent.
    PhaseOutSource,
    /// Move a face-up exiled target to its owner's graveyard.
    PutExiledCardInOwnerGraveyard { target: u8 },
    /// Move the event-carried card to its owner's `destination` zone.
    MoveEventCardToOwnerZone {
        destination: Zone,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        position: Option<LibraryPosition>,
        #[serde(default, skip_serializing_if = "is_false")]
        require_zone_change_counter: bool,
    },
    /// Exile cards that died as part of the triggering event.
    ExileDeathArrivals,
    Haunt { target: u8 },
    ExileDeathForReflexive { result: DeathExileResult },
    ExileDistinctControllerTargets,
    /// Return up to one artifact or creature per opponent to its owner's hand.
    ReturnDistinctOpponentPermanentsToHand,
    /// Exile the triggering death arrival(s) matching the subscribed subject
    /// if still in the graveyard with matching CR 400.7 incarnation; if at least
    /// one card is actually exiled, return the announced graveyard `target` to
    /// its owner's hand (checking incarnation + graveyard zone; e.g. Greenwarden of Murasa).
    ExileDeathArrivalsThenReturnTargetToHand {
        target: u8,
    },
    /// Move the announced battlefield permanent `target` into its owner's
    /// library (checking incarnation + battlefield zone), shuffle that library,
    /// and have that owner discover its last-known mana value (CR 701.20a, CR 701.55a;
    /// e.g. Zoyowa's Justice).
    ShuffleTargetIntoLibraryThenOwnerDiscovers {
        target: u8,
    },
    /// Reanimate all surviving announced graveyard creature/planeswalker targets
    /// under the resolving controller's control after the resolving spell deals
    /// damage to that controller equal to their total mana value (CR 608.2b/c/h;
    /// e.g. Command the Dreadhorde).
    ReanimateGraveyardTargetsWithSelfDamage,
    /// Exile a discarded card and permit playing it for `duration`.
    ExileDiscardedCardForPlay {
        duration: crate::artifacts::library::ImpulseDuration,
    },
    /// Cast a targeted (or resolution-chosen) card from a graveyard during resolution
    /// (CR 608.2g), reusing play-permission tracking and stack-departure exile replacement.
    CastTargetedGraveyardSpell {
        source: GraveyardSpellSource,
        owner: GraveyardSpellOwner,
        #[serde(default)]
        payment: GraveyardSpellPayment,
        #[serde(default)]
        exile_on_graveyard: GraveyardSpellExile,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        mana_value_max: Option<u32>,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        types_any: Vec<CardType>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        subtype: Option<String>,
        #[serde(default, skip_serializing_if = "is_false")]
        allow_land_play: bool,
    },
    /// A resolving look or reveal and its immediate child cast window.
    CastFromTopLibrary { plan: TopLibraryCast },
    /// Room-only opcodes, never generic permissions to cast later in the turn.
    #[serde(skip_deserializing)]
    DungeonRunestoneCaverns,
    #[serde(skip_deserializing)]
    DungeonMadWizardLair,
    DungeonThroneOfTheDeadThree,
    /// Optional resolution-time free cast from hand or command zone (CR 601.2 / 608.2g).
    BoundedHandCast {
        #[serde(default, skip_serializing_if = "BoundedHandCastOrigin::is_default")]
        origin: BoundedHandCastOrigin,
        limit: BoundedHandCastLimit,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        types_any: Vec<CardType>,
        #[serde(default, skip_serializing_if = "is_false")]
        exclude_land: bool,
        #[serde(default, skip_serializing_if = "is_false")]
        or_put_land_onto_battlefield: bool,
    },
    /// Exile the top `count` cards of the controller's library face up, choose
    /// one of them, and grant permission to play that card for `duration`.
    ExileTopAndChooseForPlay {
        count: u16,
        #[serde(
            default,
            skip_serializing_if = "crate::artifacts::library::ImpulseDuration::is_default"
        )]
        duration: crate::artifacts::library::ImpulseDuration,
    },
    /// Grant a combat declaration restriction to every permanent matching `predicate`.
    GrantSetDeclarationRestriction {
        predicate: ObjectPredicate,
        restriction: np_program_combat::DeclarationRestriction,
    },
    /// Destroy all permanents matching `batch`, then execute `followup`.
    DestroyAllWithFollowup {
        batch: DestructionBatch,
        scope: ObjectPredicate,
        followup: DestroyAllFollowup,
    },
    /// Fixed Equipment slot 0 attaches to either this activation source or creature slot 1.
    AttachTargetEquipment { to_source: bool },
    AttachTargetAuraOrEquipment,
    /// Move the exact Aura source to the sole announced creature target.
    AttachSourceAura,
    /// Attach the targeted permanent to the event entry object.
    AttachTargetToEntry {
        target: u8,
    },
    /// Attach the source permanent to the event entry object.
    AttachSourceToEntry,
    /// Attach the event entry object to the targeted permanent.
    AttachEntryToTarget {
        target: u8,
    },
    /// Create `count` command-zone emblems from the pack's emblem catalog for `recipient`.
    CreateEmblem(CreateEmblemSpec),
    /// Deal `amount` damage to `target` and replace the scoped incarnation's death with exile.
    DamageWithDeathExile {
        amount: AmountExpr,
        target: u8,
        scope: DeathExileScope,
    },
    /// Deal creature power-based damage between generalized `PowerDamageParticipant` selectors.
    CreaturePowerDamageBy {
        source: PowerDamageParticipantRef,
        recipient: PowerDamageParticipantRef,
        mode: CreatureDamageMode,
    },
    /// Station: place charge counters equal to the bound tapped creature's power onto the source.
    Station,
    /// Incubate: create `repetitions` Incubator tokens entering with `amount` +1/+1 counters.
    Incubate {
        amount: AmountExpr,
        repetitions: u32,
    },
    /// Earthbend (CR 701.66): animate target land you control as a 0/0 creature with
    /// haste (still a land), place `amount` +1/+1 counters on it, and register its
    /// delayed die-or-exile return-to-battlefield-tapped trigger.
    Earthbend {
        target: u8,
        amount: AmountExpr,
    },
    /// Create a token from `token` and place `amount` counters on it.
    CreateTokenThenCounters {
        token: TokenDefinition,
        amount: AmountExpr,
    },
    /// Prompt the controller to choose a matching damage source and apply a prevention shield or redirection.
    ChooseDamageSource {
        prompt: String,
        source_predicate: ChooseDamageSourcePredicate,
        outcome: ChooseDamageSourceOutcome,
    },
    /// Remove `count` counters of `kind` from `target` (or the source permanent when `None`).
    RemoveCounters {
        #[serde(default, skip_serializing_if = "Option::is_none")]
        target: Option<u8>,
        kind: CounterKind,
        count: u32,
    },
    /// Add one of each counter kind already on the announced permanent or player.
    /// Double each kind of player counter already on this ability's controller.
    DoubleControllerCounters,
    IncrementTargetCounterKinds { target: u8 },
    /// Put one +1/+1 counter on the target, double that kind, then gain life
    /// equal to the resulting live count on that creature.
    AddDoublePlusCountersAndGainLife { target: u8 },
    /// Double counters on each targeted permanent (`kind: None` doubles every counter kind).
    DoubleCountersOnTargets {
        targets: Vec<u8>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        kind: Option<CounterKind>,
        #[serde(default, skip_serializing_if = "is_false")]
        announced_target_count: bool,
    },
    /// Each affected controller creates one fixed token per qualifying permanent.
    DestroyForControllerTokens {
        token: CardId,
        destroyed_only: bool,
        #[serde(default, skip_serializing_if = "is_false")]
        graveyard_only: bool,
    },
    /// Destroy targeted permanents, supporting dynamic announced target counts (X / any number).
    DestroyTargets {
        targets: Vec<u8>,
        regeneration: RegenerationPolicy,
        #[serde(default, skip_serializing_if = "is_false")]
        announced_target_count: bool,
    },
    /// Move counters from `from` (source when `None`) to `to` (source when `None`).
    /// `kind: None` moves all counter kinds; `count: None` moves all matching counters.
    MoveCounters {
        #[serde(default, skip_serializing_if = "Option::is_none")]
        from: Option<u8>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        to: Option<u8>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        kind: Option<CounterKind>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        count: Option<u32>,
        #[serde(default, skip_serializing_if = "is_false")]
        optional: bool,
    },
    /// Destroy the event-carried permanent identified by `ref_kind`.
    DestroyEventObject {
        ref_kind: EventObjectRef,
        regeneration: RegenerationPolicy,
    },
    /// Make receiver(s) a copy of a model object for `duration` (CR 707.2).
    CopyUntilEndOfTurn {
        scope: TemporaryCopyScope,
        duration: Duration,
    },
    GrantNextUncounterable { scope: NextUncounterableScope },
    /// Grant resolving-controller spell cost reductions or one-shot free-cast
    /// permissions (`grant_next_spell_cost_reduction`).
    GrantNextSpellCostReduction {
        grants: Vec<NextSpellCostGrant>,
    },
    GrantCastBenefits { benefits: Vec<CastBenefit> },
    /// Reveal the top five cards and divide them with one opponent.
    PublicLibraryPiles { opponent_divides: bool },
    /// CR 603.12: reflexive triggered ability created when an action is taken.
    ReflexiveTrigger {
        controller: RecipientRef,
        #[serde(default, skip_serializing_if = "is_false")]
        target_schema_present: bool,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        targets: Vec<TargetRequirement>,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        target_groups: Vec<TargetGroup>,
        body: Vec<Operation>,
        #[serde(default, skip_serializing_if = "is_false")]
        paid_x_binding: bool,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        mechanic_ids: Vec<String>,
    },
    /// Cause `recipient` (a player recipient) to win the game (CR 104.2b).
    LoseTargetPlayer,
    LoseControllerAtGrantedEndStep,
    ExtraTurnWithEndStepLoss { ability_id: String },
    WinGame { recipient: RecipientRef },
    WinOnAttackTotals,
    /// Only the unpaid branch of a controller's scheduled upkeep payment.
    LoseOnUnpaidUpkeep,
    /// Set `recipient`'s life total to `value` (CR 119.5).
    SetLifeTotal {
        recipient: RecipientRef,
        value: SetLifeTotalValue,
    },
    /// Exchange the life totals of two distinct players (CR 701.12a / 701.12c / 119.7 / 119.8).
    ExchangeLifeTotals {
        first: RecipientRef,
        second: RecipientRef,
    },
    /// Exchange `recipient`'s life total with the source permanent's current effective
    /// power or toughness (CR 701.12a / 701.12g / 119.7 / 119.8 / 613.4b).
    ExchangeLifeAndSourceCharacteristic {
        recipient: RecipientRef,
        characteristic: SourceLifeExchangeCharacteristic,
    },
    /// CR 613.4d Layer 7d: switch power and toughness until end of turn.
    /// When both `target` and `predicate` are `None`, applies to `$source.zone_object`.
    /// Switch the power and toughness of the legal members of the announced creature group.
    SwitchAnnouncedCreatureStats,
    SwitchPowerToughness {
        #[serde(default, skip_serializing_if = "Option::is_none")]
        target: Option<u8>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        predicate: Option<ObjectPredicate>,
    },
    /// CR 107.1b / CR 613.4c Layer 7c: multiply creature power and/or toughness by
    /// `factor` (e.g. double or triple) until end of turn by reading signed effective
    /// stats at resolution and installing fixed Layer 7c delta modifiers. Any optional
    /// `keywords` are granted in Layer 6 alongside the delta.
    MultiplyStats {
        target: MultiplyStatsTarget,
        stat: MultipliedStat,
        factor: u32,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        keywords: Vec<Keyword>,
    },
    /// Provoke / CR 509.1c: untap target blocker (if requested) and require it to block source this combat.
    RequireBlockingThisCombat {
        blocker: u8,
        #[serde(default, skip_serializing_if = "is_false")]
        untap_blocker: bool,
    },
    /// CR 702.49a: put the revealed Ninjutsu source onto the battlefield tapped and attacking.
    NinjutsuEntry,
    BecomeBlocked { target: u8 },
    /// CR 506.4: remove a live combat participant, honoring the authored untap order.
    RemoveFromCombat {
        subject: RemoveFromCombatSubject,
        #[serde(default, skip_serializing_if = "is_false")]
        untap_before: bool,
        #[serde(default, skip_serializing_if = "is_false")]
        untap_after: bool,
    },
    /// Untargeted resolution-time graveyard card choice returning chosen card(s) to hand or battlefield.
    ChooseGraveyardCardToZone {
        spec: Box<ChooseGraveyardReturnSpec>,
    },
    /// CR 701.55 / CR 701.57: Exile cards from the top of the controller's
    /// library until a nonland card with mana value `<= amount` is exiled;
    /// optionally cast it without paying its mana cost or put it into hand,
    /// then put the rest on the bottom in a random order.
    Discover {
        amount: AmountExpr,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        tapped_treasure_difference: Option<CardId>,
    },
    /// Put a commander you own from your command zone into your hand
    /// (e.g. Command Beacon, Road of Return mode 2).
    ReturnOwnCommanderToHand,
    /// Draw X cards and lose X life, where X is the mana value of a
    /// commander you own on the battlefield or in the command zone
    /// (e.g. Stinging Study).
    DrawAndLoseLifeByOwnedCommanderManaValue,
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

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum PublicZoneSelection {
    ExileAllHandsAndGraveyards { include_artifacts_creatures_and_lands: bool },
    CurrentTurnGraveyard { scope: CurrentTurnGraveyardReturn },
    BattlefieldCreaturesToHand,
    BattlefieldCreaturePowerAgainstHandSize { greater: bool },
    OpponentCreaturesByIslandCountToHand,
    OwnGraveyardCreaturesAndPlaneswalkersByAnnouncedX,
    OpponentsGraveyardsToExile,
    AnnouncedPlayerGraveyardsToExile,
    Filtered {
        origin: Zone,
        destination: Zone,
        axis: PublicZoneRelationAxis,
        scope: PublicZoneSeatScope,
        #[serde(default, skip_serializing_if = "is_false")]
        exclude_source: bool,
        predicate: ObjectPredicate,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        battlefield_controller: Option<RecipientRef>,
        #[serde(default, skip_serializing_if = "is_false")]
        battlefield_tapped: bool,
    },
    SameName {
        origin: Zone,
        destination: Zone,
        axis: PublicZoneRelationAxis,
        scope: PublicZoneSeatScope,
        target: u8,
        predicate: ObjectPredicate,
    },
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

impl PublicZoneSelection {
    pub fn destination(&self) -> Zone {
        match self {
            Self::OwnGraveyardCreaturesAndPlaneswalkersByAnnouncedX
            | Self::CurrentTurnGraveyard {
                scope: CurrentTurnGraveyardReturn::AllCreaturesToBattlefield
                    | CurrentTurnGraveyardReturn::OwnPermanentsToOwnerBattlefield
                    | CurrentTurnGraveyardReturn::AllArtifactsCreaturesEnchantmentsLandsToOwnerBattlefield,
            } => Zone::Battlefield,
            Self::CurrentTurnGraveyard { .. }
            | Self::BattlefieldCreaturesToHand | Self::OpponentCreaturesByIslandCountToHand => Zone::Hand,
            Self::OpponentsGraveyardsToExile | Self::AnnouncedPlayerGraveyardsToExile
            | Self::ExileAllHandsAndGraveyards { .. }
            | Self::BattlefieldCreaturePowerAgainstHandSize { .. } => Zone::Exile,
            Self::Filtered { destination, .. } | Self::SameName { destination, .. } => {
                *destination
            }
        }
    }

    pub fn validate(&self) -> Result<(), Error> {
        match self {
            Self::CurrentTurnGraveyard { .. }
            | Self::BattlefieldCreaturesToHand | Self::OpponentCreaturesByIslandCountToHand
            | Self::OwnGraveyardCreaturesAndPlaneswalkersByAnnouncedX
            | Self::BattlefieldCreaturePowerAgainstHandSize { .. }
            | Self::OpponentsGraveyardsToExile | Self::AnnouncedPlayerGraveyardsToExile
            | Self::ExileAllHandsAndGraveyards { .. } => Ok(()),
            Self::Filtered {
                origin,
                destination,
                exclude_source,
                predicate,
                battlefield_controller,
                battlefield_tapped,
                ..
            } => {
                if !matches!(origin, Zone::Battlefield | Zone::Graveyard) {
                    return Err(invalid_artifact(
                        "filtered public zone move origin must be battlefield or graveyard",
                    ));
                }
                if !matches!(
                    destination,
                    Zone::Hand | Zone::Exile | Zone::Command | Zone::Battlefield
                ) {
                    return Err(invalid_artifact(
                        "filtered public zone move destination must be hand, exile, command, or battlefield",
                    ));
                }
                if *destination == Zone::Battlefield && *origin != Zone::Graveyard {
                    return Err(invalid_artifact(
                        "filtered public zone move to battlefield requires a graveyard origin",
                    ));
                }
                if *destination != Zone::Battlefield
                    && (battlefield_controller.is_some() || *battlefield_tapped)
                {
                    return Err(invalid_artifact(
                        "battlefield entry options require a battlefield destination",
                    ));
                }
                if let Some(controller) = battlefield_controller {
                    controller.validate()?;
                    if !is_player_recipient(controller) {
                        return Err(invalid_artifact(
                            "filtered public zone move battlefield_controller must be a player recipient",
                        ));
                    }
                }
                if *exclude_source && *origin != Zone::Battlefield {
                    return Err(invalid_artifact(
                        "exclude_source requires a battlefield origin",
                    ));
                }
                predicate.validate()
            }
            Self::SameName {
                origin,
                destination,
                axis,
                scope,
                predicate,
                ..
            } => {
                if !matches!(origin, Zone::Battlefield | Zone::Graveyard) {
                    return Err(invalid_artifact(
                        "same-name public zone move origin must be battlefield or graveyard",
                    ));
                }
                if !matches!(destination, Zone::Hand | Zone::Exile) {
                    return Err(invalid_artifact(
                        "same-name public zone move destination must be hand or exile",
                    ));
                }
                if *origin == Zone::Graveyard && *axis != PublicZoneRelationAxis::Owner {
                    return Err(invalid_artifact(
                        "same-name graveyard move requires owner relation axis",
                    ));
                }
                if !matches!(
                    scope,
                    PublicZoneSeatScope::Any
                        | PublicZoneSeatScope::Actor
                        | PublicZoneSeatScope::Opponents
                ) {
                    return Err(invalid_artifact(
                        "same-name public zone move scope must be any, actor, or opponents",
                    ));
                }
                predicate.validate()
            }
        }
    }
}

/// Follow-up action applied after `Operation::MovePublicZoneSetWithFollowup`
/// commits its zone-change batch, counted over committed arrived objects
/// matching `predicate` in the destination zone.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub struct PublicZoneFollowup {
    pub predicate: ObjectPredicate,
    pub action: PublicZoneFollowupAction,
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

impl PublicZoneFollowup {
    pub fn matches_selection(&self, selection: &PublicZoneSelection) -> bool {
        if self.action == PublicZoneFollowupAction::GrantHasteToArrivals {
            return self.predicate == (ObjectPredicate {
                zones: vec![Zone::Battlefield],
                ..Default::default()
            }) && matches!(selection, PublicZoneSelection::Filtered {
                origin: Zone::Graveyard, destination: Zone::Battlefield, axis: PublicZoneRelationAxis::Owner,
                scope: PublicZoneSeatScope::Actor, exclude_source: false, predicate,
                battlefield_controller: Some(RecipientRef::Controller), battlefield_tapped: false,
            } if *predicate == (ObjectPredicate {
                zones: vec![Zone::Graveyard], types_all: vec![CardType::Artifact],
                token: Some(false), ..Default::default()
            }));
        }
        matches!(selection, PublicZoneSelection::Filtered {
            origin: Zone::Graveyard, destination: Zone::Exile, axis: PublicZoneRelationAxis::Owner,
            exclude_source: false, ..
        })
    }

    pub fn validate(&self) -> Result<(), Error> {
        self.predicate.validate()?;
        match &self.action {
            PublicZoneFollowupAction::GrantHasteToArrivals => Ok(()),
            PublicZoneFollowupAction::GainLifePerCard { amount_per_card } => {
                validate_positive_u32(
                    *amount_per_card,
                    "public zone move followup life gain per card must be positive",
                )
                .map_err(invalid_artifact)
            }
            PublicZoneFollowupAction::AddSourceCountersPerCard {
                amount_per_card, ..
            } => validate_positive_u32(
                *amount_per_card,
                "public zone move followup counter count per card must be positive",
            )
            .map_err(invalid_artifact),
            PublicZoneFollowupAction::CreateTokenPerCard {
                token,
                quantity_per_card,
            } => {
                if token.is_empty() {
                    return Err(invalid_artifact(
                        "public zone move followup token definition id must be non-empty",
                    ));
                }
                validate_positive_u32(
                    *quantity_per_card,
                    "public zone move followup token quantity per card must be positive",
                )
                .map_err(invalid_artifact)
            }
            PublicZoneFollowupAction::LoseLifeEachOpponentPerCard { amount_per_card } => {
                validate_positive_u32(
                    *amount_per_card,
                    "public zone move followup life loss per card must be positive",
                )
                .map_err(invalid_artifact)
            }
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CreatureDamageCohort {
    SameControllerForOne,
    SharesColorWithLifeGain,
}

impl Operation {
    /// Add one card type and one color without replacing existing characteristics.
    pub fn add_artifact_and_color(color: ManaColor) -> Self {
        Self::Sequence { body: vec![
            Self::ModifyTargetCharacteristics {
                target: 0, until_controller_next_turn: false, derived_base: None,
                persistent: false, base_power: None, base_toughness: None,
                card_types: Some(vec![super::CardType::Artifact]), colors: None, subtypes: None,
                keywords: Vec::new(), retain_types: true, retain_creature_subtypes: false,
                remove_all_abilities: false,
            },
            Self::AddTargetColorUntilEndOfTurn { target: 0, color },
        ] }
    }

    /// The permanent control clause and its paid-X conditional copy use one
    /// exact creature incarnation and one announced target slot.
    pub fn announced_x_creature_control_copy() -> (super::TargetRequirement, Self) {
        use super::instruction_path::EffectCondition;
        use super::object_predicate::TargetPredicateFilter;
        use super::quantity::AmountExpr;
        use np_game_types::object::Zone;

        let target = super::TargetRequirement::Object {
            predicate: super::ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_any: vec![super::CardType::Creature],
                target_predicate: Some(TargetPredicateFilter::ManaValueAtMostAnnouncedX),
                ..Default::default()
            },
        };
        let copy = Self::CreateTokenCopy {
            target: 0,
            amount: AmountExpr::Fixed(1),
            recipient: None,
            tapped: false,
            attacking: false,
            cleanup: None,
            origin: CopySpecOrigin::Target,
            copy_exception: None,
            temporary_keywords: Vec::new(),
            keyword_duration: None,
        };
        let body = Self::Sequence {
            body: vec![
                Self::GainControl { target: 0, duration: Duration::ZoneObject, source_bound: false },
                Self::Conditional {
                    condition: EffectCondition::AnnouncedXAtLeast { minimum: 5 },
                    then_body: vec![copy],
                    else_body: vec![],
                },
            ],
        };
        (target, body)
    }

    pub fn bounded_cast_origin(&self) -> Option<Zone> {
        use super::quantity::BoundAmountRef;
        let Self::BoundedHandCast {
            origin, limit, types_any, exclude_land: true, or_put_land_onto_battlefield: false,
        } = self else { return None; };
        match (origin, limit) {
            (BoundedHandCastOrigin::ControllerCommandCommander, BoundedHandCastLimit::None)
                if types_any.is_empty() => Some(Zone::Command),
            (BoundedHandCastOrigin::ControllerHand, BoundedHandCastLimit::Amount(
                AmountExpr::Captured(BoundAmountRef::AnnouncedX))) if types_any.is_empty() => Some(Zone::Hand),
            (BoundedHandCastOrigin::ControllerHand, BoundedHandCastLimit::Amount(
                AmountExpr::Captured(BoundAmountRef::CommittedEventAmount)))
                if types_any.is_empty() || types_any.as_slice() == [CardType::Instant, CardType::Sorcery] => Some(Zone::Hand),
            _ if self.bounded_hand_cast_limit().is_some() => Some(Zone::Hand),
            _ => None,
        }
    }

    /// Static ceiling, independent of the accepted parent announcement.
    pub fn bounded_hand_cast_limit(&self) -> Option<u32> {
        let Self::BoundedHandCast {
            origin: BoundedHandCastOrigin::ControllerHand,
            limit,
            types_any,
            exclude_land: true,
            or_put_land_onto_battlefield: false,
        } = self else {
            return None;
        };
        if types_any.contains(&CardType::Land) {
            return None;
        }
        match limit {
            BoundedHandCastLimit::None => Some(u32::MAX),
            BoundedHandCastLimit::Amount(AmountExpr::Fixed(value)) => u32::try_from(*value).ok(),
            _ => None,
        }
    }

    pub fn paid_creature_power_reflexive(&self) -> Option<&Operation> {
        let Self::OfferOptionalPayment { payer: RecipientRef::Controller, mandatory: false,
            cost: OptionalPaymentCost::Sacrifice { predicate, amount: 1 }, then_body, else_body } = self
        else { return None };
        let expected = ObjectPredicate {
            zones: vec![Zone::Battlefield], types_any: vec![CardType::Creature],
            controller: ControllerRelation::ContextController, exclude_source: true,
            known_to_actor: Some(true), ..Default::default()
        };
        if *predicate != expected || !else_body.is_empty() { return None; }
        let [child @ Self::ReflexiveTrigger {
            controller: RecipientRef::Controller, target_schema_present: true, target_groups,
            body, paid_x_binding: false, ..
        }] = then_body.as_slice() else { return None };
        (target_groups.is_empty() && matches!(body.as_slice(), [Self::DamageAmount {
            target: 0, amount: AmountExpr::Captured(BoundAmountRef::ReflexiveSacrificedCreaturePower { .. }),
        }])).then_some(child)
    }

    pub fn source_sacrifice_search(&self) -> Option<Operation> {
        use super::library::LibraryInstruction;
        use super::private_selection::{LibraryCardFilter, LibrarySearchDestination, LibrarySelection};
        let Self::SacrificeSourceForLandSearch { subtypes } = self else {
            return None;
        };
        Some(Self::ReflexiveTrigger {
            controller: RecipientRef::Controller,
            targets: Vec::new(),
            target_groups: Vec::new(),
            target_schema_present: false,
            paid_x_binding: false,
            mechanic_ids: Vec::new(),
            body: vec![
                Self::Library { instruction: LibraryInstruction::Selection {
                    selection: LibrarySelection::SearchLibrary {
                        filter: LibraryCardFilter {
                            types_all: vec![CardType::Land],
                            subtypes_any: subtypes.clone(),
                            supertypes_all: vec!["basic".into()],
                            ..Default::default()
                        },
                        max_count: 1,
                        max_count_expr: None,
                        destination: LibrarySearchDestination::BattlefieldTapped,
                        reveal: false,
                        ordered: false,
                        exile_free_cast_this_turn: false,
                    },
                }},
                Self::GainLife { amount: 1 },
            ],
        })
    }

    pub fn controlled_tap_targets_match(
        optional: bool,
        targets: &[TargetRequirement],
        groups: &[TargetGroup],
    ) -> bool {
        use super::action_targets::{TargetCount, TargetGroupId};
        if optional {
            let [group] = groups else { return false };
            return targets.is_empty()
                && matches!(group.count, TargetCount::UpTo(1) | TargetCount::Range {
                    minimum: 0, maximum: 1,
                })
                && group == &TargetGroup::new(
                    TargetGroupId(0), TargetRequirement::Creature, group.count,
                );
        }
        let [TargetRequirement::Object { predicate }] = targets else { return false };
        groups.is_empty()
            && (predicate.colors_any.is_empty()
                || (predicate.colors_any.len() == 2
                    && predicate.colors_any.contains(&ManaColor::Red)
                    && predicate.colors_any.contains(&ManaColor::Green)))
            && *predicate == (ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller: super::ControllerRelation::Opponent,
                types_any: vec![CardType::Creature],
                colors_any: predicate.colors_any.clone(),
                ..ObjectPredicate::default()
            })
    }

    pub fn triggered_equipment_groups(to_source: bool, self_entry: bool) -> Vec<TargetGroup> {
        use super::action_targets::{TargetCount, TargetGroupId};
        use super::ControllerRelation;
        let controlled = |types: Vec<CardType>, subtypes: Vec<String>| TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
                types_any: types, subtypes_any: subtypes, ..ObjectPredicate::default()
            },
        };
        let mut groups = vec![TargetGroup::new(
            TargetGroupId(0), controlled(vec![], vec!["equipment".into()]),
            if self_entry { TargetCount::Fixed(1) } else { TargetCount::UpTo(1) },
        )];
        if !to_source {
            groups.push(if self_entry {
                TargetGroup::new(TargetGroupId(1), controlled(vec![CardType::Creature], vec![]), TargetCount::UpTo(1))
            } else {
                TargetGroup::new(TargetGroupId(1), controlled(vec![], vec!["rebel".into()]), TargetCount::Fixed(1))
            });
        }
        groups
    }

    pub fn optional_entry_equipment_groups() -> Vec<TargetGroup> {
        let mut groups = Self::triggered_equipment_groups(false, true);
        groups[1].count = super::action_targets::TargetCount::Fixed(1);
        groups
    }

    pub fn equipment_targets_match(
        targets: &[TargetRequirement],
        controlled: bool,
        to_source: bool,
    ) -> bool {
        Self::attachment_targets_match(targets, controlled, to_source, &["equipment"])
    }

    pub fn controlled_aura_or_equipment_targets_match(targets: &[TargetRequirement]) -> bool {
        Self::attachment_targets_match(targets, true, false, &["aura", "equipment"])
    }

    fn attachment_targets_match(
        targets: &[TargetRequirement],
        controlled: bool,
        to_source: bool,
        subtypes: &[&str],
    ) -> bool {
        use super::ControllerRelation;
        let controller = if controlled {
            ControllerRelation::ContextController
        } else {
            ControllerRelation::Any
        };
        let equipment = TargetRequirement::Object {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                controller,
                subtypes_any: subtypes.iter().map(|subtype| (*subtype).to_owned()).collect(),
                ..ObjectPredicate::default()
            },
        };
        if to_source {
            return controlled && targets == [equipment];
        }
        let recipient = if controlled {
            TargetRequirement::Object {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller,
                    types_any: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                },
            }
        } else {
            TargetRequirement::Creature
        };
        targets == [equipment, recipient]
    }

    pub fn is_cast_entry_graveyard_exchange(body: &[Self]) -> bool {
        matches!(body, [Self::SacrificeOtherBattlefieldCreatures, Self::ReturnGraveyardCreaturesExceptSacrificed])
    }

    pub fn is_upkeep_loss_payment(&self) -> bool {
        matches!(self, Self::OfferOptionalManaPayment {
            payer: RecipientRef::Controller, then_body, else_body, ..
        } if then_body.is_empty() && matches!(else_body.as_slice(), [Self::LoseOnUnpaidUpkeep]))
    }

    pub fn is_spell_controller_damage_choice(&self) -> bool {
        matches!(self, Self::ChooseOption {
            player: RecipientRef::TargetController { slot: 0 }, target: Some(0), options,
        } if matches!(options.as_slice(), [accept, decline]
            if matches!(accept.as_slice(), [Self::DamageTo {
                amount: 1.., recipient: RecipientRef::TargetController { slot: 0 }
            }]) && matches!(decline.as_slice(), [Self::CounterStackTarget {
                target: 0, destination: CounterTargetDestination::Graveyard,
            }])))
    }

    pub fn is_creature_mana_parity_choice(&self) -> bool {
        use super::object_predicate::ManaValueFilter;

        let Self::ChooseOption { player: RecipientRef::Controller, target: None, options } = self
            else { return false };
        let branch = |filter| vec![Self::MovePublicZoneSet {
            selection: PublicZoneSelection::Filtered {
                origin: Zone::Battlefield, destination: Zone::Exile,
                axis: PublicZoneRelationAxis::Controller, scope: PublicZoneSeatScope::Any,
                exclude_source: false, battlefield_controller: None, battlefield_tapped: false,
                predicate: ObjectPredicate { zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature], mana_value: Some(filter), ..Default::default() },
            },
        }];
        options.as_slice() == [branch(ManaValueFilter::Odd), branch(ManaValueFilter::Even)]
    }

    pub fn announced_x_color_damage_choice() -> Self {
        use super::quantity::BoundAmountRef;
        use super::recipient::DamageBatch;

        let options = [ManaColor::White, ManaColor::Blue, ManaColor::Black, ManaColor::Red, ManaColor::Green]
            .into_iter()
            .map(|color| vec![Self::DamageBatch { batch: DamageBatch {
                amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                recipients: vec![RecipientRef::Battlefield { predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    types_all: vec![CardType::Creature],
                    colors_any: vec![color],
                    ..Default::default()
                }}],
            }}])
            .collect();
        Self::ChooseOption { player: RecipientRef::Controller, target: None, options }
    }

    pub fn is_announced_x_color_damage_choice(&self) -> bool {
        matches!(self, Self::ChooseOption { player: RecipientRef::Controller, target: None, .. })
            && *self == Self::announced_x_color_damage_choice()
    }

    pub fn is_target_color_choice(&self) -> bool {
        let Self::ChooseOption { player: RecipientRef::Controller, target: Some(0), options } = self else {
            return false;
        };
        options.len() == 5
            && options.iter().zip([ManaColor::White,ManaColor::Blue,ManaColor::Black,ManaColor::Red,ManaColor::Green])
                .all(|(body,color)| matches!(body.as_slice(), [Self::ModifyTargetCharacteristics {
                    target:0, until_controller_next_turn:false, derived_base:None, persistent:true,
                    base_power:None, base_toughness:None, card_types:None, colors:Some(colors),
                    subtypes:None, keywords, retain_types:false, retain_creature_subtypes:false, remove_all_abilities:false,
                }] if colors.as_slice() == [color] && keywords.is_empty()))
    }

    pub fn is_counter_library_choice(&self) -> bool {
        matches!(self, Self::ChooseOption {
            player: RecipientRef::Controller, target: Some(0), options,
        } if matches!(options.as_slice(), [top, bottom]
            if matches!(top.as_slice(), [Self::CounterStackTarget {
                target: 0, destination: CounterTargetDestination::OwnerLibraryTop
            }]) && matches!(bottom.as_slice(), [Self::CounterStackTarget {
                target: 0, destination: CounterTargetDestination::OwnerLibraryBottom
            }])))
    }

    pub fn is_retarget_payment(&self) -> bool {
        matches!(self, Self::OfferOptionalManaPayment {
            payer: RecipientRef::TargetController { slot: 0 }, price, then_body, else_body,
        } if price.generic == 2 && price.colored == [0; 6] && then_body.is_empty()
            && matches!(else_body.as_slice(), [Self::ChangeSingleSpellTarget]))
    }

    pub fn attached_player_attack_untap_body() -> [Self; 2] {
        use crate::artifacts::object_predicate::ControllerSeatBinding;
        let untap = |controller, controller_seat| Self::SetPublicTapState {
            predicate: ObjectPredicate {
                zones: vec![Zone::Battlefield],
                types_none: vec![CardType::Land],
                controller,
                controller_seat,
                ..Default::default()
            },
            tapped: false,
            exclude_source: false,
            target_player: None,
        };
        [
            untap(ControllerRelation::ContextController, None),
            untap(ControllerRelation::Any, Some(ControllerSeatBinding::ContextPlayer)),
        ]
    }

    pub fn combat_hit_land_tap_body() -> [Self;2] {
        use super::object_predicate::{ControllerRelation,ControllerSeatBinding};
        let lands=ObjectPredicate { zones:vec![Zone::Battlefield],types_all:vec![CardType::Land],..Default::default() };
        [
            Self::SetPublicTapState {
                predicate:ObjectPredicate { controller_seat:Some(ControllerSeatBinding::ContextPlayer),..lands.clone() },
                tapped:true,exclude_source:false,target_player:None,
            },
            Self::SetPublicTapState {
                predicate:ObjectPredicate { controller:ControllerRelation::ContextController,..lands },
                tapped:false,exclude_source:false,target_player:None,
            },
        ]
    }

    pub fn target_slot(&self) -> Option<usize> {
        match self {
            Self::DrawByPublicCount { quantity } if quantity.uses_player_target() => Some(0),
            Self::OfferSeatDraw { offer } if offer.seats == DrawOfferSeats::TargetOpponent => Some(0),
            Self::OptionalWholeHandRedraw {
                plan: OptionalHandRedrawPlan::ControllerForTargetDamage { target },
            } => Some(usize::from(*target)),
            Self::AnnouncedXCreatureCohortDamage { .. } | Self::DoubleTargetPowerAnnouncedX => Some(0),
            Self::ReanimateWithSubtypeEntryCounter { .. } | Self::GiveOtherControlledPermanents
            | Self::ExileOwnGraveyardPermanentForPlay => Some(0),
            Self::DrawFromResult { result: DrawResultSource::RevealedOpponentHand { .. } } => Some(0),
            Self::AttachSourceAura | Self::TapTargetForManaValue
            | Self::ApplyCreatureModifierPlan { .. } | Self::DrawTargetOpponentHandSurplus
            | Self::ManifestForTargetController { .. }
            | Self::GrantTemporaryBounceActivation { .. } => Some(0),
            Self::DestroyCreatureIf { target, .. } => Some(usize::from(*target)),
            Self::ReanimateThenGainToughness => Some(0),
            Self::GoadCreatures { scope } => (*scope == GoadCreatureScope::TargetPlayer).then_some(0),
            Self::AdjustTargetTimeCountersWithX { .. } => Some(0),
            Self::EntrantPower { effect: EntrantPowerEffect::OpponentLosesStatDifference }
            | Self::AdjustTargetCounterKinds | Self::AdjustOneTargetCounter { .. } => Some(0),
            Self::ReanimateAttacking | Self::ExileSourceWithAttacker
            | Self::ExileTargetUpToRevealedPower
            | Self::PhaseOutTargetWhileSourceControlled => Some(0),
            Self::DamageBatch { batch } if batch.binds_announced_controller() => Some(0),
            Self::DestroyAttachedSet { scope } =>
                (*scope != AttachedDestructionScope::CreaturesAndAttached).then_some(0),
            Self::UnpreventableDamage { target, .. }
            | Self::Damage { target, .. }
            | Self::CreateAttachedArmorToken { target, .. }
            | Self::CreateAttachedRoleToken { target, .. }
            | Self::ReflexiveOwnDeathPowerDamage { target }
            | Self::DamageFromOccurrence { target, .. }
            | Self::DamageFromBlockedAttacker { target }
            | Self::TargetedDamageWithLifeGain { target, .. }
            | Self::TargetedDamageWithExcessPowerAndTrample { target, .. }
            | Self::TargetedDamageWithExcessLifeGain { target, .. }
            | Self::DamagePlayerAndCreatures { target, .. }
            | Self::TargetedDamageWithExcessTreasure { target, .. }
            | Self::TargetPowerToOtherCreaturesAndOpponents { target }
            | Self::FightWithEnchantedCreature { target: Some(target) }
            | Self::DamageAmount { target, .. }
            | Self::DrawForAmount { target, .. }
            | Self::ReturnToHand { target }
            | Self::ReturnElfCardAndGainPowerLife { target }
            | Self::ExileCreatureAndLoseToughnessLifeWithoutHuman { target }
            | Self::PutExiledCardInOwnerGraveyard { target }
            | Self::Destroy { target }
            | Self::Exile { target }
            | Self::ShuffleTargetIntoOwnerLibrary { target }
            | Self::Reanimate { target, .. }
            | Self::ReanimateWithForm { target, .. }
            | Self::TapTarget { target }
            | Self::TapTargetWhileSourceRemainsTapped { target }
            | Self::UntapTarget { target }
            | Self::CounterUnlessPaid { target, .. }
            | Self::CounterUnlessPaidAmount { target, .. }
            | Self::GrantZoneObjectKeyword { target, .. }
            | Self::ProhibitRegenerationThisTurn { target }
            | Self::Regenerate { target }
            | Self::ModifyCreatureUntilControllerNextTurn { target, .. }
            | Self::ModifyTargetThroughNextTurn { target: Some(target), .. }
            | Self::GrantDeclarationRestriction { target, .. }
            | Self::AddCounters { target, .. }
            | Self::AddCountersAndCreatureSubtype { target, .. }
            | Self::AddCountersAmount { target, .. }
            | Self::AddDoublePlusCountersAndGainLife { target }
            | Self::CounterSpellIfColor { target, .. }
            | Self::CounterSpellIf { target, .. }
            | Self::CounterStackTarget { target, .. }
            | Self::AttachSource { target }
            | Self::ControlledAttachmentSet { target }
            | Self::ModifyTarget { target, .. }
            | Self::SetTargetBasicLandType { target, .. }
            | Self::ModifyCreatureWhileSourceTapped { target, .. }
            | Self::SetTargetZoneColor { target, .. }
            | Self::AddTargetColorUntilEndOfTurn { target, .. }
            | Self::ModifyTargetDynamic { target, .. }
            | Self::ModifyTargetSubtypes { target, .. }
            | Self::ModifyTargetCharacteristics { target, .. }
            | Self::InspectHandAndAct {
                target: HandInspectionTarget::TargetSlot { slot: target },
                ..
            }
            | Self::InspectTargetLibrary { target, .. }
            | Self::MoveToOwnerLibrary { target, .. }
            | Self::ProhibitNextUntap { target, .. }
            | Self::PlaceCountersOnTargetPlayerSet { target, .. }
            | Self::CounterStackFollowup { target, .. }
            | Self::GainControl { target, .. }
            | Self::GiveControl {
                target: ControlTarget::Target { slot: target },
                ..
            }
            | Self::ChooseControlRecipient { target: ControlTarget::Target { slot: target } }
            | Self::PhaseOutPermanent { target }
            | Self::Goad { target, .. }
            | Self::Detain { target }
            | Self::Suspect { target }
            | Self::PrepareTarget { target }
            | Self::PlaceSourceDepartureCounters { target, .. }
            | Self::OfferModularCounterTransfer { target }
            | Self::AttachTargetToEntry { target }
            | Self::AttachEntryToTarget { target }
            | Self::DamageWithDeathExile { target, .. }
            | Self::Haunt { target }
            | Self::ExileDeathArrivalsThenReturnTargetToHand { target }
            | Self::Earthbend { target, .. }
            | Self::ShuffleTargetIntoLibraryThenOwnerDiscovers { target } => {
                Some(usize::from(*target))
            }
            Self::ModifyTargetBoundSelection { selector, .. } => match selector {
                TargetBoundSelection::SameNameAsTarget { target, .. }
                | TargetBoundSelection::ControlledByTargetPlayer { target, .. } => {
                    Some(usize::from(*target))
                }
            },
            Self::CounterAbilityAndDestroySource => Some(0),
            Self::SearchTargetNamedLibrary { slot, .. } => Some(usize::from(*slot)),
            Self::OfferManaForOpponentsIslands => Some(0),
            Self::CommittedSacrifice { spec } => spec.followup.damage_target_slot(),
            Self::RevealColoredHandThenEffect { followup, .. } => match followup {
                ColoredHandFollowup::ModifyTargetStatsUntilEndOfTurn { target, .. }
                | ColoredHandFollowup::DealDamage { target, .. }
                | ColoredHandFollowup::CounterUnlessPay { target, .. } => {
                    Some(usize::from(*target))
                }
                ColoredHandFollowup::GainLife { .. }
                | ColoredHandFollowup::MatchingManaValueTreasures { .. }
                | ColoredHandFollowup::BeholdSubtypeTreasure { .. } => None,
            },
            Self::ChangeSingleSpellTarget | Self::ChangeSingleStackTarget | Self::ChooseNewStackTargets
            | Self::RedirectStackTargetToSource { .. }
            | Self::LoseLifeForTargetSpellManaValue => Some(0),
            Self::CopyStackItem {
                source: StackCopySource::Target { slot },
                ..
            } => Some(usize::from(*slot)),
            Self::CastTargetedGraveyardSpell {
                source: GraveyardSpellSource::Target { slot },
                ..
            } => Some(usize::from(*slot)),
            Self::GrantCastPermission {
                grant: CastPermissionGrant::ProhibitTargetPlayerSpellsThisTurn { .. },
            } => Some(0),
            Self::GrantCastPermission {
                grant: CastPermissionGrant::OwnedGraveyardCard { target, .. }
                    | CastPermissionGrant::GrantOwnGraveyardFlashback { target: Some(target) },
            } => Some(usize::from(*target)),
            Self::Connive { card, player, .. } => match (card, player) {
                (ConniveCardRef::Target { slot }, _)
                | (_, ConnivePlayerRef::TargetCurrentController { slot }) => {
                    Some(usize::from(*slot))
                }
                (ConniveCardRef::Source | ConniveCardRef::EquippedCombatDealer, ConnivePlayerRef::SourceConniveController) => None,
            },
            Self::CreateTokenCopy { target, origin, .. } => match origin {
                CopySpecOrigin::Source
                | CopySpecOrigin::EventObject
                | CopySpecOrigin::SourceAttachment => None,
                CopySpecOrigin::Target | CopySpecOrigin::GraveyardTarget => {
                    Some(usize::from(*target))
                }
            },
            | Self::ReturnToHandTargets { targets }
            | Self::ReanimateTargets { targets, .. }
            | Self::ExileTargets { targets }
            | Self::AddCountersToTargets { targets, .. }
            | Self::ModifyTargets { targets, .. } => targets.first().copied().map(usize::from),
            Self::ReanimateWithFollowup { target, .. }
            | Self::ReanimateTargetToOwner { target } => Some(usize::from(*target)),
            Self::ReanimateOwnCreatureWithRider { .. } => Some(0),
            Self::ChooseAttackingTokenDestinations {
                source: AttackingTokenSource::CopyOf { target, .. },
                ..
            } => Some(usize::from(*target)),
            Self::LinkedExileSetup {
                subject: LinkedExileSubject::SameNameNonlands { .. }
                    | LinkedExileSubject::DelayedBlinkSet { selection:
                        LinkedBlinkSubject::PlayerNonlands | LinkedBlinkSubject::ControlledPermanent
                            | LinkedBlinkSubject::AnnouncedNontokenCreature },
                ..
            } => Some(0),
            Self::LinkedExileSetup {
                subject: LinkedExileSubject::Targets { slots },
                ..
            } => slots.first().copied().map(usize::from),
            Self::TapTargetPlayerLandsAndEmptyMana { target } => Some(usize::from(*target)),
            Self::SetPublicTapState { target_player, .. }
            | Self::TapPublicSetAndProhibitUntap { target_player, .. } => target_player.map(usize::from),
            Self::ProhibitUntapSnapshot { scope } =>
                (*scope != UntapSnapshotScope::AttackingCreatures).then_some(0),
            Self::ScheduleExtraCombat { plan } if plan.untap == ExtraCombatUntapScope::TargetCreature => Some(0),
            Self::PreventCombatDamageFromTargetPlayersCreatures => Some(0),
            Self::CreateDamagePreventionShield { subject, scope, .. } => match subject {
                DamagePreventionSubject::Target { slot } | DamagePreventionSubject::TargetAndCreaturesSharingColor { slot } =>
                    Some(usize::from(*slot)),
                _ => scope
                    .as_ref()
                    .and_then(super::prevention_scope::DamagePreventionScope::target_slot),
            },
            Self::CreateDamageRedirection {
                scope, destination, ..
            } => match (scope, destination) {
                (
                    DamageRedirectionScope::Subject {
                        subject: DamagePreventionSubject::Target { slot },
                    },
                    _,
                ) => Some(usize::from(*slot)),
                (_, DamageRedirectionDestination::Target { slot }) => Some(usize::from(*slot)),
                _ => None,
            },
            Self::MovePublicZoneSet { selection }
            | Self::MovePublicZoneSetWithFollowup { selection, .. } => match selection {
                PublicZoneSelection::Filtered {
                    scope,
                    battlefield_controller,
                    ..
                } => match scope {
                    PublicZoneSeatScope::TargetPlayer { slot }
                    | PublicZoneSeatScope::TargetOwner { slot } => Some(usize::from(*slot)),
                    _ => battlefield_controller
                        .as_ref()
                        .and_then(RecipientRef::announced_slot),
                },
                PublicZoneSelection::SameName { target, .. } => Some(usize::from(*target)),
                PublicZoneSelection::BattlefieldCreaturesToHand
                | PublicZoneSelection::BattlefieldCreaturePowerAgainstHandSize { .. }
                | PublicZoneSelection::OpponentCreaturesByIslandCountToHand
                | PublicZoneSelection::OwnGraveyardCreaturesAndPlaneswalkersByAnnouncedX
                | PublicZoneSelection::CurrentTurnGraveyard { .. }
                | PublicZoneSelection::OpponentsGraveyardsToExile
                | PublicZoneSelection::AnnouncedPlayerGraveyardsToExile
                | PublicZoneSelection::ExileAllHandsAndGraveyards { .. } => None,
            },
            Self::Transform { target, .. } => target.map(usize::from),
            Self::Library {
                instruction: super::library::LibraryInstruction::ShuffleTargetPlayer,
            } => Some(0),
            Self::Library {
                instruction: super::library::LibraryInstruction::PlayOpponentTopThisTurn,
            } => Some(0),
            Self::Library {
                instruction: instruction @ super::library::LibraryInstruction::SearchAndPartition { .. },
            } => instruction.clone().target_slot(),
            Self::Library {
                instruction: super::library::LibraryInstruction::Explore { target },
            } => target.map(usize::from),
            Self::Library {
                instruction:
                    super::library::LibraryInstruction::Mill { player, .. }
                    | super::library::LibraryInstruction::MillAndFollowup { player, .. }
                    | super::library::LibraryInstruction::MillAmount { player, .. }
                    | super::library::LibraryInstruction::MillAmountAndFollowup { player, .. }
                    | super::library::LibraryInstruction::ExileTop { player, .. },
            } => player.target_slot(),
            Self::Library {
                instruction:
                    super::library::LibraryInstruction::Selection {
                        selection:
                            super::private_selection::LibrarySelection::SearchTargetedLibrary {
                                library_player_slot,
                                name_target_slot,
                                ..
                            },
                    },
            } => library_player_slot
                .or(*name_target_slot)
                .map(usize::from),
            Self::ChooseCardsApnap { selection } => selection.players.announced_slot(),
            Self::OfferOptionalManaPayment { payer, .. }
            | Self::OfferOptionalPayment { payer, .. } => payer.announced_slot(),
            Self::ReturnSpellToHand { .. } | Self::ReturnOpponentSpellOrNonlandToHand
                | Self::MoveSpellOrPermanent { .. } | Self::DiscardRandomAmount { .. } => Some(0),
            Self::DiscardHands { players, .. }
            | Self::DiscardHandsThenDraw { players, .. }
            | Self::RecycleGraveyardsIntoLibraries { players, .. } => players.announced_slot(),
            Self::ChoosePublicObject { choice: PublicObjectChoice::GreatestPowerExileTargetOpponent
                | PublicObjectChoice::OpponentLoneBlocker } => Some(0),
            Self::ChooseOption { player, target, .. } => {
                target.map(usize::from).or_else(|| player.announced_slot())
            }
            Self::CreateToken { recipient, .. }
            | Self::CreateTokenAmount { recipient, .. }
            | Self::CreateTokenDynamicPT { recipient, .. } => {
                recipient.as_ref().and_then(RecipientRef::announced_slot)
            }
            Self::DestructionBatch { batch }
            | Self::DestroyAllWithFollowup { batch, .. } => batch.recipients.announced_slot(),
            Self::LifeBatch { batch } => match batch.losers {
                RecipientRef::AnnouncedTarget { slot }
                | RecipientRef::TargetController { slot } => Some(usize::from(slot)),
                _ => None,
            },
            Self::GainLifeAmount { recipient, .. }
            | Self::DrawFor { recipient, .. }
            | Self::RevealLibraryTopFor { recipient }
            | Self::ExtraTurn { recipient }
            | Self::SkipNextTurn { recipient }
            | Self::ScheduleTurnSkip { recipient, .. }
            | Self::AcquireMonarch { recipient }
            | Self::PlacePlayerCounters { recipient, .. }
            | Self::PlacePlayerCountersAmount { recipient, .. } => recipient.announced_slot(),
            Self::OptionalControlled { optional } => {
                optional.body.first().and_then(Self::target_slot)
            }
            Self::ModifySelectionCharacteristics { target_player, .. } => target_player.map(usize::from),
            Self::ChooseBasicLandType {
                targets: BasicLandTypeTargetSet::Target0,
                ..
            } => Some(0),
            Self::ChooseCreatureType { effect, .. } => match effect {
                CreatureTypeChoiceEffect::SetSubtypes {
                    targets: CreatureTypeTargetSet::Target0,
                } => Some(0),
                CreatureTypeChoiceEffect::Result {
                    target_player: Some(player),
                    ..
                } => player.announced_slot(),
                _ => None,
            },
            Self::CreateEmblem(spec) => spec.recipient.announced_slot(),
            Self::SetCreatureSubtypeSet { recipients, .. } => match recipients {
                SubtypeSetRecipients::OneCreature | SubtypeSetRecipients::TargetPlayersCreatures => Some(0),
                SubtypeSetRecipients::UpToTwoCreatures => None,
            },
            Self::CreaturePowerDamageBy {
                source, recipient, ..
            } => source.target_slot().or_else(|| recipient.target_slot()),
            Self::ChooseDamageSource { outcome, .. } => match outcome {
                ChooseDamageSourceOutcome::Shield {
                    subject: DamagePreventionSubject::Target { slot },
                    ..
                }
                | ChooseDamageSourceOutcome::Redirection {
                    subject: DamagePreventionSubject::Target { slot },
                    ..
                }
                | ChooseDamageSourceOutcome::Redirection {
                    destination: DamagePreventionSubject::Target { slot },
                    ..
                } => Some(usize::from(*slot)),
                _ => None,
            },
            Self::RemoveChosenCounters { target, .. }
            | Self::IncrementTargetCounterKinds { target }
            | Self::RemoveAllTargetCounters { target, .. } => Some(usize::from(*target)),
            Self::RemoveCounters { target, .. } => target.map(usize::from),
            Self::DoubleCountersOnTargets { targets, .. }
            | Self::DestroyTargets { targets, .. } => {
                targets.first().copied().map(usize::from)
            }
            Self::MoveCounters { from, to, .. } => from.or(*to).map(usize::from),
            Self::CopyUntilEndOfTurn { scope, .. } => scope.target_slot(),
            Self::ReflexiveTrigger { controller, .. } => controller.announced_slot(),
            Self::LoseTargetPlayer => Some(0),
            Self::WinGame { recipient }
            | Self::SetLifeTotal { recipient, .. }
            | Self::ExchangeLifeAndSourceCharacteristic { recipient, .. } => {
                recipient.announced_slot()
            }
            Self::ExchangeLifeTotals { first, second } => {
                first.announced_slot().or_else(|| second.announced_slot())
            }
            Self::SwitchPowerToughness { target, .. } => target.map(usize::from),
            Self::MultiplyStats {
                target: MultiplyStatsTarget::Target { slot },
                ..
            } => Some(usize::from(*slot)),
            Self::RequireBlockingThisCombat { blocker, .. } => Some(usize::from(*blocker)),
            Self::BecomeBlocked { target } => Some(usize::from(*target)),
            Self::RemoveFromCombat {
                subject: RemoveFromCombatSubject::Target { slot },
                ..
            } => Some(usize::from(*slot)),
            Self::ChooseGraveyardCardToZone { spec } => match spec.actor {
                GraveyardReturnActor::BoundTarget { slot } => Some(usize::from(slot)),
                GraveyardReturnActor::Controller | GraveyardReturnActor::ChosenOpponent => None,
            },
            _ => None,
        }
    }

    pub fn token_definition(&self) -> Option<&CardId> {
        match self {
            Self::OfferSeatDraw { offer } => offer.token(),
            Self::Library { instruction: super::library::LibraryInstruction::Parley { reward } } =>
                reward.token(),
            Self::Library { instruction: super::library::LibraryInstruction::RevealedLegendaryWindowWithGraveyardTreasure {
                treasure_token, ..
            }} => Some(treasure_token),
            Self::CommittedSacrifice { spec: super::private_selection::CommittedSacrificeSpec {
                followup: super::private_selection::SacrificeFollowup::TokenPerSacrifice { token }, ..
            }}
            | Self::Library { instruction: super::library::LibraryInstruction::MillAndFollowup {
                followup: super::library::MillFollowup::TokenPerMilledCreature { token }, ..
            }} => Some(token),
            Self::ChooseCreatureType { effect:CreatureTypeChoiceEffect::TreasureForControlledCreatures { token }, .. }
            | Self::SelectFromHand { instruction: HandSelection::RecruitDiscard { token } }
            | Self::CreateToken { token, .. }
            | Self::InvestigateSequential { clue_token: token, .. }
            | Self::ExileGraveyardGroupForClue { token }
            | Self::CreateAttackingOpponentToken { token }
            | Self::CreateDeclaredAttackerToken { token, .. }
            | Self::CreateTokensForPlayerTotals { token, .. }
            | Self::CreateTokenBySourceCounterThreshold { token, .. }
            | Self::CreateTokenIfCastSpellAllColors { token }
            | Self::CreateTokensForDepartureCounters { token }
            | Self::CreatePromisedToken { token }
            | Self::DestroyForControllerTokens { token, .. }
            | Self::RevealColoredHandThenEffect {
                followup:
                    ColoredHandFollowup::MatchingManaValueTreasures {
                        treasure_token: token,
                        ..
                    }
                    | ColoredHandFollowup::BeholdSubtypeTreasure {
                        treasure_token: token,
                        ..
                    },
                ..
            }
            | Self::CreateTokenAmount { token, .. }
            | Self::CreateTokensFromD20 { token, .. }
            | Self::CreateFoodByPaidToughness { token, .. }
            | Self::CreateTokenDynamicPT { token, .. }
            | Self::CreateTokenWithTemporaryHaste { token, .. }
            | Self::CreateTokenAttackThisCombat { token }
            | Self::CreateAttachedArmorToken { token, .. }
            | Self::CreateAttachedRoleToken { token, .. }
            | Self::CreateRoleOnSource { token }
            | Self::CreateTokenThenAttachSource { token }
            | Self::TargetedDamageWithExcessTreasure { token, .. }
            | Self::CreateTreasureForDamagedPlayersArtifacts { token }
            | Self::CreateTokenFightOpponents { token }
            | Self::ChooseAttackingTokenDestinations {
                source: AttackingTokenSource::Fixed { token },
                ..
            }
            | Self::SacrificeSourceForTokens { token, .. }
            | Self::DestroyAllWithFollowup {
                followup: DestroyAllFollowup::CreateTokenPerDestroyed { token, .. },
                ..
            }
            | Self::MovePublicZoneSetWithFollowup {
                followup:
                    PublicZoneFollowup {
                        action: PublicZoneFollowupAction::CreateTokenPerCard { token, .. },
                        ..
                    },
                ..
            } => Some(token),
            Self::Discover { tapped_treasure_difference, .. } => tapped_treasure_difference.as_ref(),
            Self::ReanimateWithFollowup { followup, .. } => {
                followup.subtype_bonus_tokens.as_ref().map(|bonus| &bonus.token)
            }
            Self::ReanimateControllerGraveyardTop { followup, .. } => {
                followup.as_deref()
                    .and_then(|followup| followup.subtype_bonus_tokens.as_ref())
                    .map(|bonus| &bonus.token)
            }
            Self::CreateTokenThenCounters { token, .. } => Some(&token.id),
            Self::CreateDamagePreventionShield {
                aftermath: Some(ShieldAftermath::CreateTokens { token, .. }),
                ..
            } => Some(token),
            _ => None,
        }
    }

    pub fn uses_source_power_damage(&self) -> bool {
        matches!(self, Self::CreaturePowerDamageBy {
            source: PowerDamageParticipantRef::Source,
            recipient: PowerDamageParticipantRef::Target { slot: 0 },
            mode: CreatureDamageMode::OneSided,
        })
    }

    pub fn uses_damage_source(&self) -> bool {
        if matches!(self, Self::OfferSeatDraw { offer: DrawOffer { result: DrawOfferResult::DrawThenGainLife, .. } }
            | Self::DrawByPublicCount { quantity:
            PublicDrawCount::TargetGraveyardCreaturesThenControllerLifeLoss
            | PublicDrawCount::ControllerArtifactsThenTargetLifeLoss
            | PublicDrawCount::TargetHalfLibraryThenHalfLife
            | PublicDrawCount::DepartingCreatureToken | PublicDrawCount::ControllerToughnessThresholds,
        }) || self.uses_source_power_damage() {
            return true;
        }
        match self {
            Self::OptionalWholeHandRedraw {
                plan: OptionalHandRedrawPlan::Table { damage_to_discarding_opponents: Some(_), .. },
            }
            | Self::UnpreventableDamage { .. }
            | Self::Damage { .. }
            | Self::DamageAmount { .. }
            | Self::DamageTo { .. }
            | Self::DamageFromOccurrence { .. }
            | Self::DamageOpponentsByArrivalCount
            | Self::RepeatCombatDamageToOtherOpponents
            | Self::AttackerDamageEachOpponent { .. }
            | Self::TappedCreatureDamageEachOpponent { .. }
            | Self::DamageBlockCounterpart { .. }
            | Self::DamageEntryObject { .. }
            | Self::DamageEntrantWithDinosaurPower
            | Self::DamageCombatParticipant { .. }
            | Self::DamageSourceAttachment { .. }
            | Self::DamageSourceAttachmentController { .. }
            | Self::DamageToCommittedTarget { .. }
            | Self::DamageToDamagedCreatureController { .. }
            | Self::TargetedDamageWithLifeGain { .. }
            | Self::TargetedDamageWithExcessLifeGain { .. }
            | Self::TargetedDamageWithExcessPowerAndTrample { .. }
            | Self::DamagePlayerAndCreatures { .. }
            | Self::AnnouncedXCreatureCohortDamage { .. }
            | Self::TargetedDamageWithExcessTreasure { .. }
            | Self::DamageEachPlayerHalfLife
            | Self::DamageByPlayerCount { .. }
            | Self::DamageToAmount { .. }
            | Self::DamageBatch { .. }
            | Self::DamageBatchWithFollowup { .. }
            | Self::CollectiveSourceDamage { .. }
            | Self::DamageWithDeathExile { .. } => true,
            Self::CounterUnlessPaidAmount { result: Some(result), .. } =>
                result.effect().is_some_and(Self::uses_damage_source),
            Self::OptionalControlled { optional } => {
                optional.body.iter().any(Self::uses_damage_source)
            }
            Self::OfferOptionalManaPayment {
                then_body,
                else_body,
                ..
            }
            | Self::OfferOptionalPayment {
                then_body,
                else_body,
                ..
            } => then_body
                .iter()
                .chain(else_body)
                .any(Self::uses_damage_source),
            Self::Sequence { body }
            | Self::CounterStackFollowup { body, .. }
            | Self::ReflexiveTrigger { body, .. } => body.iter().any(Self::uses_damage_source),
            Self::ChooseOption { options, .. } => {
                options.iter().flatten().any(Self::uses_damage_source)
            }
            Self::Conditional {
                then_body,
                else_body,
                ..
            } => then_body
                .iter()
                .chain(else_body)
                .any(Self::uses_damage_source),
            _ => false,
        }
    }

    pub fn is_gate_count_land_animation(&self) -> bool {
        use super::object_predicate::ControllerRelation;
        use super::quantity::{AmountArithmetic, ObjectRead, QueryDomain, QueryReduction};
        matches!(self, Self::ModifyTargetCharacteristics {
            target: 0, until_controller_next_turn: false, persistent: false,
            retain_types: true, retain_creature_subtypes: true, remove_all_abilities: false,
            base_power: None, base_toughness: None, colors: None,
            card_types: Some(types), subtypes: Some(subtypes), keywords,
            derived_base: Some(AmountExpr::Adjusted { expr, arithmetic }),
        } if types == &[CardType::Creature] && subtypes == &["citizen"] && keywords == &[Keyword::Haste]
            && *arithmetic == (AmountArithmetic { multiplier: 2, ..Default::default() })
            && matches!(expr.as_ref(), AmountExpr::PublicQuery { quantity, read: ObjectRead::Current }
                if quantity.domain == QueryDomain::Battlefield && quantity.reduction == QueryReduction::Count
                    && quantity.predicate == (ObjectPredicate {
                        zones: vec![Zone::Battlefield], controller: ControllerRelation::ContextController,
                        subtypes_all: vec!["gate".into()], ..Default::default()
                    })))
    }

    pub fn amount_operands(&self) -> impl Iterator<Item = &AmountExpr> {
        if let Self::CreateTokenDynamicPT {
            amount,
            power_expr,
            toughness_expr,
            ..
        } = self
        {
            return [Some(amount), power_expr.as_ref(), toughness_expr.as_ref()]
                .into_iter()
                .flatten();
        }
        let (first, second) = match self {
            Self::DiscardRandomAmount { amount }
            | Self::CounterUnlessPaidAmount { amount, .. }
            | Self::DamageFromOccurrence { amount, .. }
            | Self::DamageToDamagedCreatureController { amount, .. }
            | Self::TargetedDamageWithLifeGain { amount, .. }
            | Self::TargetedDamageWithExcessLifeGain { amount, .. }
            | Self::TargetedDamageWithExcessTreasure { amount, .. }
            | Self::DamageAmount { amount, .. }
            | Self::DamageToAmount { amount, .. }
            | Self::ManifestTopWithCounters { amount }
            | Self::DrawAmount { amount }
            | Self::ChooseManaAmount { amount, .. }
            | Self::DrawForAmount { amount, .. }
            | Self::DrawEachPlayerAmount { amount }
            | Self::Discover { amount, .. }
            | Self::CreateTokenAmount { amount, .. }
            | Self::CreateFoodByPaidToughness { amount, .. }
            | Self::CreateTokenCopy { amount, .. }
            | Self::GainLifeAmount { amount, .. }
            | Self::ModifySelectionDynamic { amount, .. }
            | Self::CreateDamagePreventionShield {
                mode: DamagePreventionMode::Amount { amount },
                ..
            }
            | Self::AddMana { amount, .. }
            | Self::AddCountersAmount { amount, .. }
            | Self::AddSourceCountersAmount { amount, .. }
            | Self::PlacePlayerCountersAmount { amount, .. }
            | Self::PlaceCountersOnSetAmount { amount, .. }
            | Self::Amass { amount, .. }
            | Self::InvestigateSequential {
                count: InvestigateCount::Amount { expr: amount },
                ..
            }
            | Self::Endure { amount }
            | Self::ChooseAttackingTokenDestinations { amount, .. }
            | Self::Incubate { amount, .. }
            | Self::Earthbend { amount, .. }
            | Self::CreateTokenThenCounters { amount, .. }
            | Self::ChooseDamageSource {
                outcome:
                    ChooseDamageSourceOutcome::Shield {
                        mode: DamagePreventionMode::Amount { amount },
                        ..
                    },
                ..
            } => (Some(amount), None),
            Self::AnimateAnnouncedLand { base, .. } => (Some(base), None),
            Self::SetControlledCreatureBaseToX { amount, .. } => (Some(amount), None),
            // Include the X binding so ordinary spell-price admission also validates it.
            Self::ModifyTargetCharacteristics { derived_base: Some(amount), .. } => {
                let binding = match amount {
                    AmountExpr::Adjusted { expr, .. } => Some(expr.as_ref()),
                    _ => None,
                };
                (Some(amount), binding)
            }
            Self::ModifySelectionAsymmetric {
                power, toughness, ..
            }
            | Self::ModifyTargetDynamic {
                power, toughness, ..
            }
            | Self::ModifySourceDynamic {
                power, toughness, ..
            }
            | Self::ModifyBoundAttackerDynamic {
                power, toughness, ..
            } => (Some(power), Some(toughness)),
            Self::AllocatedDamage { allocation }
                if !matches!(allocation, AllocatedDamage::MultiKickerEach { .. }) =>
            {
                (allocation.amount_operand(), None)
            }
            Self::Library {
                instruction: super::library::LibraryInstruction::ExileAmountAndPermit { amount }
                    | super::library::LibraryInstruction::ScryAmount { amount }
                    | super::library::LibraryInstruction::SurveilAmount { amount },
            } => (Some(amount), None),
            Self::ChooseTurnMana { amount } => (Some(amount), None),
            Self::ChooseCardsApnap { selection } => (selection.count_expr.as_ref(), None),
            Self::Library {
                instruction: super::library::LibraryInstruction::RevealUntil { stop_count_expr, .. },
            } => (stop_count_expr.as_ref(), None),
            Self::DamageBatch { batch } | Self::DamageBatchWithFollowup { batch, .. } =>
                (Some(&batch.amount), None),
            Self::LifeBatch { batch } => (
                Some(&batch.amount),
                match &batch.gain {
                    CompanionGain::Simultaneous { amount, .. } => Some(amount),
                    _ => None,
                },
            ),
            _ => (None, None),
        };
        [first, second, None].into_iter().flatten()
    }

    pub fn target_controller_slot(&self) -> Option<usize> {
        match self {
            Self::CreateToken {
                recipient: Some(RecipientRef::TargetController { slot }),
                ..
            }
            | Self::CreateTokenAmount {
                recipient: Some(RecipientRef::TargetController { slot }),
                ..
            }
            | Self::CreateTokenDynamicPT {
                recipient: Some(RecipientRef::TargetController { slot }),
                ..
            }
            | Self::CreateTokenCopy {
                recipient: Some(RecipientRef::TargetController { slot }),
                ..
            }
            | Self::ChooseCardsApnap {
                selection:
                    ApnapSelection {
                        players: RecipientRef::TargetController { slot },
                        ..
                    },
            }
            | Self::OfferOptionalManaPayment {
                payer: RecipientRef::TargetController { slot },
                ..
            }
            | Self::OfferOptionalPayment {
                payer: RecipientRef::TargetController { slot },
                ..
            }
            | Self::DiscardHands {
                players: RecipientRef::TargetController { slot },
                ..
            }
            | Self::DiscardHandsThenDraw {
                players: RecipientRef::TargetController { slot },
                ..
            }
            | Self::RecycleGraveyardsIntoLibraries {
                players: RecipientRef::TargetController { slot },
                ..
            }
            | Self::MovePublicZoneSet {
                selection:
                    PublicZoneSelection::Filtered {
                        battlefield_controller: Some(RecipientRef::TargetController { slot }),
                        ..
                    },
            }
            | Self::MovePublicZoneSetWithFollowup {
                selection:
                    PublicZoneSelection::Filtered {
                        battlefield_controller: Some(RecipientRef::TargetController { slot }),
                        ..
                    },
                ..
            }
            | Self::AcquireMonarch {
                recipient: RecipientRef::TargetController { slot },
            }
            | Self::PlacePlayerCounters {
                recipient: RecipientRef::TargetController { slot },
                ..
            }
            | Self::PlacePlayerCountersAmount {
                recipient: RecipientRef::TargetController { slot },
                ..
            }
            | Self::ChooseOption {
                player: RecipientRef::TargetController { slot },
                ..
            }
            | Self::LifeBatch {
                batch:
                    LifeBatch {
                        losers: RecipientRef::TargetController { slot },
                        ..
                    },
            }
            | Self::ChooseCreatureType {
                effect:
                    CreatureTypeChoiceEffect::Result {
                        target_player: Some(RecipientRef::TargetController { slot }),
                        ..
                    },
                ..
            }
            | Self::ReflexiveTrigger {
                controller: RecipientRef::TargetController { slot },
                ..
            }
            | Self::WinGame {
                recipient: RecipientRef::TargetController { slot },
            }
            | Self::SetLifeTotal {
                recipient: RecipientRef::TargetController { slot },
                ..
            }
            | Self::GiveControl {
                recipient: RecipientRef::TargetController { slot },
                ..
            } => Some(usize::from(*slot)),
            _ => None,
        }
    }

    pub fn target_slots(&self) -> Vec<usize> {
        match self {
            Self::TapWhileSourceControlled { .. } => vec![0],
            Self::AttachTargetEquipment { to_source: true } => vec![0],
            Self::AttachTargetEquipment { to_source: false } | Self::AttachTargetAuraOrEquipment => vec![0, 1],
            Self::AttachSourceAura | Self::TapTargetForManaValue => vec![0],
            Self::DestroyCreatureIf { target, .. } => vec![usize::from(*target)],
            Self::ReturnToHandTargets { targets }
            | Self::ReanimateTargets { targets, .. }
            | Self::ExileTargets { targets }
            | Self::AddCountersToTargets { targets, .. }
            | Self::ModifyTargets { targets, .. }
            | Self::DoubleCountersOnTargets { targets, .. }
            | Self::DestroyTargets { targets, .. } => {
                targets.iter().copied().map(usize::from).collect()
            }
            Self::MoveCounters { from, to, .. } => {
                let mut slots = Vec::new();
                if let Some(slot) = from {
                    slots.push(usize::from(*slot));
                }
                if let Some(slot) = to {
                    let idx = usize::from(*slot);
                    if !slots.contains(&idx) {
                        slots.push(idx);
                    }
                }
                slots
            }
            Self::CopyUntilEndOfTurn { scope, .. } => scope.target_slots(),
            Self::ExchangePermanentControl { left, right } => {
                let mut slots = Vec::new();
                for endpoint in [left, right] {
                    if let ExchangePermanentRef::Target { slot } = endpoint {
                        let idx = usize::from(*slot);
                        if !slots.contains(&idx) {
                            slots.push(idx);
                        }
                    }
                }
                slots
            }
            Self::ExchangeLifeTotals { first, second } => {
                let mut slots = Vec::new();
                if let Some(slot) = first.announced_slot() {
                    slots.push(slot);
                }
                if let Some(slot) = second.announced_slot()
                    && !slots.contains(&slot)
                {
                    slots.push(slot);
                }
                slots
            }
            Self::ChooseGraveyardCardToZone { spec } => match spec.actor {
                GraveyardReturnActor::BoundTarget { slot } => vec![usize::from(slot)],
                GraveyardReturnActor::Controller | GraveyardReturnActor::ChosenOpponent => {
                    Vec::new()
                }
            },
            Self::LinkedExileSetup {
                subject: LinkedExileSubject::SameNameNonlands { .. }
                    | LinkedExileSubject::DelayedBlinkSet { selection:
                        LinkedBlinkSubject::PlayerNonlands | LinkedBlinkSubject::ControlledPermanent
                            | LinkedBlinkSubject::AnnouncedNontokenCreature },
                ..
            } => vec![0],
            Self::LinkedExileSetup {
                subject: LinkedExileSubject::Targets { slots },
                ..
            } => slots.iter().copied().map(usize::from).collect(),
            Self::CreaturePowerDamageBy {
                source, recipient, ..
            } => {
                let mut slots = Vec::new();
                if let Some(slot) = source.target_slot() {
                    slots.push(slot);
                }
                if let Some(slot) = recipient.target_slot() {
                    if !slots.contains(&slot) {
                        slots.push(slot);
                    }
                }
                slots
            }
            Self::ChooseDamageSource { outcome, .. } => {
                let mut slots = Vec::new();
                match outcome {
                    ChooseDamageSourceOutcome::ReflectNextToSourceController => {},
                    ChooseDamageSourceOutcome::Shield { subject, .. } => {
                        if let DamagePreventionSubject::Target { slot } = subject {
                            slots.push(usize::from(*slot));
                        }
                    }
                    ChooseDamageSourceOutcome::Redirection {
                        subject,
                        destination,
                        ..
                    } => {
                        if let DamagePreventionSubject::Target { slot } = subject {
                            slots.push(usize::from(*slot));
                        }
                        if let DamagePreventionSubject::Target { slot } = destination {
                            let idx = usize::from(*slot);
                            if !slots.contains(&idx) {
                                slots.push(idx);
                            }
                        }
                    }
                }
                slots
            }
            Self::GiveControl {
                target, recipient, ..
            } => {
                let mut slots = Vec::new();
                if let RecipientRef::AnnouncedTarget { slot }
                | RecipientRef::TargetController { slot } = recipient
                {
                    slots.push(usize::from(*slot));
                }
                if let ControlTarget::Target { slot } = target {
                    let idx = usize::from(*slot);
                    if !slots.contains(&idx) {
                        slots.push(idx);
                    }
                }
                slots
            }
            _ => self.target_slot().into_iter().collect(),
        }
    }

    pub const fn token_creation_options(&self) -> Option<TokenCreationOptions> {
        match self {
            Self::CreateTokensFromD20 { .. } | Self::CreateFoodByPaidToughness { .. } => Some(TokenCreationOptions {
                tapped: false, attacking: false, cleanup: None,
            }),
            Self::CreateToken {
                tapped,
                attacking,
                cleanup,
                ..
            }
            | Self::CreateTokenAmount {
                tapped,
                attacking,
                cleanup,
                ..
            }
            | Self::CreateTokenDynamicPT {
                tapped,
                attacking,
                cleanup,
                ..
            }
            | Self::CreateTokenCopy {
                tapped,
                attacking,
                cleanup,
                ..
            } => Some(TokenCreationOptions {
                tapped: *tapped,
                attacking: *attacking,
                cleanup: *cleanup,
            }),
            Self::ChooseAttackingTokenDestinations {
                tapped, cleanup, ..
            } => Some(TokenCreationOptions {
                tapped: *tapped,
                attacking: true,
                cleanup: *cleanup,
            }),
            _ => None,
        }
    }

    pub const fn is_attachment_op(&self) -> bool {
        matches!(
            self,
            Self::AttachSource { .. }
                | Self::UnattachSource
                | Self::AttachTargetEquipment { .. }
                | Self::AttachTargetAuraOrEquipment
            | Self::AttachSourceAura
                | Self::ControlledAttachmentSet { .. }
                | Self::AttachSourceToEntry
                | Self::AttachEntryToTarget { .. }
        )
    }
}

