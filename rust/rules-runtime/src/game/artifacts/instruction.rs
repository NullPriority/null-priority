//! Closed operands for the one native instruction executor.

use super::action_targets::{is_false, validate_battlefield_predicate, validate_positive_u32};
use super::allocated_damage::AllocatedDamage;
use super::instruction_path::EffectCondition;
use super::library::LibraryInstruction;
use super::private_selection::{ApnapSelection, HandSelection};
use super::quantity::{AmountExpr, BoundAmountRef};
pub use super::recipient::RecipientRef;
use super::recipient::{
    CompanionGain, DamageBatch, DestructionBatch, LifeBatch, OptionalControlled,
};
use super::{
    AbilityId, CardId, CardType, Keyword, ManaColor, ManaCost, ManaSpendRestriction,
    ObjectPredicate,
};
use crate::game::combat::creature_damage::CreatureDamageMode;
use crate::game::layers::{Duration, Modifier};
use crate::game::state::{ExileLinkLifetime, LibraryPosition, PlayerCounterName, Zone};
use crate::game::wire::{Error, ErrorCode};
use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

pub(super) fn invalid_artifact(detail: &'static str) -> Error {
    Error::new(ErrorCode::InvalidArtifact, detail)
}

pub(super) fn is_player_recipient(recipient: &RecipientRef) -> bool {
    matches!(
        recipient,
        RecipientRef::Controller
            | RecipientRef::AnnouncedTarget { .. }
            | RecipientRef::TargetController { .. }
            | RecipientRef::TargetOwner { .. }
            | RecipientRef::Opponents
            | RecipientRef::AllPlayers
            | RecipientRef::AnnouncedPlayerSet { .. }
            | RecipientRef::OpponentGroup { .. }
            | RecipientRef::TargetControllers { .. }
    )
}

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

pub(super) fn is_nonzero_mana_cost(cost: ManaCost) -> bool {
    cost.generic != 0 || cost.colored != [0; 6]
}

pub(super) fn validate_nonzero_mana_cost(cost: ManaCost, detail: &'static str) -> Result<(), Error> {
    if is_nonzero_mana_cost(cost) {
        Ok(())
    } else {
        Err(invalid_artifact(detail))
    }
}

pub(super) fn validate_positive_amount_expr(
    amount: &AmountExpr,
    detail: &'static str,
) -> Result<(), Error> {
    amount.validate()?;
    if matches!(amount, AmountExpr::Fixed(value) if *value <= 0) {
        return Err(invalid_artifact(detail));
    }
    Ok(())
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CounterKind {
    PlusOnePlusOne,
    MinusOneMinusOne,
    Page,
    Shield,
    Stun,
    Loyalty,
    Lore,
    Charge,
    Fate,
    Oil,
    Time,
    Finality,
    Quest,
    Age,
    Verse,
    Storage,
    Ice,
    Blaze,
    Spore,
    Level,
    Defense,
    Intervention,
    Hour,
    Doom,
    Resonance,
    Omen,
    Ore,
    Task,
    Reprieve,
    Soul,
    Mining,
    Film,
    Javelin,
    Growth,
    Polyp,
    Brick,
    Arrowhead,
    Sleight,
    Shell,
    Credit,
    Net,
    Cage,
    Dream,
    Wish,
    Healing,
    Tide,
    Fade,
    Depletion,
    Slumber,
    Coin,
    Bounty,
    Slime,
    Keyword(CounterKeyword),
}

impl CounterKind {
    pub fn name(self) -> &'static str {
        match self {
            Self::PlusOnePlusOne => "+1/+1",
            Self::MinusOneMinusOne => "-1/-1",
            Self::Page => "page",
            Self::Shield => "shield",
            Self::Stun => "stun",
            Self::Loyalty => "loyalty",
            Self::Lore => "lore",
            Self::Charge => "charge",
            Self::Fate => "fate",
            Self::Oil => "oil",
            Self::Time => "time",
            Self::Finality => "finality",
            Self::Quest => "quest",
            Self::Age => "age",
            Self::Verse => "verse",
            Self::Storage => "storage",
            Self::Ice => "ice",
            Self::Blaze => "blaze",
            Self::Spore => "spore",
            Self::Level => "level",
            Self::Defense => "defense",
            Self::Intervention => "intervention",
            Self::Hour => "hour",
            Self::Doom => "doom",
            Self::Resonance => "resonance",
            Self::Omen => "omen",
            Self::Ore => "ore",
            Self::Task => "task",
            Self::Reprieve => "reprieve",
            Self::Soul => "soul",
            Self::Mining => "mining",
            Self::Film => "film",
            Self::Javelin => "javelin",
            Self::Growth => "growth",
            Self::Polyp => "polyp",
            Self::Brick => "brick",
            Self::Arrowhead => "arrowhead",
            Self::Sleight => "sleight",
            Self::Shell => "shell",
            Self::Credit => "credit",
            Self::Net => "net",
            Self::Cage => "cage",
            Self::Dream => "dream",
            Self::Wish => "wish",
            Self::Healing => "healing",
            Self::Tide => "tide",
            Self::Fade => "fade",
            Self::Depletion => "depletion",
            Self::Slumber => "slumber",
            Self::Coin => "coin",
            Self::Bounty => "bounty",
            Self::Slime => "slime",
            Self::Keyword(keyword) => keyword.name(),
        }
    }

    pub fn for_name(name: &str) -> Option<Self> {
        match name {
            "+1/+1" => Some(Self::PlusOnePlusOne),
            "-1/-1" => Some(Self::MinusOneMinusOne),
            "page" => Some(Self::Page),
            "shield" => Some(Self::Shield),
            "stun" => Some(Self::Stun),
            "loyalty" => Some(Self::Loyalty),
            "lore" => Some(Self::Lore),
            "charge" => Some(Self::Charge),
            "fate" => Some(Self::Fate),
            "oil" => Some(Self::Oil),
            "time" => Some(Self::Time),
            "finality" => Some(Self::Finality),
            "quest" => Some(Self::Quest),
            "age" => Some(Self::Age),
            "verse" => Some(Self::Verse),
            "storage" => Some(Self::Storage),
            "ice" => Some(Self::Ice),
            "blaze" => Some(Self::Blaze),
            "spore" => Some(Self::Spore),
            "level" => Some(Self::Level),
            "defense" => Some(Self::Defense),
            "intervention" => Some(Self::Intervention),
            "hour" => Some(Self::Hour),
            "doom" => Some(Self::Doom),
            "resonance" => Some(Self::Resonance),
            "omen" => Some(Self::Omen),
            "ore" => Some(Self::Ore),
            "task" => Some(Self::Task),
            "reprieve" => Some(Self::Reprieve),
            "soul" => Some(Self::Soul),
            "mining" => Some(Self::Mining),
            "film" => Some(Self::Film),
            "javelin" => Some(Self::Javelin),
            "growth" => Some(Self::Growth),
            "polyp" => Some(Self::Polyp),
            "brick" => Some(Self::Brick),
            "arrowhead" => Some(Self::Arrowhead),
            "sleight" => Some(Self::Sleight),
            "shell" => Some(Self::Shell),
            "credit" => Some(Self::Credit),
            "net" => Some(Self::Net),
            "cage" => Some(Self::Cage),
            "dream" => Some(Self::Dream),
            "wish" => Some(Self::Wish),
            "healing" => Some(Self::Healing),
            "tide" => Some(Self::Tide),
            "fade" => Some(Self::Fade),
            "depletion" => Some(Self::Depletion),
            "slumber" => Some(Self::Slumber),
            "coin" => Some(Self::Coin),
            "bounty" => Some(Self::Bounty),
            "slime" => Some(Self::Slime),
            _ => CounterKeyword::from_name(name).map(Self::Keyword),
        }
    }

    pub fn keyword_for_counter_name(name: &str) -> Option<Keyword> {
        CounterKeyword::from_name(name).map(CounterKeyword::keyword)
    }
}

macro_rules! counter_keywords {
    ($($keyword:ident => $name:literal),+ $(,)?) => {
        #[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
        #[serde(rename_all = "snake_case")]
        pub enum CounterKeyword {
            $($keyword),+
        }

        impl CounterKeyword {
            pub fn name(self) -> &'static str {
                match self { $(Self::$keyword => $name),+ }
            }

            pub fn from_name(name: &str) -> Option<Self> {
                match name {
                    $($name => Some(Self::$keyword),)+
                    _ => None,
                }
            }

            pub fn keyword(self) -> Keyword {
                match self { $(Self::$keyword => Keyword::$keyword),+ }
            }
        }
    };
}

counter_keywords! {
    Flying => "flying",
    FirstStrike => "first strike",
    DoubleStrike => "double strike",
    Deathtouch => "deathtouch",
    Haste => "haste",
    Hexproof => "hexproof",
    Indestructible => "indestructible",
    Lifelink => "lifelink",
    Menace => "menace",
    Reach => "reach",
    Trample => "trample",
    Vigilance => "vigilance",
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

/// Delayed cleanup action applied to a created token.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum TokenCleanup {
    SacrificeAtEndStep,
    ExileAtEndStep,
    ExileAtEndOfCombat,
    SacrificeAtEndOfCombat,
}

impl TokenCleanup {
    pub const fn is_end_step(self) -> bool {
        matches!(self, Self::SacrificeAtEndStep | Self::ExileAtEndStep)
    }

    pub const fn is_end_of_combat(self) -> bool {
        matches!(self, Self::ExileAtEndOfCombat | Self::SacrificeAtEndOfCombat)
    }

    pub const fn is_exile(self) -> bool {
        matches!(self, Self::ExileAtEndStep | Self::ExileAtEndOfCombat)
    }

    pub const fn is_sacrifice(self) -> bool {
        matches!(self, Self::SacrificeAtEndStep | Self::SacrificeAtEndOfCombat)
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
    }

    /// Returns `Some(self)` when non-empty, or `None` when no exception applies.
    pub fn into_option(self) -> Option<Self> {
        (!self.is_empty()).then_some(self)
    }

    /// Validates all fields of a constructed `TokenCopyException`.
    pub fn validate(&self) -> Result<(), Error> {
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

    pub const fn zone(self) -> crate::game::state::Zone {
        match self {
            Self::BattlefieldOwner | Self::BattlefieldController => {
                crate::game::state::Zone::Battlefield
            }
            Self::Hand => crate::game::state::Zone::Hand,
        }
    }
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

/// Cost offered in `Operation::OfferOptionalPayment`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum OptionalPaymentCost {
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
    PayLife {
        amount: u16,
    },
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
            Self::SacrificeSource => Ok(()),
            Self::RemoveSourceCounter { amount, .. } | Self::PayLife { amount } => {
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

/// Recipient scope for `Operation::CreateDamagePreventionShield`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum DamagePreventionSubject {
    Any,
    Controller,
    Source,
    Target { slot: u8 },
}

/// Amount mode for `Operation::CreateDamagePreventionShield`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum DamagePreventionMode {
    All,
    Amount { amount: AmountExpr },
}

/// Damage filter for `Operation::CreateDamagePreventionShield`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum DamagePreventionKind {
    Any,
    Combat,
}

/// Subject exiled and linked to the source in `Operation::LinkedExileSetup`.
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum LinkedExileSubject {
    Targets { slots: Vec<u8> },
    SourceObject,
}

/// Timing window for `Operation::ScheduleDelayedTrigger`.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum DelayedScheduleTiming {
    NextAnyUpkeep,
    NextEndStep,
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

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(tag = "op", rename_all = "snake_case", deny_unknown_fields)]
pub enum Operation {
    SoulbondChoice,
    AllocatedDamage {
        allocation: AllocatedDamage,
    },
    CounterUnlessPaid {
        target: u8,
        price: super::ManaCost,
    },
    UntapTarget {
        target: u8,
    },
    UntapSource,
    AdditionalLandPlay,
    AddOneMana,
    MovePublicZoneSet {
        selection: PublicZoneSelection,
    },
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
    DrawFor {
        amount: u32,
        recipient: RecipientRef,
    },
    GainLife {
        amount: u32,
    },
    ReturnToHand {
        target: u8,
    },
    Destroy {
        target: u8,
    },
    Exile {
        target: u8,
    },
    GainLifeAmount {
        amount: AmountExpr,
        recipient: RecipientRef,
    },
    Reanimate {
        target: u8,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        entry_counter: Option<EntryCounterOperand>,
    },
    ReanimateTargets {
        targets: Vec<u8>,
        #[serde(default, skip_serializing_if = "is_false")]
        tapped: bool,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        entry_counter: Option<EntryCounterOperand>,
    },
    ReanimateSourceTapped,
    ReturnLinkedExiled {
        lifetime: ExileLinkLifetime,
        #[serde(default, skip_serializing_if = "LinkedReturnDestination::is_default")]
        destination: LinkedReturnDestination,
        #[serde(default, skip_serializing_if = "is_false")]
        tapped: bool,
        #[serde(default, skip_serializing_if = "std::ops::Not::not")]
        delayed_next_end_step: bool,
    },
    Transform {
        #[serde(default, skip_serializing_if = "Option::is_none")]
        target: Option<u8>,
    },
    MadnessCastChoice {
        mana: ManaCost,
    },
    TapTarget {
        target: u8,
    },
    Regenerate {
        target: u8,
    },
    RegenerateSource,
    GrantDeclarationRestriction {
        target: u8,
        restriction: crate::game::combat::declaration_rules::DeclarationRestriction,
    },
    GrantSelfDeclarationRestriction {
        restriction: crate::game::combat::declaration_rules::DeclarationRestriction,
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
    CreateTokenAttackThisCombat {
        token: CardId,
    },
    CreateTokenThenAttachSource {
        token: CardId,
    },
    CreateTokenFightOpponents {
        token: CardId,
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
    DamageAmount {
        amount: AmountExpr,
        target: u8,
    },
    DamageTo {
        amount: u32,
        recipient: RecipientRef,
    },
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
    ShuffleTargetIntoOwnerLibrary {
        target: u8,
    },
    RevealLibraryTopFor {
        recipient: RecipientRef,
    },
    ExtraTurn {
        recipient: RecipientRef,
    },
    SkipNextTurn {
        recipient: RecipientRef,
    },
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
    ModifySource {
        modifier: Modifier,
    },
    ModifySelection {
        predicate: ObjectPredicate,
        modifier: Modifier,
    },
    ModifySelectionDynamic {
        predicate: ObjectPredicate,
        amount: AmountExpr,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        keywords: Vec<Keyword>,
    },
    SacrificeSource,
    ReturnSourceToHand,
    ModifyBoundAttacker {
        modifier: Modifier,
    },
    ModifyOtherDeclaredAttackers {
        modifier: Modifier,
    },
    ModifySourcePerDistinctDefendingPlayer,
    ModifySourcePerExtraBlocker {
        amount: u32,
    },
    OfferOptionalPayment {
        payer: RecipientRef,
        cost: OptionalPaymentCost,
        then_body: Vec<Operation>,
        #[serde(default, skip_serializing_if = "Vec::is_empty")]
        else_body: Vec<Operation>,
    },
    SetPublicTapState {
        predicate: ObjectPredicate,
        tapped: bool,
        #[serde(default, skip_serializing_if = "is_false")]
        exclude_source: bool,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        target_player: Option<u8>,
    },
    CreateDamagePreventionShield {
        subject: DamagePreventionSubject,
        mode: DamagePreventionMode,
        damage_kind: DamagePreventionKind,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        application_group: Option<String>,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        scope: Option<super::prevention_scope::DamagePreventionScope>,
    },
    MoveToOwnerLibrary {
        target: u8,
        position: LibraryPosition,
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
    ExileTargets {
        targets: Vec<u8>,
    },
    Bolster {
        amount: u32,
    },
    ChooseMana {
        amount: u32,
        #[serde(default, skip_serializing_if = "is_false")]
        combination: bool,
        colors: [bool; 5],
    },
    DiscardHands {
        players: RecipientRef,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        random_count: Option<u8>,
    },
    SearchNamedLibraryOrGraveyard {
        name: String,
        #[serde(default, skip_serializing_if = "is_false")]
        optional: bool,
    },
    ProhibitNextUntap {
        target: u8,
        steps: u8,
    },
    Exploit,
    TemptWithTheRing,
    AcquireMonarch {
        recipient: RecipientRef,
    },
    CumulativeUpkeep {
        cost_per_counter: ManaCost,
    },
    ScheduleDelayedTrigger {
        timing: DelayedScheduleTiming,
        ability_id: AbilityId,
        #[serde(default, skip_serializing_if = "is_false")]
        bind_source: bool,
    },
    CounterStackFollowup {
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
    PlaceCountersOnSet {
        predicate: ObjectPredicate,
        kind: CounterKind,
        count: u32,
    },
    Proliferate,
    GainControl {
        target: u8,
        duration: Duration,
        #[serde(default, skip_serializing_if = "is_false")]
        source_bound: bool,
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
    /// CR 707.10: copy a spell or activated/triggered ability on the stack.
    CopyStackItem {
        source: StackCopySource,
        #[serde(default, skip_serializing_if = "StackCopyTargetMode::is_default")]
        target_mode: StackCopyTargetMode,
    },
    /// CR 702.26: phase out the targeted permanent.
    PhaseOutPermanent {
        target: u8,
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
    /// CR 701.60: suspect the targeted creature permanent (grants menace and
    /// prevents blocking until no longer suspected or it leaves the battlefield).
    Suspect {
        target: u8,
    },
    /// CR 701.34: manifest the top card of the controller's library face down
    /// as a 2/2 creature permanent.
    ManifestTop,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case", deny_unknown_fields)]
pub enum PublicZoneSelection {
    BattlefieldCreaturesToHand,
    OpponentsGraveyardsToExile,
    Filtered {
        origin: Zone,
        destination: Zone,
        axis: PublicZoneRelationAxis,
        scope: PublicZoneSeatScope,
        #[serde(default, skip_serializing_if = "is_false")]
        exclude_source: bool,
        predicate: ObjectPredicate,
    },
}

impl Operation {
    pub fn validate(&self) -> Result<(), Error> {
        match self {
            Self::AllocatedDamage { allocation } => allocation.validate(),
            Self::CounterUnlessPaid { price, .. } | Self::Echo { price } => {
                validate_nonzero_mana_cost(*price, "mana payment cost must be non-zero")
            }
            Self::Damage { amount, .. } | Self::DamageTo { amount, .. } => {
                validate_positive_u32(*amount, "damage amount must be positive")
                    .map_err(invalid_artifact)?;
                if let Self::DamageTo { recipient, .. } = self {
                    recipient.validate()?;
                }
                Ok(())
            }
            Self::Draw { amount } | Self::DrawEachPlayer { amount } => {
                validate_positive_u32(*amount, "draw count must be positive")
                    .map_err(invalid_artifact)
            }
            Self::DrawAmount { amount } | Self::DrawEachPlayerAmount { amount } => {
                validate_positive_amount_expr(amount, "draw count must be positive")
            }
            Self::DrawFor { amount, recipient } => {
                validate_positive_u32(*amount, "draw count must be positive")
                    .map_err(invalid_artifact)?;
                recipient.validate()
            }
            Self::GainLife { amount } => {
                validate_positive_u32(*amount, "life gain amount must be positive")
                    .map_err(invalid_artifact)
            }
            Self::GainLifeAmount { amount, recipient } => {
                validate_positive_amount_expr(amount, "life gain amount must be positive")?;
                recipient.validate()
            }
            Self::DamageAmount { amount, .. } => {
                validate_positive_amount_expr(amount, "damage amount must be positive")
            }
            Self::AddCounters { count, .. } | Self::AddSourceCounters { count, .. } => {
                validate_positive_u32(*count, "counter count must be positive")
                    .map_err(invalid_artifact)
            }
            Self::Reanimate { entry_counter, .. } => {
                if let Some(entry) = entry_counter {
                    entry.validate()?;
                }
                Ok(())
            }
            Self::ReanimateTargets {
                targets,
                entry_counter,
                ..
            } => {
                if targets.is_empty() {
                    return Err(invalid_artifact(
                        "multi-target reanimate requires at least one target slot",
                    ));
                }
                for (index, slot) in targets.iter().enumerate() {
                    if targets[..index].contains(slot) {
                        return Err(invalid_artifact(
                            "multi-target reanimate cannot repeat a target slot",
                        ));
                    }
                }
                if let Some(entry) = entry_counter {
                    entry.validate()?;
                }
                Ok(())
            }
            Self::ReturnLinkedExiled {
                lifetime,
                destination,
                tapped,
                delayed_next_end_step,
            } => {
                if *tapped && *destination == LinkedReturnDestination::Hand {
                    return Err(invalid_artifact(
                        "linked exile returned to hand cannot enter tapped",
                    ));
                }
                if *delayed_next_end_step
                    && (*lifetime == ExileLinkLifetime::ReturnOnSourceDeparture
                        || *destination == LinkedReturnDestination::Hand)
                {
                    return Err(invalid_artifact(
                        "delayed next-end-step linked exile return requires linked-source-effect lifetime and battlefield destination",
                    ));
                }
                Ok(())
            }
            Self::CreateToken {
                token,
                count,
                recipient,
                attacking,
                ..
            } => {
                if token.is_empty() {
                    return Err(invalid_artifact("token definition id must be non-empty"));
                }
                validate_positive_u32(*count, "token count must be positive")
                    .map_err(invalid_artifact)?;
                validate_token_recipient_and_flags(recipient.as_ref(), *attacking)
            }
            Self::CreateTokenAmount {
                token,
                amount,
                recipient,
                attacking,
                ..
            } => {
                if token.is_empty() {
                    return Err(invalid_artifact("token definition id must be non-empty"));
                }
                validate_positive_amount_expr(amount, "token amount must be positive")?;
                validate_token_recipient_and_flags(recipient.as_ref(), *attacking)
            }
            Self::CreateTokenAttackThisCombat { token }
            | Self::CreateTokenThenAttachSource { token }
            | Self::CreateTokenFightOpponents { token } => {
                if token.is_empty() {
                    return Err(invalid_artifact("token definition id must be non-empty"));
                }
                Ok(())
            }
            Self::CreateTokenCopy {
                amount,
                recipient,
                attacking,
                copy_exception,
                ..
            } => {
                validate_positive_amount_expr(amount, "token copy amount must be positive")?;
                validate_token_recipient_and_flags(recipient.as_ref(), *attacking)?;
                if let Some(exception) = copy_exception {
                    exception.validate()?;
                }
                Ok(())
            }
            Self::RemoveAllCounters { predicate, .. } => {
                validate_battlefield_predicate(predicate).map_err(invalid_artifact)
            }
            Self::DamageBatch { batch } => {
                validate_positive_amount_expr(&batch.amount, "damage batch amount must be positive")?;
                if batch.recipients.is_empty() {
                    return Err(invalid_artifact("damage batch requires recipients"));
                }
                for recipient in &batch.recipients {
                    recipient.validate()?;
                }
                Ok(())
            }
            Self::LifeBatch { batch } => {
                validate_positive_amount_expr(&batch.amount, "life batch amount must be positive")?;
                batch.losers.validate()?;
                match &batch.gain {
                    CompanionGain::None => Ok(()),
                    CompanionGain::Simultaneous { amount, recipient } => {
                        validate_positive_amount_expr(
                            amount,
                            "companion life gain amount must be positive",
                        )?;
                        recipient.validate()
                    }
                    CompanionGain::CommittedLoss { recipient } => recipient.validate(),
                }
            }
            Self::DestructionBatch { batch } => batch.recipients.validate(),
            Self::OptionalControlled { optional } => {
                optional.actor.validate()?;
                for op in &optional.body {
                    op.validate()?;
                }
                Ok(())
            }
            Self::OfferOptionalManaPayment {
                payer,
                price,
                then_body,
                else_body,
            } => {
                payer.validate()?;
                if !is_player_recipient(payer) {
                    return Err(invalid_artifact(
                        "optional mana payment payer must be a player recipient",
                    ));
                }
                validate_nonzero_mana_cost(*price, "optional mana payment cost must be non-zero")?;
                if then_body.is_empty() && else_body.is_empty() {
                    return Err(invalid_artifact(
                        "optional mana payment requires a non-empty then or else body",
                    ));
                }
                for op in then_body.iter().chain(else_body) {
                    op.validate()?;
                }
                Ok(())
            }
            Self::Sequence { body } => {
                for op in body {
                    op.validate()?;
                }
                Ok(())
            }
            Self::Conditional {
                condition,
                then_body,
                else_body,
            } => {
                condition.validate()?;
                for op in then_body.iter().chain(else_body) {
                    op.validate()?;
                }
                Ok(())
            }
            Self::Library { instruction } => instruction.clone().validate(),
            Self::SelectFromHand { instruction } => instruction.validate(),
            Self::ChooseCardsApnap { selection } => selection.validate(),
            Self::RevealLibraryTopFor { recipient }
            | Self::ExtraTurn { recipient }
            | Self::SkipNextTurn { recipient } => recipient.validate(),
            Self::ModifyTarget { condition, .. } => {
                if let Some(predicate) = condition {
                    predicate.validate()?;
                }
                Ok(())
            }
            Self::ModifySelection { predicate, .. } => predicate.validate(),
            Self::ModifySelectionDynamic {
                predicate, amount, ..
            } => {
                predicate.validate()?;
                amount.validate()
            }
            Self::MovePublicZoneSet { selection } => match selection {
                PublicZoneSelection::BattlefieldCreaturesToHand
                | PublicZoneSelection::OpponentsGraveyardsToExile => Ok(()),
                PublicZoneSelection::Filtered {
                    origin,
                    destination,
                    exclude_source,
                    predicate,
                    ..
                } => {
                    if !matches!(origin, Zone::Battlefield | Zone::Graveyard) {
                        return Err(invalid_artifact(
                            "filtered public zone move origin must be battlefield or graveyard",
                        ));
                    }
                    if !matches!(destination, Zone::Hand | Zone::Exile | Zone::Command) {
                        return Err(invalid_artifact(
                            "filtered public zone move destination must be hand, exile, or command",
                        ));
                    }
                    if *exclude_source && *origin != Zone::Battlefield {
                        return Err(invalid_artifact(
                            "exclude_source requires a battlefield origin",
                        ));
                    }
                    predicate.validate()
                }
            },
            Self::ModifySourcePerExtraBlocker { amount } => {
                validate_positive_u32(*amount, "extra blocker modifier amount must be positive")
                    .map_err(invalid_artifact)
            }
            Self::OfferOptionalPayment {
                payer,
                cost,
                then_body,
                else_body,
            } => {
                payer.validate()?;
                if !is_player_recipient(payer) {
                    return Err(invalid_artifact(
                        "optional payment payer must be a player recipient",
                    ));
                }
                cost.validate()?;
                if then_body.is_empty() && else_body.is_empty() {
                    return Err(invalid_artifact(
                        "optional payment requires a non-empty then or else body",
                    ));
                }
                for op in then_body.iter().chain(else_body) {
                    op.validate()?;
                }
                Ok(())
            }
            Self::SetPublicTapState { predicate, .. } => predicate.validate(),
            Self::CreateDamagePreventionShield {
                subject,
                mode,
                application_group,
                scope,
                ..
            } => {
                if let Some(scope) = scope {
                    scope.validate()?;
                }
                if application_group
                    .as_deref()
                    .is_some_and(|group| group.trim().is_empty())
                {
                    return Err(invalid_artifact(
                        "damage prevention application group must be non-empty",
                    ));
                }
                match mode {
                    DamagePreventionMode::All => Ok(()),
                    DamagePreventionMode::Amount { amount } => {
                        if *subject == DamagePreventionSubject::Any {
                            return Err(invalid_artifact(
                                "finite damage prevention shield requires a single recipient",
                            ));
                        }
                        validate_positive_amount_expr(
                            amount,
                            "damage prevention shield amount must be positive",
                        )
                    }
                }
            }
            Self::MoveToOwnerLibrary { position, .. } => {
                position.validate().map_err(invalid_artifact)
            }
            Self::MoveSourceToOwnerZone {
                destination,
                position,
            } => match (destination, position) {
                (Zone::Hand | Zone::Exile | Zone::Graveyard, None) => Ok(()),
                (Zone::Library, Some(position)) => position.validate().map_err(invalid_artifact),
                _ => Err(invalid_artifact(
                    "source owner-zone move requires hand/exile/graveyard without position or library with position",
                )),
            },
            Self::LinkedExileSetup { subject, .. } => match subject {
                LinkedExileSubject::SourceObject => Ok(()),
                LinkedExileSubject::Targets { slots } => {
                    if slots.is_empty() {
                        return Err(invalid_artifact(
                            "linked exile setup requires at least one target slot",
                        ));
                    }
                    for (index, slot) in slots.iter().enumerate() {
                        if slots[..index].contains(slot) {
                            return Err(invalid_artifact(
                                "linked exile setup cannot repeat a target slot",
                            ));
                        }
                    }
                    Ok(())
                }
            },
            Self::ExileTargets { targets } => {
                if targets.is_empty() {
                    return Err(invalid_artifact(
                        "multi-target exile requires at least one target slot",
                    ));
                }
                for (index, slot) in targets.iter().enumerate() {
                    if targets[..index].contains(slot) {
                        return Err(invalid_artifact(
                            "multi-target exile cannot repeat a target slot",
                        ));
                    }
                }
                Ok(())
            }
            Self::Bolster { amount } => {
                validate_positive_u32(*amount, "bolster amount must be positive")
                    .map_err(invalid_artifact)
            }
            Self::ChooseMana { amount, colors, .. } => {
                validate_positive_u32(*amount, "chosen mana amount must be positive")
                    .map_err(invalid_artifact)?;
                if !colors.iter().any(|allowed| *allowed) {
                    return Err(invalid_artifact(
                        "chosen mana must permit at least one color",
                    ));
                }
                Ok(())
            }
            Self::DiscardHands {
                players,
                random_count,
            } => {
                players.validate()?;
                if !is_player_recipient(players) {
                    return Err(invalid_artifact(
                        "discard hands recipient must be a player recipient",
                    ));
                }
                if matches!(random_count, Some(0)) {
                    return Err(invalid_artifact("random discard count must be positive"));
                }
                Ok(())
            }
            Self::SearchNamedLibraryOrGraveyard { name, .. } => {
                if name.trim().is_empty() {
                    return Err(invalid_artifact(
                        "named library or graveyard search requires a non-empty card name",
                    ));
                }
                Ok(())
            }
            Self::ProhibitNextUntap { steps, .. } => {
                if *steps == 0 {
                    return Err(invalid_artifact(
                        "prohibit next untap steps must be positive",
                    ));
                }
                Ok(())
            }
            Self::AcquireMonarch { recipient } => {
                recipient.validate()?;
                if !is_player_recipient(recipient) {
                    return Err(invalid_artifact(
                        "acquire monarch recipient must be a player recipient",
                    ));
                }
                Ok(())
            }
            Self::CumulativeUpkeep { cost_per_counter } => validate_nonzero_mana_cost(
                *cost_per_counter,
                "cumulative upkeep cost per counter must be non-zero",
            ),
            Self::ScheduleDelayedTrigger { ability_id, .. } => {
                if ability_id.trim().is_empty() {
                    return Err(invalid_artifact(
                        "delayed trigger ability id must be non-empty",
                    ));
                }
                Ok(())
            }
            Self::CounterStackFollowup { body, .. } => {
                if body.is_empty() {
                    return Err(invalid_artifact(
                        "counter stack followup requires a non-empty body",
                    ));
                }
                for op in body {
                    op.validate()?;
                }
                Ok(())
            }
            Self::PlacePlayerCounters {
                recipient, amount, ..
            } => {
                recipient.validate()?;
                if !is_player_recipient(recipient) {
                    return Err(invalid_artifact(
                        "player counter recipient must be a player recipient",
                    ));
                }
                validate_positive_u32(*amount, "player counter amount must be positive")
                    .map_err(invalid_artifact)
            }
            Self::PlaceCountersOnSet {
                predicate, count, ..
            } => {
                validate_battlefield_predicate(predicate).map_err(invalid_artifact)?;
                validate_positive_u32(*count, "counter count must be positive")
                    .map_err(invalid_artifact)
            }
            Self::AddMana {
                amount, recipient, ..
            } => {
                validate_positive_amount_expr(amount, "mana amount must be positive")?;
                match recipient {
                    None | Some(RecipientRef::Controller | RecipientRef::ContextPlayer) => Ok(()),
                    Some(_) => Err(invalid_artifact(
                        "add mana recipient must be controller or context_player",
                    )),
                }
            }
            Self::ChooseOption {
                player, options, ..
            } => {
                player.validate()?;
                if !is_player_recipient(player) {
                    return Err(invalid_artifact(
                        "choose option player must be a player recipient",
                    ));
                }
                if options.is_empty() {
                    return Err(invalid_artifact(
                        "choose option requires at least one option",
                    ));
                }
                for body in options {
                    for op in body {
                        op.validate()?;
                    }
                }
                Ok(())
            }
            Self::GainControl {
                duration,
                source_bound,
                ..
            } => {
                if *source_bound != duration.source_bound() {
                    return Err(invalid_artifact(
                        "gain_control source_bound flag does not match duration",
                    ));
                }
                Ok(())
            }
            Self::AddSourceTypesUntilEndOfTurn { types } => {
                if types.is_empty() {
                    return Err(invalid_artifact(
                        "add_source_types_until_end_of_turn requires at least one card type",
                    ));
                }
                let mut seen = BTreeSet::new();
                for card_type in types {
                    if !seen.insert(*card_type) {
                        return Err(invalid_artifact(
                            "add_source_types_until_end_of_turn contains duplicate card type",
                        ));
                    }
                }
                Ok(())
            }
            Self::DeathReturnWithCounter { entry_counter } => {
                if !matches!(
                    entry_counter,
                    CounterKind::PlusOnePlusOne | CounterKind::MinusOneMinusOne
                ) {
                    return Err(invalid_artifact(
                        "death_return_with_counter requires +1/+1 or -1/-1 entry counter",
                    ));
                }
                Ok(())
            }
            Self::Amass { amount, subtype } => {
                amount.validate()?;
                if subtype.is_empty() || subtype.trim() != subtype {
                    return Err(invalid_artifact(
                        "amass requires a non-empty trimmed creature subtype",
                    ));
                }
                Ok(())
            }
            Self::Populate
            | Self::CopyStackItem { .. }
            | Self::PhaseOutPermanent { .. }
            | Self::Goad { .. }
            | Self::Detain { .. }
            | Self::Suspect { .. }
            | Self::ManifestTop
            | Self::SoulbondChoice
            | Self::UntapTarget { .. }
            | Self::UntapSource
            | Self::AdditionalLandPlay
            | Self::AddOneMana
            | Self::ReturnToHand { .. }
            | Self::Destroy { .. }
            | Self::Exile { .. }
            | Self::ReanimateSourceTapped
            | Self::Transform { .. }
            | Self::MadnessCastChoice { .. }
            | Self::TapTarget { .. }
            | Self::Regenerate { .. }
            | Self::RegenerateSource
            | Self::GrantDeclarationRestriction { .. }
            | Self::GrantSelfDeclarationRestriction { .. }
            | Self::CreaturePowerDamage { .. }
            | Self::Explore
            | Self::ShuffleTargetIntoOwnerLibrary { .. }
            | Self::CounterStackTarget { .. }
            | Self::AttachSource { .. }
            | Self::UnattachSource
            | Self::ControlledAttachmentSet { .. }
            | Self::ModifySource { .. }
            | Self::SacrificeSource
            | Self::ReturnSourceToHand
            | Self::ModifyBoundAttacker { .. }
            | Self::ModifyOtherDeclaredAttackers { .. }
            | Self::ModifySourcePerDistinctDefendingPlayer
            | Self::Exploit
            | Self::TemptWithTheRing
            | Self::Proliferate => Ok(()),
        }
    }

    pub(crate) fn requires_v6(&self) -> bool {
        if self.amount_operands().any(AmountExpr::requires_v6) {
            return true;
        }
        match self {
            Self::SoulbondChoice
            | Self::AllocatedDamage { .. }
            | Self::CounterUnlessPaid { .. }
            | Self::UntapTarget { .. }
            | Self::UntapSource
            | Self::UnattachSource
            | Self::RegenerateSource
            | Self::GrantSelfDeclarationRestriction { .. }
            | Self::AdditionalLandPlay
            | Self::AddOneMana
            | Self::MovePublicZoneSet { .. }
            | Self::ControlledAttachmentSet { .. }
            | Self::CreateTokenThenAttachSource { .. }
            | Self::CreateTokenFightOpponents { .. }
            | Self::CreateTokenCopy { .. }
            | Self::ChooseCardsApnap { .. }
            | Self::OfferOptionalManaPayment { .. }
            | Self::ReanimateTargets { .. }
            | Self::ReturnLinkedExiled { .. }
            | Self::Transform { .. }
            | Self::MadnessCastChoice { .. }
            | Self::Explore
            | Self::RemoveAllCounters { .. }
            | Self::DrawAmount { .. }
            | Self::DrawEachPlayer { .. }
            | Self::DrawEachPlayerAmount { .. }
            | Self::ModifySelectionDynamic { .. }
            | Self::SacrificeSource
            | Self::ReturnSourceToHand
            | Self::ModifyBoundAttacker { .. }
            | Self::ModifyOtherDeclaredAttackers { .. }
            | Self::ModifySourcePerDistinctDefendingPlayer
            | Self::ModifySourcePerExtraBlocker { .. }
            | Self::OfferOptionalPayment { .. }
            | Self::SetPublicTapState { .. }
            | Self::CreateDamagePreventionShield { .. }
            | Self::MoveToOwnerLibrary { .. }
            | Self::MoveSourceToOwnerZone { .. }
            | Self::LinkedExileSetup { .. }
            | Self::ExileTargets { .. }
            | Self::Bolster { .. }
            | Self::ChooseMana { .. }
            | Self::DiscardHands { .. }
            | Self::SearchNamedLibraryOrGraveyard { .. }
            | Self::ProhibitNextUntap { .. }
            | Self::Exploit
            | Self::TemptWithTheRing
            | Self::AcquireMonarch { .. }
            | Self::CumulativeUpkeep { .. }
            | Self::ScheduleDelayedTrigger { .. }
            | Self::CounterStackFollowup { .. }
            | Self::PlacePlayerCounters { .. }
            | Self::PlaceCountersOnSet { .. }
            | Self::Proliferate
            | Self::GainControl { .. }
            | Self::AddMana { .. }
            | Self::ChooseOption { .. }
            | Self::AddSourceTypesUntilEndOfTurn { .. }
            | Self::DeathReturnWithCounter { .. }
            | Self::Amass { .. }
            | Self::Populate
            | Self::CopyStackItem { .. }
            | Self::PhaseOutPermanent { .. }
            | Self::Goad { .. }
            | Self::Detain { .. }
            | Self::Suspect { .. }
            | Self::ManifestTop => true,
            Self::CreateToken {
                recipient,
                tapped,
                attacking,
                cleanup,
                ..
            }
            | Self::CreateTokenAmount {
                recipient,
                tapped,
                attacking,
                cleanup,
                ..
            } => {
                (TokenCreationOptions {
                    tapped: *tapped,
                    attacking: *attacking,
                    cleanup: *cleanup,
                })
                .requires_v6()
                    || recipient.as_ref().is_some_and(RecipientRef::requires_v6)
            }
            Self::CounterStackTarget { destination, .. } => {
                *destination != CounterTargetDestination::Graveyard
            }
            Self::AddCounters { kind, .. } | Self::AddSourceCounters { kind, .. } => {
                super::quantity::counter_requires_v6(*kind)
            }
            Self::Reanimate {
                entry_counter: Some(entry),
                ..
            } => super::quantity::counter_requires_v6(entry.kind),
            Self::DamageTo { recipient, .. }
            | Self::DrawFor { recipient, .. }
            | Self::GainLifeAmount { recipient, .. }
            | Self::RevealLibraryTopFor { recipient }
            | Self::ExtraTurn { recipient }
            | Self::SkipNextTurn { recipient } => recipient.requires_v6(),
            Self::DamageBatch { batch } => batch.recipients.iter().any(RecipientRef::requires_v6),
            Self::DestructionBatch { batch } => batch.recipients.requires_v6(),
            Self::LifeBatch { batch } => {
                matches!(
                    batch.losers,
                    RecipientRef::Controller
                        | RecipientRef::AnnouncedTarget { .. }
                        | RecipientRef::TargetController { .. }
                ) || batch.losers.requires_v6()
                    || match &batch.gain {
                        CompanionGain::None => false,
                        CompanionGain::Simultaneous { recipient, .. }
                        | CompanionGain::CommittedLoss { recipient } => recipient.requires_v6(),
                    }
            }
            Self::SelectFromHand { instruction } => {
                *instruction == HandSelection::PutLandTapped || instruction.requires_v6()
            }
            Self::Library { instruction } => instruction.clone().requires_v6(),
            Self::Sequence { body } => body.iter().any(Self::requires_v6),
            Self::Conditional {
                condition,
                then_body,
                else_body,
            } => {
                condition.requires_v6()
                    || then_body.iter().chain(else_body).any(Self::requires_v6)
            }
            Self::OptionalControlled { optional } => {
                matches!(optional.actor, RecipientRef::TargetController { .. })
                    || optional.actor.requires_v6()
                    || optional.body.iter().any(Self::requires_v6)
            }
            Self::ModifyTarget {
                modifier,
                condition,
                ..
            } => {
                modifier.keywords.iter().copied().any(Keyword::requires_v6)
                    || condition.as_ref().is_some_and(ObjectPredicate::requires_v6)
            }
            Self::ModifySource { modifier } => {
                modifier.keywords.iter().copied().any(Keyword::requires_v6)
            }
            Self::ModifySelection {
                predicate,
                modifier,
            } => {
                predicate.requires_v6()
                    || modifier.keywords.iter().copied().any(Keyword::requires_v6)
            }
            _ => false,
        }
    }
    /// Inspect the versioned instruction envelope before executable use.
    pub(crate) fn requires_v4(&self) -> bool {
        let has_new_operand = match self {
            Self::Sequence { .. }
            | Self::Conditional { .. }
            | Self::Library { .. }
            | Self::SelectFromHand { .. }
            | Self::ShuffleTargetIntoOwnerLibrary { .. }
            | Self::RevealLibraryTopFor { .. }
            | Self::ExtraTurn { .. }
            | Self::SkipNextTurn { .. }
            | Self::GainLifeAmount { .. }
            | Self::Reanimate { .. }
            | Self::TapTarget { .. }
            | Self::CreaturePowerDamage { .. } => true,
            Self::OptionalControlled { optional } => {
                optional.body.first().and_then(Self::target_slot).is_some()
            }
            Self::DamageTo {
                recipient: RecipientRef::Controller,
                ..
            } => true,
            Self::ModifyTarget {
                modifier,
                condition,
                ..
            } => {
                modifier.keywords.contains(&super::Keyword::Shroud)
                    || condition.as_ref().is_some_and(ObjectPredicate::requires_v4)
            }
            Self::ModifySource { modifier } => modifier.keywords.contains(&super::Keyword::Shroud),
            Self::ModifySelection {
                predicate,
                modifier,
            } => predicate.requires_v4() || modifier.keywords.contains(&super::Keyword::Shroud),
            Self::DamageBatch { batch } => batch.recipients.iter().any(requires_v4_recipient),
            Self::DestructionBatch { batch } => requires_v4_recipient(&batch.recipients),
            _ => false,
        };
        has_new_operand
            || self.amount_operands().any(|amount| {
                amount.requires_v4()
                    || matches!(amount, AmountExpr::Captured(BoundAmountRef::AnnouncedX))
            })
    }

    pub(crate) fn requires_v5(&self) -> bool {
        match self {
            Self::DrawFor { .. }
            | Self::SelectFromHand { .. }
            | Self::ShuffleTargetIntoOwnerLibrary { .. }
            | Self::RevealLibraryTopFor { .. }
            | Self::ExtraTurn { .. }
            | Self::Echo { .. }
            | Self::Regenerate { .. }
            | Self::ReanimateSourceTapped
            | Self::GrantDeclarationRestriction { .. }
            | Self::CreateTokenAttackThisCombat { .. } => true,
            Self::Library { instruction } => matches!(
                instruction,
                LibraryInstruction::Selection { .. }
                    | LibraryInstruction::Shuffle
                    | LibraryInstruction::ExileTopAndPermit { .. }
            ),
            Self::OptionalControlled { optional } => !optional.has_legacy_closed_body(),
            Self::Reanimate { entry_counter, .. } => entry_counter.is_some(),
            Self::AddCounters { kind, .. } | Self::AddSourceCounters { kind, .. } => {
                *kind == CounterKind::Page
            }
            _ => false,
        }
    }

    pub fn target_slot(&self) -> Option<usize> {
        match self {
            Self::Damage { target, .. }
            | Self::DamageAmount { target, .. }
            | Self::ReturnToHand { target }
            | Self::Destroy { target }
            | Self::Exile { target }
            | Self::ShuffleTargetIntoOwnerLibrary { target }
            | Self::Reanimate { target, .. }
            | Self::TapTarget { target }
            | Self::UntapTarget { target }
            | Self::CounterUnlessPaid { target, .. }
            | Self::Regenerate { target }
            | Self::GrantDeclarationRestriction { target, .. }
            | Self::AddCounters { target, .. }
            | Self::CounterStackTarget { target, .. }
            | Self::AttachSource { target }
            | Self::ControlledAttachmentSet { target }
            | Self::ModifyTarget { target, .. }
            | Self::MoveToOwnerLibrary { target, .. }
            | Self::ProhibitNextUntap { target, .. }
            | Self::CounterStackFollowup { target, .. }
            | Self::GainControl { target, .. }
            | Self::PhaseOutPermanent { target }
            | Self::Goad { target, .. }
            | Self::Detain { target }
            | Self::Suspect { target } => Some(usize::from(*target)),
            Self::CopyStackItem {
                source: StackCopySource::Target { slot },
                ..
            } => Some(usize::from(*slot)),
            Self::CreateTokenCopy { target, origin, .. } => match origin {
                CopySpecOrigin::Source => None,
                CopySpecOrigin::Target | CopySpecOrigin::GraveyardTarget => {
                    Some(usize::from(*target))
                }
            },
            Self::ReanimateTargets { targets, .. } | Self::ExileTargets { targets } => {
                targets.first().copied().map(usize::from)
            }
            Self::LinkedExileSetup {
                subject: LinkedExileSubject::Targets { slots },
                ..
            } => slots.first().copied().map(usize::from),
            Self::SetPublicTapState { target_player, .. } => target_player.map(usize::from),
            Self::CreateDamagePreventionShield { subject, scope, .. } => match subject {
                DamagePreventionSubject::Target { slot } => Some(usize::from(*slot)),
                _ => scope
                    .as_ref()
                    .and_then(super::prevention_scope::DamagePreventionScope::target_slot),
            },
            Self::MovePublicZoneSet {
                selection:
                    PublicZoneSelection::Filtered {
                        scope: PublicZoneSeatScope::TargetPlayer { slot },
                        ..
                    },
            } => Some(usize::from(*slot)),
            Self::Transform { target, .. } => target.map(usize::from),
            Self::Library {
                instruction: super::library::LibraryInstruction::Explore { target },
            } => target.map(usize::from),
            Self::Library {
                instruction:
                    super::library::LibraryInstruction::Mill {
                        player: super::library::MillPlayer::Target { slot },
                        ..
                    },
            } => Some(usize::from(*slot)),
            Self::ChooseCardsApnap { selection } => selection.players.announced_slot(),
            Self::OfferOptionalManaPayment { payer, .. }
            | Self::OfferOptionalPayment { payer, .. } => payer.announced_slot(),
            Self::DiscardHands { players, .. } => players.announced_slot(),
            Self::ChooseOption { player, target, .. } => {
                target.map(usize::from).or_else(|| player.announced_slot())
            }
            Self::CreateToken { recipient, .. } | Self::CreateTokenAmount { recipient, .. } => {
                recipient.as_ref().and_then(RecipientRef::announced_slot)
            }
            Self::DestructionBatch { batch } => batch.recipients.announced_slot(),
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
            | Self::AcquireMonarch { recipient }
            | Self::PlacePlayerCounters { recipient, .. } => recipient.announced_slot(),
            Self::OptionalControlled { optional } => {
                optional.body.first().and_then(Self::target_slot)
            }
            _ => None,
        }
    }

    pub fn token_definition(&self) -> Option<&CardId> {
        match self {
            Self::CreateToken { token, .. }
            | Self::CreateTokenAmount { token, .. }
            | Self::CreateTokenAttackThisCombat { token }
            | Self::CreateTokenThenAttachSource { token }
            | Self::CreateTokenFightOpponents { token } => Some(token),
            _ => None,
        }
    }

    pub fn uses_damage_source(&self) -> bool {
        match self {
            Self::Damage { .. }
            | Self::DamageAmount { .. }
            | Self::DamageTo { .. }
            | Self::DamageBatch { .. } => true,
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
            Self::Sequence { body } | Self::CounterStackFollowup { body, .. } => {
                body.iter().any(Self::uses_damage_source)
            }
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

    pub fn amount_operands(&self) -> impl Iterator<Item = &AmountExpr> {
        let (first, second) = match self {
            Self::DamageAmount { amount, .. }
            | Self::DrawAmount { amount }
            | Self::DrawEachPlayerAmount { amount }
            | Self::CreateTokenAmount { amount, .. }
            | Self::CreateTokenCopy { amount, .. }
            | Self::GainLifeAmount { amount, .. }
            | Self::ModifySelectionDynamic { amount, .. }
            | Self::CreateDamagePreventionShield {
                mode: DamagePreventionMode::Amount { amount },
                ..
            }
            | Self::AddMana { amount, .. }
            | Self::Amass { amount, .. } => (Some(amount), None),
            Self::AllocatedDamage { allocation }
                if !matches!(allocation, AllocatedDamage::MultiKickerEach { .. }) =>
            {
                (allocation.amount_operand(), None)
            }
            Self::DamageBatch { batch } => (Some(&batch.amount), None),
            Self::LifeBatch { batch } => (
                Some(&batch.amount),
                match &batch.gain {
                    CompanionGain::Simultaneous { amount, .. } => Some(amount),
                    _ => None,
                },
            ),
            _ => (None, None),
        };
        [first, second].into_iter().flatten()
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
            | Self::AcquireMonarch {
                recipient: RecipientRef::TargetController { slot },
            }
            | Self::PlacePlayerCounters {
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
            } => Some(usize::from(*slot)),
            _ => None,
        }
    }

    pub fn target_slots(&self) -> Vec<usize> {
        match self {
            Self::ReanimateTargets { targets, .. } | Self::ExileTargets { targets } => {
                targets.iter().copied().map(usize::from).collect()
            }
            Self::LinkedExileSetup {
                subject: LinkedExileSubject::Targets { slots },
                ..
            } => slots.iter().copied().map(usize::from).collect(),
            _ => self.target_slot().into_iter().collect(),
        }
    }

    pub const fn token_creation_options(&self) -> Option<TokenCreationOptions> {
        match self {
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
            _ => None,
        }
    }

    pub const fn is_attachment_op(&self) -> bool {
        matches!(
            self,
            Self::AttachSource { .. } | Self::UnattachSource | Self::ControlledAttachmentSet { .. }
        )
    }
}

fn requires_v4_recipient(recipient: &RecipientRef) -> bool {
    matches!(recipient, RecipientRef::Battlefield { predicate } if predicate.requires_v4())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::combat::declaration_rules::DeclarationRestriction;

    #[test]
    fn r19_operations_serde_and_v6_gating() {
        let remove_fate = Operation::RemoveAllCounters {
            predicate: ObjectPredicate::default(),
            counter: Some(CounterKind::Fate),
        };
        assert!(remove_fate.requires_v6());
        let json = serde_json::to_value(&remove_fate).unwrap();
        assert_eq!(json["counter"], "fate");
        assert_eq!(
            serde_json::from_value::<Operation>(json).unwrap(),
            remove_fate
        );

        let untap_source = Operation::UntapSource;
        assert!(untap_source.requires_v6());
        let json = serde_json::to_value(&untap_source).unwrap();
        assert_eq!(
            serde_json::from_value::<Operation>(json).unwrap(),
            untap_source
        );

        let self_restriction = Operation::GrantSelfDeclarationRestriction {
            restriction: DeclarationRestriction::CantBeBlocked,
        };
        assert!(self_restriction.requires_v6());
        let json = serde_json::to_value(&self_restriction).unwrap();
        assert_eq!(
            serde_json::from_value::<Operation>(json).unwrap(),
            self_restriction
        );

        let legacy_remove: Operation = serde_json::from_value(serde_json::json!({
            "op": "remove_all_counters",
            "predicate": {}
        }))
        .unwrap();
        assert!(matches!(
            legacy_remove,
            Operation::RemoveAllCounters { counter: None, .. }
        ));
    }

    #[test]
    fn counters_and_life_batch_v6_and_target_slot() {
        assert!(!Operation::AddCounters {
            target: 0,
            kind: CounterKind::PlusOnePlusOne,
            count: 1,
        }
        .requires_v6());
        assert!(!Operation::AddCounters {
            target: 0,
            kind: CounterKind::Page,
            count: 1,
        }
        .requires_v6());
        assert!(Operation::AddCounters {
            target: 0,
            kind: CounterKind::Oil,
            count: 1,
        }
        .requires_v6());
        assert!(Operation::AddSourceCounters {
            kind: CounterKind::Shield,
            count: 1,
        }
        .requires_v6());
        assert!(Operation::Reanimate {
            target: 0,
            entry_counter: Some(EntryCounterOperand {
                kind: CounterKind::Finality,
                count: 1,
                required_type: CardType::Creature,
            }),
        }
        .requires_v6());
        assert!(!Operation::Reanimate {
            target: 0,
            entry_counter: Some(EntryCounterOperand {
                kind: CounterKind::Page,
                count: 1,
                required_type: CardType::Creature,
            }),
        }
        .requires_v6());

        let targeted_life = Operation::LifeBatch {
            batch: LifeBatch {
                amount: AmountExpr::Fixed(3),
                losers: RecipientRef::AnnouncedTarget { slot: 1 },
                gain: CompanionGain::None,
            },
        };
        assert!(targeted_life.requires_v6());
        assert_eq!(targeted_life.target_slot(), Some(1));

        let opp_life = Operation::LifeBatch {
            batch: LifeBatch {
                amount: AmountExpr::Fixed(3),
                losers: RecipientRef::Opponents,
                gain: CompanionGain::None,
            },
        };
        assert!(!opp_life.requires_v6());
        assert_eq!(opp_life.target_slot(), None);
    }

    #[test]
    fn widened_operations_serde_backcompat_v6_and_validation() {
        let legacy_token: Operation = serde_json::from_value(serde_json::json!({
            "op": "create_token",
            "token": "tok-1",
            "count": 2
        }))
        .unwrap();
        assert!(!legacy_token.requires_v6());
        assert!(legacy_token.validate().is_ok());

        let tapped_cleanup = Operation::CreateToken {
            token: "tok-1".into(),
            count: 1,
            recipient: None,
            tapped: true,
            attacking: true,
            cleanup: Some(TokenCleanup::SacrificeAtEndStep),
        };
        assert!(tapped_cleanup.requires_v6());
        assert!(tapped_cleanup.validate().is_ok());
        assert_eq!(
            serde_json::from_value::<Operation>(serde_json::to_value(&tapped_cleanup).unwrap())
                .unwrap(),
            tapped_cleanup
        );

        let copy = Operation::CreateTokenCopy {
            target: 0,
            amount: AmountExpr::Fixed(1),
            recipient: Some(RecipientRef::TargetController { slot: 0 }),
            tapped: false,
            attacking: false,
            cleanup: Some(TokenCleanup::ExileAtEndStep),
            origin: CopySpecOrigin::Target,
            copy_exception: None,
            temporary_keywords: Vec::new(),
            keyword_duration: None,
        };
        assert!(copy.requires_v6());
        assert_eq!(copy.target_slot(), Some(0));
        assert_eq!(copy.target_controller_slot(), Some(0));
        assert!(copy.validate().is_ok());

        let source_copy = Operation::CreateTokenCopy {
            target: 0,
            amount: AmountExpr::Fixed(1),
            recipient: Some(RecipientRef::Controller),
            tapped: false,
            attacking: false,
            cleanup: None,
            origin: CopySpecOrigin::Source,
            copy_exception: None,
            temporary_keywords: Vec::new(),
            keyword_duration: None,
        };
        assert!(source_copy.requires_v6());
        assert_eq!(source_copy.target_slot(), None);
        assert!(source_copy.validate().is_ok());
        assert_eq!(
            serde_json::from_value::<Operation>(serde_json::to_value(&source_copy).unwrap())
                .unwrap(),
            source_copy
        );

        let reanimate_multi = Operation::ReanimateTargets {
            targets: vec![0, 1],
            tapped: true,
            entry_counter: Some(EntryCounterOperand {
                kind: CounterKind::Finality,
                count: 1,
                required_type: CardType::Creature,
            }),
        };
        assert!(reanimate_multi.requires_v6());
        assert_eq!(reanimate_multi.target_slot(), Some(0));
        assert!(reanimate_multi.validate().is_ok());
        assert!(Operation::ReanimateTargets {
            targets: vec![0, 0],
            tapped: false,
            entry_counter: None,
        }
        .validate()
        .is_err());
        assert!(Operation::ReanimateTargets {
            targets: Vec::new(),
            tapped: false,
            entry_counter: None,
        }
        .validate()
        .is_err());

        let linked_return = Operation::ReturnLinkedExiled {
            lifetime: ExileLinkLifetime::ReturnOnSourceDeparture,
            destination: LinkedReturnDestination::BattlefieldOwner,
            tapped: false,
            delayed_next_end_step: false,
        };
        assert!(linked_return.requires_v6());
        assert!(linked_return.validate().is_ok());
        assert!(Operation::ReturnLinkedExiled {
            lifetime: ExileLinkLifetime::LinkedSourceEffect,
            destination: LinkedReturnDestination::Hand,
            tapped: true,
            delayed_next_end_step: false,
        }
        .validate()
        .is_err());
        assert!(Operation::ReturnLinkedExiled {
            lifetime: ExileLinkLifetime::ReturnOnSourceDeparture,
            destination: LinkedReturnDestination::BattlefieldOwner,
            tapped: false,
            delayed_next_end_step: true,
        }
        .validate()
        .is_err());
        assert!(Operation::ReturnLinkedExiled {
            lifetime: ExileLinkLifetime::LinkedSourceEffect,
            destination: LinkedReturnDestination::Hand,
            tapped: false,
            delayed_next_end_step: true,
        }
        .validate()
        .is_err());
        assert!(Operation::ReturnLinkedExiled {
            lifetime: ExileLinkLifetime::LinkedSourceEffect,
            destination: LinkedReturnDestination::BattlefieldOwner,
            tapped: false,
            delayed_next_end_step: true,
        }
        .validate()
        .is_ok());

        let transform = Operation::Transform { target: Some(1) };
        assert!(transform.requires_v6());
        assert_eq!(transform.target_slot(), Some(1));
        assert!(transform.validate().is_ok());

        // Madness {0} is rules-legal (CR 702.35).
        let madness_zero = Operation::MadnessCastChoice {
            mana: ManaCost {
                generic: 0,
                colored: [0; 6],
            },
        };
        assert!(madness_zero.requires_v6());
        assert!(madness_zero.validate().is_ok());

        // Optional mana payment requires a non-zero cost and at least one non-empty branch.
        let payment = Operation::OfferOptionalManaPayment {
            payer: RecipientRef::Controller,
            price: ManaCost {
                generic: 1,
                colored: [0; 6],
            },
            then_body: vec![Operation::Draw { amount: 1 }],
            else_body: Vec::new(),
        };
        assert!(payment.requires_v6());
        assert!(payment.validate().is_ok());
        assert!(Operation::OfferOptionalManaPayment {
            payer: RecipientRef::Controller,
            price: ManaCost {
                generic: 1,
                colored: [0; 6],
            },
            then_body: Vec::new(),
            else_body: vec![Operation::SacrificeSource],
        }
        .validate()
        .is_ok());
        assert!(Operation::OfferOptionalManaPayment {
            payer: RecipientRef::Controller,
            price: ManaCost {
                generic: 0,
                colored: [0; 6],
            },
            then_body: vec![Operation::Draw { amount: 1 }],
            else_body: Vec::new(),
        }
        .validate()
        .is_err());
        let empty_mana_payment_err = Operation::OfferOptionalManaPayment {
            payer: RecipientRef::Controller,
            price: ManaCost {
                generic: 1,
                colored: [0; 6],
            },
            then_body: Vec::new(),
            else_body: Vec::new(),
        }
        .validate()
        .unwrap_err();
        assert_eq!(
            empty_mana_payment_err.detail,
            "optional mana payment requires a non-empty then or else body"
        );

        // Optional non-mana payment requires at least one non-empty branch.
        assert!(Operation::OfferOptionalPayment {
            payer: RecipientRef::Controller,
            cost: OptionalPaymentCost::PayLife { amount: 2 },
            then_body: Vec::new(),
            else_body: vec![Operation::SacrificeSource],
        }
        .validate()
        .is_ok());
        assert!(Operation::OfferOptionalPayment {
            payer: RecipientRef::Controller,
            cost: OptionalPaymentCost::PayLife { amount: 2 },
            then_body: vec![Operation::Draw { amount: 1 }],
            else_body: Vec::new(),
        }
        .validate()
        .is_ok());
        let empty_optional_payment_err = Operation::OfferOptionalPayment {
            payer: RecipientRef::Controller,
            cost: OptionalPaymentCost::PayLife { amount: 2 },
            then_body: Vec::new(),
            else_body: Vec::new(),
        }
        .validate()
        .unwrap_err();
        assert_eq!(
            empty_optional_payment_err.detail,
            "optional payment requires a non-empty then or else body"
        );

        // Conditional propagates v6 requirement from PriorZonePermanentCard.
        let v6_cond = Operation::Conditional {
            condition: EffectCondition::PriorZonePermanentCard {
                slot: 0,
                origin: crate::game::state::Zone::Graveyard,
            },
            then_body: vec![Operation::GainLife { amount: 1 }],
            else_body: Vec::new(),
        };
        assert!(v6_cond.requires_v6());
        assert!(v6_cond.validate().is_ok());

        // UnattachSource (ReconfigureUnattach) is v6-only, untargeted, and attachment-classified.
        let unattach = Operation::UnattachSource;
        assert!(unattach.requires_v6());
        assert!(unattach.validate().is_ok());
        assert!(unattach.is_attachment_op());
        assert_eq!(unattach.target_slot(), None);
        assert_eq!(
            serde_json::from_value::<Operation>(serde_json::to_value(&unattach).unwrap()).unwrap(),
            unattach
        );

        // TokenCreationOptions helpers and strict recipient/attacking validation.
        assert_eq!(
            tapped_cleanup.token_creation_options(),
            Some(TokenCreationOptions {
                tapped: true,
                attacking: true,
                cleanup: Some(TokenCleanup::SacrificeAtEndStep),
            })
        );
        assert!(TokenCleanup::SacrificeAtEndStep.is_end_step());
        assert!(TokenCleanup::SacrificeAtEndStep.is_sacrifice());
        assert!(TokenCleanup::ExileAtEndOfCombat.is_end_of_combat());
        assert!(TokenCleanup::ExileAtEndOfCombat.is_exile());
        assert!(Operation::CreateToken {
            token: "tok-1".into(),
            count: 1,
            recipient: Some(RecipientRef::TargetController { slot: 0 }),
            tapped: false,
            attacking: true,
            cleanup: None,
        }
        .validate()
        .is_err());
        assert!(Operation::CreateToken {
            token: "tok-1".into(),
            count: 1,
            recipient: Some(RecipientRef::DeclaredAttack),
            tapped: false,
            attacking: false,
            cleanup: None,
        }
        .validate()
        .is_err());
        assert!(Operation::CreateToken {
            token: "tok-1".into(),
            count: 1,
            recipient: Some(RecipientRef::Controller),
            tapped: false,
            attacking: true,
            cleanup: None,
        }
        .validate()
        .is_ok());

        // Optional mana payment rejects non-player payer and exposes target_controller_slot.
        assert!(Operation::OfferOptionalManaPayment {
            payer: RecipientRef::DeclaredAttack,
            price: ManaCost {
                generic: 1,
                colored: [0; 6],
            },
            then_body: vec![Operation::Draw { amount: 1 }],
            else_body: Vec::new(),
        }
        .validate()
        .is_err());
        let tc_payment = Operation::OfferOptionalManaPayment {
            payer: RecipientRef::TargetController { slot: 1 },
            price: ManaCost {
                generic: 2,
                colored: [0; 6],
            },
            then_body: vec![Operation::Draw { amount: 1 }],
            else_body: Vec::new(),
        };
        assert_eq!(tc_payment.target_slot(), Some(1));
        assert_eq!(tc_payment.target_controller_slot(), Some(1));

        // Multi-target slots and Sequence v6 propagation.
        assert_eq!(reanimate_multi.target_slots(), vec![0, 1]);
        assert!(Operation::Sequence {
            body: vec![Operation::UnattachSource],
        }
        .requires_v6());
        assert!(LinkedReturnDestination::BattlefieldOwner.is_battlefield());
        assert!(LinkedReturnDestination::BattlefieldOwner.returns_to_owner());
        assert!(!LinkedReturnDestination::BattlefieldController.returns_to_owner());
        assert_eq!(
            LinkedReturnDestination::Hand.zone(),
            crate::game::state::Zone::Hand
        );

        // deny_unknown_fields rejects unexpected keys on Operation struct variants.
        // Note: serde ignores unknown fields on unit variants inside internally tagged enums
        // (`#[serde(tag = "op")]`); `UnattachSource` is referenced across 7 other files so it
        // remains a unit variant here.
        assert!(serde_json::from_value::<Operation>(serde_json::json!({
            "op": "draw",
            "amount": 1,
            "extra": true
        }))
        .is_err());
        assert!(serde_json::from_value::<Operation>(serde_json::json!({
            "op": "unattach_source",
            "extra": true
        }))
        .is_ok());
    }

    #[test]
    fn v6_named_counter_kinds_roundtrip_name_and_for_name() {
        let cases = [
            (CounterKind::Intervention, "intervention"),
            (CounterKind::Hour, "hour"),
            (CounterKind::Doom, "doom"),
            (CounterKind::Resonance, "resonance"),
            (CounterKind::Omen, "omen"),
            (CounterKind::Ore, "ore"),
            (CounterKind::Task, "task"),
            (CounterKind::Reprieve, "reprieve"),
            (CounterKind::Soul, "soul"),
            (CounterKind::Mining, "mining"),
            (CounterKind::Film, "film"),
            (CounterKind::Javelin, "javelin"),
            (CounterKind::Growth, "growth"),
            (CounterKind::Polyp, "polyp"),
            (CounterKind::Brick, "brick"),
            (CounterKind::Arrowhead, "arrowhead"),
            (CounterKind::Sleight, "sleight"),
            (CounterKind::Shell, "shell"),
            (CounterKind::Credit, "credit"),
            (CounterKind::Net, "net"),
            (CounterKind::Cage, "cage"),
            (CounterKind::Dream, "dream"),
            (CounterKind::Wish, "wish"),
            (CounterKind::Healing, "healing"),
            (CounterKind::Tide, "tide"),
            (CounterKind::Fade, "fade"),
        ];
        assert_eq!(cases.len(), 26);
        for (kind, name) in cases {
            assert_eq!(kind.name(), name);
            assert_eq!(CounterKind::for_name(name), Some(kind));
            assert!(crate::game::artifacts::quantity::counter_requires_v6(kind));
        }
    }

    #[test]
    fn wave7m_named_counter_kinds_roundtrip_name_for_name_and_serde() {
        let cases = [
            (CounterKind::Depletion, "depletion"),
            (CounterKind::Slumber, "slumber"),
            (CounterKind::Coin, "coin"),
            (CounterKind::Bounty, "bounty"),
            (CounterKind::Slime, "slime"),
        ];
        for (kind, name) in cases {
            assert_eq!(kind.name(), name);
            assert_eq!(CounterKind::for_name(name), Some(kind));
            assert!(crate::game::artifacts::quantity::counter_requires_v6(kind));
            let json = serde_json::to_value(kind).unwrap();
            assert_eq!(json, serde_json::Value::String(name.to_string()));
            assert_eq!(serde_json::from_value::<CounterKind>(json).unwrap(), kind);
        }
    }

    #[test]
    fn wave4_operations_serde_v6_and_validation() {
        let roundtrip = |op: Operation| {
            assert!(op.requires_v6());
            assert!(op.validate().is_ok(), "expected valid op: {op:?}");
            let json = serde_json::to_value(&op).unwrap();
            assert_eq!(serde_json::from_value::<Operation>(json).unwrap(), op);
        };

        let modifier = Modifier {
            power: 1,
            toughness: 1,
            keywords: Vec::new(),
        };
        let one_mana = ManaCost {
            generic: 1,
            colored: [0; 6],
        };
        let battlefield_predicate = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            ..ObjectPredicate::default()
        };

        for op in [
            Operation::SacrificeSource,
            Operation::ReturnSourceToHand,
            Operation::ModifyBoundAttacker {
                modifier: modifier.clone(),
            },
            Operation::ModifyOtherDeclaredAttackers { modifier },
            Operation::ModifySourcePerDistinctDefendingPlayer,
            Operation::ModifySourcePerExtraBlocker { amount: 2 },
            Operation::OfferOptionalPayment {
                payer: RecipientRef::TargetController { slot: 1 },
                cost: OptionalPaymentCost::PayLife { amount: 2 },
                then_body: vec![Operation::Draw { amount: 1 }],
                else_body: Vec::new(),
            },
            Operation::SetPublicTapState {
                predicate: battlefield_predicate.clone(),
                tapped: true,
                exclude_source: true,
                target_player: Some(0),
            },
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Target { slot: 0 },
                mode: DamagePreventionMode::Amount {
                    amount: AmountExpr::Fixed(3),
                },
                damage_kind: DamagePreventionKind::Combat,
                application_group: Some("stack:1".into()),
                scope: None,
            },
            Operation::MoveToOwnerLibrary {
                target: 0,
                position: LibraryPosition::FromTop(2),
            },
            Operation::MoveSourceToOwnerZone {
                destination: Zone::Library,
                position: Some(LibraryPosition::Top),
            },
            Operation::LinkedExileSetup {
                lifetime: ExileLinkLifetime::ReturnOnSourceDeparture,
                subject: LinkedExileSubject::Targets { slots: vec![0, 1] },
            },
            Operation::ExileTargets {
                targets: vec![0, 1],
            },
            Operation::Bolster { amount: 2 },
            Operation::ChooseMana {
                amount: 1,
                combination: false,
                colors: [true, true, false, false, false],
            },
            Operation::DiscardHands {
                players: RecipientRef::AllPlayers,
                random_count: Some(2),
            },
            Operation::SearchNamedLibraryOrGraveyard {
                name: "Example".into(),
                optional: true,
            },
            Operation::ProhibitNextUntap {
                target: 0,
                steps: 1,
            },
            Operation::Exploit,
            Operation::TemptWithTheRing,
            Operation::AcquireMonarch {
                recipient: RecipientRef::Controller,
            },
            Operation::CumulativeUpkeep {
                cost_per_counter: one_mana,
            },
            Operation::ScheduleDelayedTrigger {
                timing: DelayedScheduleTiming::NextEndStep,
                ability_id: "delayed_1".into(),
                bind_source: true,
            },
            Operation::CounterStackFollowup {
                target: 0,
                body: vec![Operation::Damage {
                    amount: 2,
                    target: 0,
                }],
                destination: CounterTargetDestination::Graveyard,
            },
            Operation::PlacePlayerCounters {
                recipient: RecipientRef::Opponents,
                counter: PlayerCounterName::poison(),
                amount: 1,
            },
            Operation::PlaceCountersOnSet {
                predicate: battlefield_predicate.clone(),
                kind: CounterKind::PlusOnePlusOne,
                count: 1,
            },
            Operation::Proliferate,
            Operation::DrawAmount {
                amount: AmountExpr::Fixed(2),
            },
            Operation::DrawEachPlayerAmount {
                amount: AmountExpr::Fixed(1),
            },
            Operation::GainControl {
                target: 0,
                duration: Duration::UntilEndOfTurn,
                source_bound: false,
            },
            Operation::AddMana {
                color: ManaColor::Green,
                amount: AmountExpr::Fixed(2),
                retain_until: ManaRetention::EndOfTurn,
                spend_restriction: Some(ManaSpendRestriction::NonartifactSpellProhibited),
                recipient: None,
            },
            Operation::MovePublicZoneSet {
                selection: PublicZoneSelection::Filtered {
                    origin: Zone::Battlefield,
                    destination: Zone::Hand,
                    axis: PublicZoneRelationAxis::Controller,
                    scope: PublicZoneSeatScope::TargetPlayer { slot: 0 },
                    exclude_source: true,
                    predicate: battlefield_predicate.clone(),
                },
            },
            Operation::ChooseOption {
                player: RecipientRef::Controller,
                options: vec![vec![Operation::Draw { amount: 1 }]],
                target: Some(0),
            },
        ] {
            roundtrip(op);
        }

        // Key negative validations and helper dispatch checks.
        assert!(Operation::CreateDamagePreventionShield {
            subject: DamagePreventionSubject::Any,
            mode: DamagePreventionMode::Amount {
                amount: AmountExpr::Fixed(1),
            },
            damage_kind: DamagePreventionKind::Any,
            application_group: None,
            scope: None,
        }
        .validate()
        .is_err());
        assert!(Operation::MoveSourceToOwnerZone {
            destination: Zone::Hand,
            position: Some(LibraryPosition::Top),
        }
        .validate()
        .is_err());
        assert!(Operation::MoveSourceToOwnerZone {
            destination: Zone::Exile,
            position: None,
        }
        .validate()
        .is_ok());
        assert!(Operation::MoveSourceToOwnerZone {
            destination: Zone::Graveyard,
            position: None,
        }
        .validate()
        .is_ok());
        assert!(Operation::MoveSourceToOwnerZone {
            destination: Zone::Exile,
            position: Some(LibraryPosition::Top),
        }
        .validate()
        .is_err());
        assert!(Operation::DrawAmount {
            amount: AmountExpr::Fixed(0),
        }
        .validate()
        .is_err());
        assert!(Operation::DrawEachPlayerAmount {
            amount: AmountExpr::Fixed(0),
        }
        .validate()
        .is_err());
        assert!(Operation::GainControl {
            target: 0,
            duration: Duration::UntilEndOfTurn,
            source_bound: true,
        }
        .validate()
        .is_err());
        assert!(Operation::MovePublicZoneSet {
            selection: PublicZoneSelection::Filtered {
                origin: Zone::Graveyard,
                destination: Zone::Exile,
                axis: PublicZoneRelationAxis::Owner,
                scope: PublicZoneSeatScope::Any,
                exclude_source: true,
                predicate: ObjectPredicate::default(),
            },
        }
        .validate()
        .is_err());
        assert!(Operation::CounterStackFollowup {
            target: 0,
            body: vec![Operation::Damage {
                amount: 1,
                target: 0,
            }],
            destination: CounterTargetDestination::Graveyard,
        }
        .uses_damage_source());
        assert_eq!(
            Operation::LinkedExileSetup {
                lifetime: ExileLinkLifetime::LinkedSourceEffect,
                subject: LinkedExileSubject::Targets { slots: vec![0, 2] },
            }
            .target_slots(),
            vec![0, 2]
        );
        assert_eq!(
            Operation::OfferOptionalPayment {
                payer: RecipientRef::TargetController { slot: 1 },
                cost: OptionalPaymentCost::SacrificeSource,
                then_body: vec![Operation::Draw { amount: 1 }],
                else_body: Vec::new(),
            }
            .target_controller_slot(),
            Some(1)
        );
        assert_eq!(
            Operation::AddMana {
                color: ManaColor::Green,
                amount: AmountExpr::Fixed(2),
                retain_until: ManaRetention::EndOfStep,
                spend_restriction: None,
                recipient: None,
            }
            .amount_operands()
            .count(),
            1
        );
        let legacy_public: Operation = serde_json::from_value(serde_json::json!({
            "op": "move_public_zone_set",
            "selection": "battlefield_creatures_to_hand"
        }))
        .unwrap();
        assert_eq!(
            legacy_public,
            Operation::MovePublicZoneSet {
                selection: PublicZoneSelection::BattlefieldCreaturesToHand,
            }
        );
    }

    #[test]
    fn add_source_types_until_end_of_turn_serde_v6_and_validation() {
        let op = Operation::AddSourceTypesUntilEndOfTurn {
            types: vec![CardType::Artifact, CardType::Creature],
        };
        assert!(op.requires_v6());
        assert!(!op.requires_v4());
        assert!(!op.requires_v5());
        assert_eq!(op.target_slot(), None);
        assert!(!op.uses_damage_source());
        assert!(op.validate().is_ok());

        let json = serde_json::to_value(&op).unwrap();
        assert_eq!(json["op"], "add_source_types_until_end_of_turn");
        assert_eq!(serde_json::from_value::<Operation>(json).unwrap(), op);

        assert!(Operation::AddSourceTypesUntilEndOfTurn { types: Vec::new() }
            .validate()
            .is_err());
        assert!(Operation::AddSourceTypesUntilEndOfTurn {
            types: vec![CardType::Creature, CardType::Creature],
        }
        .validate()
        .is_err());
    }

    #[test]
    fn copy_stack_item_and_phase_out_permanent_serde_v6_and_targets() {
        let copy_targeted = Operation::CopyStackItem {
            source: StackCopySource::Target { slot: 1 },
            target_mode: StackCopyTargetMode::Retarget,
        };
        assert!(copy_targeted.requires_v6());
        assert!(!copy_targeted.requires_v4());
        assert!(!copy_targeted.requires_v5());
        assert_eq!(copy_targeted.target_slot(), Some(1));
        assert_eq!(copy_targeted.target_slots(), vec![1]);
        assert!(!copy_targeted.uses_damage_source());
        assert!(copy_targeted.validate().is_ok());
        assert!(StackCopyTargetMode::Retarget.is_default());
        assert!(!StackCopyTargetMode::RetainTargetsOnly.is_default());

        let json = serde_json::to_value(&copy_targeted).unwrap();
        assert_eq!(json["op"], "copy_stack_item");
        assert!(json.get("target_mode").is_none());
        assert_eq!(serde_json::from_value::<Operation>(json).unwrap(), copy_targeted);

        let copy_event = Operation::CopyStackItem {
            source: StackCopySource::EventSpellCopySource,
            target_mode: StackCopyTargetMode::RetainTargetsOnly,
        };
        assert!(copy_event.requires_v6());
        assert_eq!(copy_event.target_slot(), None);
        assert!(copy_event.target_slots().is_empty());
        assert!(copy_event.validate().is_ok());
        let json = serde_json::to_value(&copy_event).unwrap();
        assert_eq!(json["target_mode"], "retain_targets_only");
        assert_eq!(serde_json::from_value::<Operation>(json).unwrap(), copy_event);

        for source in [
            StackCopySource::ActivationCopySource,
            StackCopySource::DeclaredAttackCopySource,
        ] {
            let op = Operation::CopyStackItem {
                source,
                target_mode: StackCopyTargetMode::Retarget,
            };
            assert!(op.requires_v6());
            assert_eq!(op.target_slot(), None);
            assert!(op.validate().is_ok());
            assert_eq!(
                serde_json::from_value::<Operation>(serde_json::to_value(&op).unwrap()).unwrap(),
                op
            );
        }

        let phase_out = Operation::PhaseOutPermanent { target: 2 };
        assert!(phase_out.requires_v6());
        assert!(!phase_out.requires_v4());
        assert!(!phase_out.requires_v5());
        assert_eq!(phase_out.target_slot(), Some(2));
        assert_eq!(phase_out.target_slots(), vec![2]);
        assert!(!phase_out.uses_damage_source());
        assert!(phase_out.validate().is_ok());
        let json = serde_json::to_value(&phase_out).unwrap();
        assert_eq!(json["op"], "phase_out_permanent");
        assert_eq!(serde_json::from_value::<Operation>(json).unwrap(), phase_out);

        assert!(serde_json::from_value::<Operation>(serde_json::json!({
            "op": "copy_stack_item",
            "source": { "target": { "slot": 0, "extra": true } }
        }))
        .is_err());
        assert!(serde_json::from_value::<Operation>(serde_json::json!({
            "op": "phase_out_permanent",
            "target": 0,
            "extra": true
        }))
        .is_err());
    }

    #[test]
    fn goad_detain_suspect_manifest_top_serde_v6_and_targets() {
        let goad_default = Operation::Goad {
            target: 0,
            rest_of_game: false,
        };
        assert!(goad_default.requires_v6());
        assert!(!goad_default.requires_v4());
        assert!(!goad_default.requires_v5());
        assert_eq!(goad_default.target_slot(), Some(0));
        assert_eq!(goad_default.target_slots(), vec![0]);
        assert!(!goad_default.uses_damage_source());
        assert!(goad_default.validate().is_ok());

        let json = serde_json::to_value(&goad_default).unwrap();
        assert_eq!(json["op"], "goad");
        assert!(json.get("rest_of_game").is_none());
        assert_eq!(serde_json::from_value::<Operation>(json).unwrap(), goad_default);

        let goad_perm = Operation::Goad {
            target: 1,
            rest_of_game: true,
        };
        assert!(goad_perm.requires_v6());
        assert_eq!(goad_perm.target_slot(), Some(1));
        assert!(goad_perm.validate().is_ok());
        let json = serde_json::to_value(&goad_perm).unwrap();
        assert_eq!(json["rest_of_game"], true);
        assert_eq!(serde_json::from_value::<Operation>(json).unwrap(), goad_perm);

        for (op, op_name, target) in [
            (Operation::Detain { target: 2 }, "detain", 2),
            (Operation::Suspect { target: 3 }, "suspect", 3),
        ] {
            assert!(op.requires_v6());
            assert!(!op.requires_v4());
            assert!(!op.requires_v5());
            assert_eq!(op.target_slot(), Some(target));
            assert_eq!(op.target_slots(), vec![target]);
            assert!(!op.uses_damage_source());
            assert!(op.validate().is_ok());
            let json = serde_json::to_value(&op).unwrap();
            assert_eq!(json["op"], op_name);
            assert_eq!(serde_json::from_value::<Operation>(json).unwrap(), op);
        }

        let manifest = Operation::ManifestTop;
        assert!(manifest.requires_v6());
        assert!(!manifest.requires_v4());
        assert!(!manifest.requires_v5());
        assert_eq!(manifest.target_slot(), None);
        assert!(manifest.target_slots().is_empty());
        assert!(!manifest.uses_damage_source());
        assert!(manifest.validate().is_ok());
        let json = serde_json::to_value(&manifest).unwrap();
        assert_eq!(json["op"], "manifest_top");
        assert_eq!(serde_json::from_value::<Operation>(json).unwrap(), manifest);

        for bad in [
            serde_json::json!({ "op": "goad", "target": 0, "extra": true }),
            serde_json::json!({ "op": "detain", "target": 0, "extra": true }),
            serde_json::json!({ "op": "suspect", "target": 0, "extra": true }),
        ] {
            assert!(serde_json::from_value::<Operation>(bad).is_err());
        }
    }

    #[test]
    fn life_batch_target_controller_requires_v6_and_exposes_target_slots() {
        let tc_life = Operation::LifeBatch {
            batch: LifeBatch {
                amount: AmountExpr::Fixed(2),
                losers: RecipientRef::TargetController { slot: 0 },
                gain: CompanionGain::None,
            },
        };
        assert!(tc_life.requires_v6());
        assert!(!tc_life.requires_v4());
        assert!(!tc_life.requires_v5());
        assert_eq!(tc_life.target_slot(), Some(0));
        assert_eq!(tc_life.target_slots(), vec![0]);
        assert_eq!(tc_life.target_controller_slot(), Some(0));
        assert!(tc_life.validate().is_ok());

        let tc_life_drain = Operation::LifeBatch {
            batch: LifeBatch {
                amount: AmountExpr::Fixed(3),
                losers: RecipientRef::TargetController { slot: 2 },
                gain: CompanionGain::Simultaneous {
                    amount: AmountExpr::Fixed(3),
                    recipient: RecipientRef::Controller,
                },
            },
        };
        assert!(tc_life_drain.requires_v6());
        assert_eq!(tc_life_drain.target_slot(), Some(2));
        assert_eq!(tc_life_drain.target_slots(), vec![2]);
        assert_eq!(tc_life_drain.target_controller_slot(), Some(2));
        assert!(tc_life_drain.validate().is_ok());

        let announced_life = Operation::LifeBatch {
            batch: LifeBatch {
                amount: AmountExpr::Fixed(3),
                losers: RecipientRef::AnnouncedTarget { slot: 1 },
                gain: CompanionGain::None,
            },
        };
        assert!(announced_life.requires_v6());
        assert_eq!(announced_life.target_slot(), Some(1));
        assert_eq!(announced_life.target_controller_slot(), None);

        let opp_life = Operation::LifeBatch {
            batch: LifeBatch {
                amount: AmountExpr::Fixed(3),
                losers: RecipientRef::Opponents,
                gain: CompanionGain::None,
            },
        };
        assert!(!opp_life.requires_v6());
        assert_eq!(opp_life.target_slot(), None);
        assert_eq!(opp_life.target_controller_slot(), None);
    }
}
