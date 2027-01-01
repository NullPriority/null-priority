//! Closed operands for the one native instruction executor.

use crate::game::artifacts::entry::BasicLandType;
use super::action_targets::{
    TargetGroup, TargetRequirement, is_false, validate_battlefield_predicate, validate_positive_u32,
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
use crate::game::combat::creature_damage::{CreatureDamageMode, PowerDamageParticipant};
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
            | RecipientRef::ContextPlayer
            | RecipientRef::OccurrenceController
            | RecipientRef::ContextPlayerOpponents
            | RecipientRef::BattlefieldControllers { .. }
            | RecipientRef::DeclaredAttack
            | RecipientRef::AttackingPlayer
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

fn one_entry_counter() -> u32 {
    1
}

fn is_one_entry_counter(count: &u32) -> bool {
    *count == one_entry_counter()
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
    Divinity,
    PlusTwoPlusTwo,
    Corpse,
    PlusOnePlusZero,
    Fire,
    Strife,
    Feather,
    Ki,
    Book,
    PlusZeroPlusOne,
    MinusZeroMinusOne,
    Hoofprint,
    Suspect,
    Unity,
    Petal,
    Burden,
    Rev,
    Acorn,
    Incubation,
    Vitality,
    Foreshadow,
    Carrion,
    Stash,
    Nest,
    Blessing,
    Crystal,
    Pressure,
    Gold,
    Devotion,
    Fuse,
    Palliation,
    Gem,
    Feeding,
    Scream,
    Study,
    Enlightened,
    MinusTwoMinusTwo,
    Supply,
    Story,
    Blight,
    Point,
    Revival,
    Loot,
    Fellowship,
    Plague,
    Tower,
    Soot,
    Landmark,
    Descent,
    Ribbon,
    Night,
    Invitation,
    PlusOnePlusTwo,
    Chorus,
    Muster,
    Shadow,
    Knowledge,
    Rally,
    Exalted,
    Hone,
    MinusZeroMinusTwo,
    Decayed,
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
            Self::Divinity => "divinity",
            Self::PlusTwoPlusTwo => "+2/+2",
            Self::Corpse => "corpse",
            Self::PlusOnePlusZero => "+1/+0",
            Self::Fire => "fire",
            Self::Strife => "strife",
            Self::Feather => "feather",
            Self::Ki => "ki",
            Self::Book => "book",
            Self::PlusZeroPlusOne => "+0/+1",
            Self::MinusZeroMinusOne => "-0/-1",
            Self::Hoofprint => "hoofprint",
            Self::Suspect => "suspect",
            Self::Unity => "unity",
            Self::Petal => "petal",
            Self::Burden => "burden",
            Self::Rev => "rev",
            Self::Acorn => "acorn",
            Self::Incubation => "incubation",
            Self::Vitality => "vitality",
            Self::Foreshadow => "foreshadow",
            Self::Carrion => "carrion",
            Self::Stash => "stash",
            Self::Nest => "nest",
            Self::Blessing => "blessing",
            Self::Crystal => "crystal",
            Self::Pressure => "pressure",
            Self::Gold => "gold",
            Self::Devotion => "devotion",
            Self::Fuse => "fuse",
            Self::Palliation => "palliation",
            Self::Gem => "gem",
            Self::Feeding => "feeding",
            Self::Scream => "scream",
            Self::Study => "study",
            Self::Enlightened => "enlightened",
            Self::MinusTwoMinusTwo => "-2/-2",
            Self::Supply => "supply",
            Self::Story => "story",
            Self::Blight => "blight",
            Self::Point => "point",
            Self::Revival => "revival",
            Self::Loot => "loot",
            Self::Fellowship => "fellowship",
            Self::Plague => "plague",
            Self::Tower => "tower",
            Self::Soot => "soot",
            Self::Landmark => "landmark",
            Self::Descent => "descent",
            Self::Ribbon => "ribbon",
            Self::Night => "night",
            Self::Invitation => "invitation",
            Self::PlusOnePlusTwo => "+1/+2",
            Self::Chorus => "chorus",
            Self::Muster => "muster",
            Self::Shadow => "shadow",
            Self::Knowledge => "knowledge",
            Self::Rally => "rally",
            Self::Exalted => "exalted",
            Self::Hone => "hone",
            Self::MinusZeroMinusTwo => "-0/-2",
            Self::Decayed => "decayed",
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
            "divinity" => Some(Self::Divinity),
            "+2/+2" => Some(Self::PlusTwoPlusTwo),
            "corpse" => Some(Self::Corpse),
            "+1/+0" => Some(Self::PlusOnePlusZero),
            "fire" => Some(Self::Fire),
            "strife" => Some(Self::Strife),
            "feather" => Some(Self::Feather),
            "ki" => Some(Self::Ki),
            "book" => Some(Self::Book),
            "+0/+1" => Some(Self::PlusZeroPlusOne),
            "-0/-1" => Some(Self::MinusZeroMinusOne),
            "hoofprint" => Some(Self::Hoofprint),
            "suspect" => Some(Self::Suspect),
            "unity" => Some(Self::Unity),
            "petal" => Some(Self::Petal),
            "burden" => Some(Self::Burden),
            "rev" => Some(Self::Rev),
            "acorn" => Some(Self::Acorn),
            "incubation" => Some(Self::Incubation),
            "vitality" => Some(Self::Vitality),
            "foreshadow" => Some(Self::Foreshadow),
            "carrion" => Some(Self::Carrion),
            "stash" => Some(Self::Stash),
            "nest" => Some(Self::Nest),
            "blessing" => Some(Self::Blessing),
            "crystal" => Some(Self::Crystal),
            "pressure" => Some(Self::Pressure),
            "gold" => Some(Self::Gold),
            "devotion" => Some(Self::Devotion),
            "fuse" => Some(Self::Fuse),
            "palliation" => Some(Self::Palliation),
            "gem" => Some(Self::Gem),
            "feeding" => Some(Self::Feeding),
            "scream" => Some(Self::Scream),
            "study" => Some(Self::Study),
            "enlightened" => Some(Self::Enlightened),
            "-2/-2" => Some(Self::MinusTwoMinusTwo),
            "supply" => Some(Self::Supply),
            "story" => Some(Self::Story),
            "blight" => Some(Self::Blight),
            "point" => Some(Self::Point),
            "revival" => Some(Self::Revival),
            "loot" => Some(Self::Loot),
            "fellowship" => Some(Self::Fellowship),
            "plague" => Some(Self::Plague),
            "tower" => Some(Self::Tower),
            "soot" => Some(Self::Soot),
            "landmark" => Some(Self::Landmark),
            "descent" => Some(Self::Descent),
            "ribbon" => Some(Self::Ribbon),
            "night" => Some(Self::Night),
            "invitation" => Some(Self::Invitation),
            "+1/+2" => Some(Self::PlusOnePlusTwo),
            "chorus" => Some(Self::Chorus),
            "muster" => Some(Self::Muster),
            "shadow" => Some(Self::Shadow),
            "knowledge" => Some(Self::Knowledge),
            "rally" => Some(Self::Rally),
            "exalted" => Some(Self::Exalted),
            "hone" => Some(Self::Hone),
            "-0/-2" => Some(Self::MinusZeroMinusTwo),
            "decayed" => Some(Self::Decayed),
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

    pub const fn zone(self) -> crate::game::state::Zone {
        match self {
            Self::BattlefieldOwner | Self::BattlefieldController => {
                crate::game::state::Zone::Battlefield
            }
            Self::Hand => crate::game::state::Zone::Hand,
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
    pub(crate) fn effect(&self) -> Option<&Operation> {
        match self {
            Self::Exile => None,
            Self::Always { effect } | Self::Paid { effect } => Some(effect.as_ref()),
        }
    }

    fn validate(&self, amount: &AmountExpr) -> Result<(), Error> {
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
            effect.validate()?;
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
    pub(crate) fn trigger(self) -> Operation {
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
    pub(crate) fn zone_and_position(self) -> (Zone, Option<LibraryPosition>) {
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
                zones: vec![crate::game::state::Zone::Battlefield],
                controller: super::ControllerRelation::ContextController,
                types_any: vec![super::CardType::Creature, super::CardType::Planeswalker],
                ..Default::default()
            }}, TargetCount::AnyNumber { minimum: 0 }
        ))
    }

    pub(crate) fn matches_source(self, parent: &super::AbilityDefinition) -> bool {
        use super::action_targets::TargetRequirement;
        use super::{AbilityKind, ActivationResult, ControllerRelation, ObjectPredicate};
        use crate::game::state::Zone;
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
    pub fn step(self) -> crate::game::scheduler::Step {
        use crate::game::scheduler::Step;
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
        use crate::game::events::{AttackSubject, Cardinality, SourceRoster, Subscription, Timing};
        matches!(event, super::TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Attack { subject: AttackSubject::SourceFirstAttackAtMostLife },
            cardinality: Cardinality::EachMember, limit: None, intervening: None,
        }))
    }

    pub fn is_limited_modified_attack(event: &super::TriggerEvent) -> bool {
        use crate::game::events::{AttackSubject, Cardinality, SourceRoster, Subscription, Timing, UsageLimit};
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

impl NextCastSpellScope {
    pub fn matches_facts(self, facts: &crate::game::layers::CharacteristicFacts) -> bool {
        match self {
            Self::Creature => facts.has_type(CardType::Creature),
            Self::Noncreature => !facts.has_type(CardType::Creature),
            Self::InstantOrSorcery => {
                facts.has_type(CardType::Instant) || facts.has_type(CardType::Sorcery)
            }
            Self::Lesson => facts
                .subtypes
                .iter()
                .any(|subtype| subtype.eq_ignore_ascii_case("lesson")),
            Self::Any => true,
        }
    }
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
    pub(crate) fn subtype(self) -> &'static str {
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
        if self.predicate.zones != [crate::game::state::Zone::Stack]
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
    pub(crate) fn is_own(&self) -> bool {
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
        use crate::game::state::Zone;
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

    pub(crate) fn exception(self) -> TokenCopyException {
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

    pub(crate) fn matches_ability(self, kind: &super::AbilityKind) -> bool {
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
    pub fn hand_cast_subscription() -> crate::game::events::Subscription {
        use crate::game::events::{Cardinality, SourceRoster, Subscription, Timing};
        use crate::game::state::Zone;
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

    pub(crate) fn uses_exile(self) -> bool {
        matches!(self, Self::ExileOwnUntilNonland | Self::ExileEachTop
            | Self::ExileEachUntilNonland | Self::ExileEachUntilNonlandWithElection
            | Self::ExileFirstOpposingCasterTop)
    }

    pub fn upkeep_election_subscription() -> crate::game::events::Subscription {
        use crate::game::events::{Cardinality, SourceRoster, StepPlayer, Subscription, Timing};
        use crate::game::scheduler::Step;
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

    pub(crate) fn quota(self, members: usize) -> usize {
        match self {
            Self::RevealFourSharedName | Self::ExileEachTop | Self::ExileEachUntilNonland => members,
            Self::ExileEachUntilNonlandWithElection => 2,
            _ => 1,
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum AnnouncedTargetMove {
    BattlefieldToOwnerHand,
    BattlefieldToExile,
    GraveyardToExile,
    OwnGraveyardToBattlefield,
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
    RevealedOpponentHand { land: super::entry::BasicLandType },
}

impl DrawResultSource {
    pub fn land_color(land: super::entry::BasicLandType) -> super::ManaColor {
        use super::entry::BasicLandType;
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
    pub(crate) fn validate(self) -> Result<(), Error> {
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
        pair: crate::game::state::ChampionPairKey,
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
        boundary: crate::game::scheduler::SkippableBoundary,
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
        restriction: crate::game::combat::declaration_rules::DeclarationRestriction,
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
        choices: Vec<super::entry::BasicLandType>,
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
        duration: crate::game::artifacts::library::ImpulseDuration,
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
            skip_serializing_if = "crate::game::artifacts::library::ImpulseDuration::is_default"
        )]
        duration: crate::game::artifacts::library::ImpulseDuration,
    },
    /// Grant a combat declaration restriction to every permanent matching `predicate`.
    GrantSetDeclarationRestriction {
        predicate: ObjectPredicate,
        restriction: crate::game::combat::declaration_rules::DeclarationRestriction,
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
    pub(crate) fn matches_selection(&self, selection: &PublicZoneSelection) -> bool {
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
        use crate::game::state::Zone;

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

    pub(crate) fn bounded_cast_origin(&self) -> Option<Zone> {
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
    pub(crate) fn bounded_hand_cast_limit(&self) -> Option<u32> {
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

    pub(crate) fn paid_creature_power_reflexive(&self) -> Option<&Operation> {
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

    pub(crate) fn source_sacrifice_search(&self) -> Option<Operation> {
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

    pub fn validate(&self) -> Result<(), Error> {
        match self {
            Self::ReanimateSourceWithCounter { counter, .. } => {
                counter.validate()?;
                if !matches!(counter.kind, CounterKind::Finality | CounterKind::PlusOnePlusOne)
                    || (counter.kind == CounterKind::Finality && counter.count != 1)
                {
                    return Err(invalid_artifact("unsupported self-return entry counter"));
                }
                Ok(())
            }
            Self::TapSourceAttachment {
                relation: SourceAttachmentRelation::EquippedObject,
                unattach_equipment: true,
            } => Err(invalid_artifact("unattach rider requires enchanted permanent")),
            Self::EntrantPower { .. } => Ok(()),
            Self::Haunt { target: 0 } => Ok(()),
            Self::Haunt { .. } => Err(invalid_artifact("haunt must name the first creature target")),
            Self::ExileDeathForReflexive { result } => result.trigger().validate(),
            Self::ExileDistinctControllerTargets | Self::ReturnDistinctOpponentPermanentsToHand => Ok(()),
            Self::AllocatedDamage { allocation } => allocation.validate(),
            Self::CounterUnlessPaid { price, .. } | Self::Echo { price } => {
                validate_nonzero_mana_cost(*price, "mana payment cost must be non-zero")
            }
            Self::CounterUnlessPaidAmount { amount, result, .. } => {
                amount.validate()?;
                if let Some(result) = result {
                    result.validate(amount)?;
                }
                Ok(())
            }
            Self::RepeatCombatDamageToOtherOpponents => Ok(()),
            Self::TappedCreatureDamageEachOpponent { amount } |
            Self::AttackerDamageEachOpponent { amount } |
            Self::DamageBlockCounterpart { amount }
            | Self::DamageEntryObject { amount }
            | Self::DamageCombatParticipant { amount }
            | Self::DamageSourceAttachment { amount }
            | Self::DamageSourceAttachmentController { amount, .. }
            | Self::DamageToCommittedTarget { amount }
            | Self::UnpreventableDamage { amount, .. }
            | Self::Damage { amount, .. }
            | Self::DamageTo { amount, .. } => {
                validate_positive_u32(*amount, "damage amount must be positive")
                    .map_err(invalid_artifact)?;
                if let Self::DamageTo { recipient, .. } = self {
                    recipient.validate()?;
                }
                Ok(())
            }
            Self::DrawForAttackAvoidingController | Self::DrawFromResult { .. } => Ok(()),
            Self::DrawRevealDiscardNonland => Ok(()),
            Self::Draw { amount } | Self::DrawEachPlayer { amount } => {
                validate_positive_u32(*amount, "draw count must be positive")
                    .map_err(invalid_artifact)
            }
            Self::DrawControllerAndOpponents {
                controller_amount,
                opponent_amount,
            } => {
                validate_positive_u32(*controller_amount, "controller draw count must be positive")
                    .map_err(invalid_artifact)?;
                validate_positive_u32(*opponent_amount, "opponent draw count must be positive")
                    .map_err(invalid_artifact)
            }
            Self::ReceivedCombatLife { .. } => Ok(()),
            Self::DrawForSourceDeathCounter { counter } if matches!(counter,
                CounterKind::Age | CounterKind::PlusOnePlusOne | CounterKind::MinusOneMinusOne | CounterKind::Oil
            ) => Ok(()),
            Self::LoseLifeForSourceDeathCounter { counter: CounterKind::PlusOnePlusOne } => Ok(()),
            Self::DrawForSourceDeathCounter { .. } | Self::LoseLifeForSourceDeathCounter { .. } =>
                Err(invalid_artifact("unsupported counter in a source-death result")),
            Self::DrawAmount { amount } | Self::DrawEachPlayerAmount { amount } => {
                validate_positive_amount_expr(amount, "draw count must be positive")
            }
            Self::DrawByPublicCount { .. } => Ok(()),
            Self::OfferSeatDraw { offer } => {
                if offer.token().is_some_and(|token| token.trim().is_empty()) {
                    return Err(invalid_artifact("seat draw offer requires a token definition"));
                }
                Ok(())
            }
            Self::DrawForAmount { amount, .. } => {
                if !matches!(amount, AmountExpr::Captured(BoundAmountRef::AnnouncedX)) {
                    return Err(invalid_artifact("targeted draw requires the declared X count"));
                }
                amount.validate()
            }
            Self::DrawFor { amount, recipient } => {
                validate_positive_u32(*amount, "draw count must be positive")
                    .map_err(invalid_artifact)?;
                recipient.validate()
            }
            Self::GainLifeForSliverDamageDealer => Ok(()),
            Self::GainLife { amount } => {
                validate_positive_u32(*amount, "life gain amount must be positive")
                    .map_err(invalid_artifact)
            }
            Self::DamageNonbasicDestroyTargetController { amount } =>
                validate_positive_u32(*amount, "destruction followup damage must be positive").map_err(invalid_artifact),
            Self::GainLifeFromDestroyTargetSubtype { subtype } => {
                if subtype.is_empty() || subtype.trim() != subtype || *subtype != subtype.to_ascii_lowercase()
                    || subtype.chars().any(char::is_control)
                {
                    return Err(invalid_artifact("destruction life result requires a normalized subtype"));
                }
                Ok(())
            }
            Self::GainLifeAmount { amount, recipient } => {
                validate_positive_amount_expr(amount, "life gain amount must be positive")?;
                recipient.validate()
            }
            Self::FightWithEnchantedCreature { target } => {
                if target.is_some_and(|slot| slot != 0) {
                    return Err(invalid_artifact("enchanted fight must bind one creature role"));
                }
                Ok(())
            }
            Self::TargetPowerToOtherCreaturesAndOpponents { target } => {
                if *target != 0 {
                    return Err(invalid_artifact("power sweep must bind its single creature target"));
                }
                Ok(())
            }
            Self::CreatureCohortDamageToControllers { amount } => {
                if *amount == 0 || *amount > i32::MAX as u32 {
                    return Err(invalid_artifact("creature controller damage needs a positive bounded amount"));
                }
                Ok(())
            }
            Self::DamageFromBlockedAttacker { target: 0 } | Self::SuppressOccurrenceCombatDamage
            | Self::GoadedAttackerDamagesItsController | Self::DamageAttackedPlayerOrPlaneswalker
            | Self::EquippedAttackerDealsPowerToAttackedPlayerOrPlaneswalker => Ok(()),
            Self::DamageFromBlockedAttacker { .. } => Err(invalid_artifact("blocked attacker damage requires target zero")),
            Self::AnnouncedXCreatureCohortDamage { .. } | Self::DoubleTargetPowerAnnouncedX => Ok(()),
            Self::DamagePlayerAndCreatures { player_damage, creature_damage, .. } => {
                validate_positive_u32(*player_damage, "target player damage must be positive").map_err(invalid_artifact)?;
                validate_positive_u32(*creature_damage, "controlled creature damage must be positive").map_err(invalid_artifact)
            }
            Self::TargetedDamageWithExcessPowerAndTrample { amount, .. } =>
                validate_positive_u32(*amount, "excess damage must be positive").map_err(invalid_artifact),
            Self::DamageFromOccurrence { amount, .. } | Self::DamageAmount { amount, .. }
            | Self::TargetedDamageWithLifeGain { amount, .. }
            | Self::TargetedDamageWithExcessLifeGain { amount, .. }
            | Self::TargetedDamageWithExcessTreasure { amount, .. }
            | Self::DamageToDamagedCreatureController { amount, .. } => {
                validate_positive_amount_expr(amount, "damage amount must be positive")
            }
            Self::DamageToAmount { amount, recipient } => {
                validate_positive_amount_expr(amount, "damage amount must be positive")?;
                recipient.validate()
            }
            Self::AddEventPlusOneCounters { .. } => Ok(()),
            Self::AddCounters { count, .. }
            | Self::AddSourceCounters { count, .. }
            | Self::AddEventObjectCounters { count, .. } => {
                validate_positive_u32(*count, "counter count must be positive")
                    .map_err(invalid_artifact)
            }
            Self::Monstrosity { .. } | Self::MonstrosityFromControlledCreatureCounters
                | Self::BecomeSaddled => Ok(()),
            Self::Renown { amount } => {
                validate_positive_u32(*amount, "renown amount must be positive")
                    .map_err(invalid_artifact)
            }
            Self::AddCountersAmount { amount, .. }
            | Self::AddSourceCountersAmount { amount, .. } => {
                validate_positive_amount_expr(amount, "counter amount must be positive")
            }
            Self::ReturnToHandTargets { targets } => {
                if targets.is_empty() || targets.len() > 6 {
                    return Err(invalid_artifact(
                        "multi-target return to hand requires 1 to 6 target slots",
                    ));
                }
                for (index, slot) in targets.iter().enumerate() {
                    if targets[..index].contains(slot) {
                        return Err(invalid_artifact(
                            "multi-target return to hand cannot repeat a target slot",
                        ));
                    }
                }
                Ok(())
            }
            Self::ReanimateThenGainToughness => Ok(()),
            Self::ReanimateWithSubtypeEntryCounter { subtype, count } => {
                if !matches!(count, 1 | 2)
                    || crate::game::effects::CREATURE_SUBTYPES.binary_search(&subtype.as_str()).is_err()
                {
                    return Err(invalid_artifact("entry counter requires a canonical creature subtype"));
                }
                Ok(())
            }
            Self::ReanimateWithForm { target: 0, .. } | Self::ReanimateOpposingGraveyardCohort
            | Self::ReanimateObservedDeathWithForm { form: ReanimatedForm::BlackZombie } => Ok(()),
            Self::ReanimateObservedDeathWithForm { .. } =>
                Err(invalid_artifact("unsupported observed death form")),
            Self::ReanimateWithForm { .. } => Err(invalid_artifact("reanimation form requires target zero")),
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
            Self::ChooseChampionExile { pair, predicate } => {
                predicate.validate()?;
                let valid_selector = (predicate.types_all == [CardType::Creature]
                    && predicate.subtypes_any.is_empty())
                    || (predicate.types_all.is_empty()
                        && (1..=2).contains(&predicate.subtypes_any.len())
                        && predicate.subtypes_any.iter().all(|s| !s.is_empty() && s == s.trim())
                        && (predicate.subtypes_any.len() == 1
                            || predicate.subtypes_any[0] != predicate.subtypes_any[1]));
                if pair.line() == 0 || !valid_selector || *predicate != (ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    controller: ControllerRelation::ContextController,
                    exclude_source: true,
                    types_all: predicate.types_all.clone(),
                    subtypes_any: predicate.subtypes_any.clone(),
                    ..Default::default()
                }) {
                    return Err(invalid_artifact("invalid champion beneficiary predicate or pair"));
                }
                Ok(())
            }
            Self::SacrificeAllBattlefieldCreatures
            | Self::SacrificeOtherBattlefieldCreatures
            | Self::ReturnGraveyardCreaturesExceptSacrificed => Ok(()),
            Self::ReturnDelayedLinkedCohort { .. } | Self::ReturnLinkedWithFirstStrike => Ok(()),
            Self::ReturnLinkedWithSubtypeDraw { subtypes } => {
                if subtypes.is_empty() || subtypes.iter().any(|name| name.is_empty() || *name != name.to_ascii_lowercase())
                    || subtypes.windows(2).any(|pair| pair[0] >= pair[1])
                {
                    return Err(invalid_artifact("return draw requires unique normalized creature subtypes"));
                }
                Ok(())
            }
            Self::ReturnLinkedExiledWithSubtypeCounter { subtype, counter } => {
                if subtype.is_empty() || subtype.trim() != subtype
                    || subtype.bytes().any(|byte| !byte.is_ascii_lowercase() && byte != b'-')
                {
                    return Err(invalid_artifact("linked subtype counter requires a normalized subtype"));
                }
                counter.validate()
            }
            Self::ReturnLinkedExiled {
                lifetime,
                destination,
                tapped,
                delayed_next_end_step,
                entry_counters,
                transformed,
            } => {
                if matches!(lifetime, ExileLinkLifetime::Encoded { .. }) {
                    return Err(invalid_artifact("encoded cards cannot use ordinary linked returns"));
                }
                if matches!(lifetime, ExileLinkLifetime::Champion { .. })
                    && (*destination != LinkedReturnDestination::BattlefieldOwner
                        || *tapped || *delayed_next_end_step
                        || !entry_counters.is_empty() || *transformed)
                {
                    return Err(invalid_artifact("champion returns exact exiled cards under their owners' control"));
                }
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
                if !entry_counters.is_empty() && *destination == LinkedReturnDestination::Hand {
                    return Err(invalid_artifact(
                        "linked exile returned to hand cannot enter with counters",
                    ));
                }
                if *transformed {
                    if *destination == LinkedReturnDestination::Hand {
                        return Err(invalid_artifact(
                            "linked exile returned to hand cannot enter transformed",
                        ));
                    }
                    if *lifetime == ExileLinkLifetime::ReturnOnSourceDeparture {
                        return Err(invalid_artifact(
                            "transformed linked exile return requires linked-source-effect lifetime",
                        ));
                    }
                    if *delayed_next_end_step {
                        return Err(invalid_artifact(
                            "transformed linked exile return requires immediate timing",
                        ));
                    }
                    if *tapped {
                        return Err(invalid_artifact(
                            "transformed linked exile return cannot enter tapped",
                        ));
                    }
                    if !entry_counters.is_empty() {
                        return Err(invalid_artifact(
                            "transformed linked exile return cannot carry entry counters",
                        ));
                    }
                }
                let mut seen = BTreeSet::new();
                for counter in entry_counters {
                    counter.validate()?;
                    if !seen.insert(counter.kind.name()) {
                        return Err(invalid_artifact(
                            "linked exile return entry_counters must be unique",
                        ));
                    }
                }
                Ok(())
            }
            Self::CreateToken {
                token,
                count,
                recipient,
                tapped,
                attacking,
                cleanup,
            } => {
                if token.is_empty() {
                    return Err(invalid_artifact("token definition id must be non-empty"));
                }
                validate_positive_u32(*count, "token count must be positive")
                    .map_err(invalid_artifact)?;
                if let Some(RecipientRef::AllPlayersExceptTarget { slot }) = recipient {
                    if *slot != 0 || *count != 1 || *tapped || *attacking || cleanup.is_some() {
                        return Err(invalid_artifact("token recipient exclusion requires one ordinary token and slot 0"));
                    }
                    return Ok(());
                }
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
            Self::DrawBySelfCombatD20 | Self::GrantUnlimitedHandSizeForGame => Ok(()),
            Self::CreateTokensFromD20 { token, .. } => {
                if token.trim().is_empty() {
                    return Err(invalid_artifact("d20 token creation requires a token definition"));
                }
                Ok(())
            }
            Self::CreateFoodByPaidToughness { token, amount } => {
                use super::cost::CostSlotId;
                use super::quantity::{BoundAmountRef, PaidObjectCharacteristic};
                if token.is_empty() || !matches!(amount, AmountExpr::Captured(BoundAmountRef::PaidObject {
                    slot: CostSlotId(0), characteristic: PaidObjectCharacteristic::Toughness,
                })) {
                    return Err(invalid_artifact("Food result requires the first paid creature toughness"));
                }
                Ok(())
            }
            Self::CreateTokenDynamicPT {
                token,
                amount,
                power_expr,
                toughness_expr,
                recipient,
                attacking,
                ..
            } => {
                if token.is_empty() {
                    return Err(invalid_artifact("token definition id must be non-empty"));
                }
                if power_expr.is_none() && toughness_expr.is_none() {
                    return Err(invalid_artifact(
                        "dynamic token P/T requires power_expr or toughness_expr",
                    ));
                }
                validate_positive_amount_expr(amount, "token amount must be positive")?;
                if let Some(expr) = power_expr {
                    expr.validate()?;
                }
                if let Some(expr) = toughness_expr {
                    expr.validate()?;
                }
                validate_token_recipient_and_flags(recipient.as_ref(), *attacking)
            }
            Self::CreateAttachedArmorToken { token, target } => {
                if token.is_empty() || *target != 0 {
                    return Err(invalid_artifact("Armor creation requires token and target zero"));
                }
                Ok(())
            }
            Self::CreateAttachedRoleToken { token, target } => {
                if token.is_empty() || *target > 1 {
                    return Err(invalid_artifact("Role creation requires token and a supported host slot"));
                }
                Ok(())
            }
            Self::DestroyForControllerTokens { token, .. }
            | Self::CreateTokenAttackThisCombat { token }
            | Self::CreateRoleOnSource { token }
            | Self::CreateTokenThenAttachSource { token }
            | Self::CreateTreasureForDamagedPlayersArtifacts { token }
            | Self::CreateTokenFightOpponents { token } => {
                if token.is_empty() {
                    return Err(invalid_artifact("token definition id must be non-empty"));
                }
                Ok(())
            }
            Self::CreateTokenCopyBatch { .. } => Ok(()),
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
            Self::RemoveAllOpponentPlayerCounters => Ok(()),
            Self::RemoveAllCounters { predicate, .. } => {
                validate_battlefield_predicate(predicate).map_err(invalid_artifact)
            }
            Self::DamageEachPlayerHalfLife => Ok(()),
            Self::DamageByPlayerCount { predicate, multiplier, .. }
            | Self::LoseLifeByPlayerCount { predicate, multiplier } => {
                if !matches!(*multiplier, 1 | 2)
                    || predicate.zones != [crate::game::state::Zone::Battlefield]
                    || predicate.controller != super::ControllerRelation::ContextController
                    || predicate.controller_seat.is_some()
                    || predicate.include_phased_out
                    || predicate.known_to_actor.is_some()
                    || !matches!(predicate.types_all.as_slice(), [CardType::Land | CardType::Creature])
                {
                    return Err(invalid_artifact("effect requires an affected player's public battlefield count"));
                }
                predicate.validate()
            }
            Self::DamageOpponentsByArrivalCount | Self::DamageEntrantWithDinosaurPower => Ok(()),
            Self::ReflexiveOwnDeathPowerDamage { target: 0 } => Ok(()),
            Self::ReflexiveOwnDeathPowerDamage { .. } => {
                Err(invalid_artifact("reflexive self-death power requires target slot zero"))
            }
            Self::DrawIfAnotherCreatureDiedAttacking { otherwise_damage } => {
                if *otherwise_damage == 0 {
                    return Err(invalid_artifact("death combat branch requires positive opponent damage"));
                }
                Ok(())
            }
            Self::ProhibitPreventionUntilEndOfTurn | Self::ProhibitLifeGainUntilEndOfTurn { .. }
            | Self::LockControllerLifeTotalUntilEndOfTurn => Ok(()),
            Self::DamageBatchWithFollowup { batch, followup } => {
                if !batch.admits_followup(*followup) {
                    return Err(invalid_artifact("damage result rider has an invalid amount or cohort"));
                }
                Self::DamageBatch { batch: batch.clone() }.validate()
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
            Self::OfferFlexibleManaPayment { cost, then_body } => {
                cost.validate()?;
                if then_body.len() != 1 {
                    return Err(invalid_artifact("Flexible resolution mana payment requires its single paid result"));
                }
                then_body[0].validate()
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
            Self::ExileTopWithTypeRewards { rewards } => {
                if rewards.len() != 2 || !rewards.iter().all(|op| matches!(op, Self::CreateToken {
                    count: 1, recipient: None, tapped: false, attacking: false, cleanup: None, ..
                })) {
                    return Err(invalid_artifact("exile rewards require two exact token definitions"));
                }
                for reward in rewards { reward.validate()?; }
                Ok(())
            }
            Self::AnnouncedXTokenThreshold { minimum, body } => {
                use super::quantity::{AmountExpr, BoundAmountRef};
                let exact = |operation: &Operation| matches!(operation, Self::CreateTokenAmount {
                    amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                    recipient: None, tapped: false, attacking: false, cleanup: None, ..
                });
                if *minimum == 0 || !matches!(body.as_slice(), [first, second]
                    if exact(first) && exact(second) && first.token_definition() != second.token_definition())
                {
                    return Err(invalid_artifact("announced-X threshold requires two distinct fixed token groups"));
                }
                for child in body { child.validate()?; }
                Ok(())
            }
            Self::EntryXTokenCohort { body } => {
                use super::quantity::{AmountExpr, BoundAmountRef};
                let entry_x_token = |operation: &Operation| matches!(operation,
                    Self::CreateTokenAmount {
                        amount: AmountExpr::Captured(BoundAmountRef::SourceEntryX),
                        recipient: None, tapped: false, attacking: false, cleanup: None, ..
                    });
                if !matches!(body.as_slice(), [first, second] if entry_x_token(first)
                    && entry_x_token(second) && first.token_definition() != second.token_definition())
                {
                    return Err(invalid_artifact("entry-X cohort requires two distinct, unmodified token groups"));
                }
                for child in body { child.validate()?; }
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
            Self::TombChoice { .. } => Ok(()),
            Self::CommittedSacrifice { spec } => spec.validate(),
            Self::RevealLibraryTopFor { recipient }
            | Self::ExtraTurn { recipient }
            | Self::SkipNextTurn { recipient } => recipient.validate(),
            Self::ExtraTurnIfOpponentCastColor { color } if *color != ManaColor::Colorless => Ok(()),
            Self::ExtraTurnIfOpponentCastColor { .. } =>
                Err(invalid_artifact("cast-color extra turn requires a color")),
            Self::AdditionalLandPlays { count: 2 | 3 } => Ok(()),
            Self::AdditionalLandPlays { .. } => Err(invalid_artifact("additional land allowance requires two or three plays")),
            Self::ScheduleTurnSkip {
                recipient,
                boundary,
                count,
                scope,
            } => {
                if !(1..=10).contains(count) {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "scheduled turn skip count must be in 1..=10",
                    ));
                }
                if *boundary != crate::game::scheduler::SkippableBoundary::NextTurn
                    && *count != 1
                {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "only whole-turn skips may specify count > 1",
                    ));
                }
                if *scope != TurnSkipScope::Next
                    && *boundary
                        != crate::game::scheduler::SkippableBoundary::CombatPhase
                {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "turn-scoped skips require the combat phase boundary",
                    ));
                }
                recipient.validate()
            }
            Self::SetControllerCreatureBasesToHandSize | Self::ModifyEquippedPowerByPaidX => Ok(()),
            Self::SetSourceCreatureSubtypeAndLoseKeyword { subtype, .. } => {
                if subtype.is_empty() || subtype.trim() != subtype || subtype.to_ascii_lowercase() != *subtype
                    || subtype.chars().any(|c| !(c.is_ascii_lowercase() || c == ' ' || c == '-'))
                    || crate::game::layers::is_non_creature_subtype(subtype)
                {
                    return Err(invalid_artifact("replacement requires its normalized creature subtype"));
                }
                Ok(())
            }
            Self::AddCountersAndCreatureSubtype { target: 0, subtype, placements } => {
                validate_unique_subtypes(std::slice::from_ref(subtype))?;
                if placements[0].0 == placements[1].0 || placements.iter().any(|(_, count)| *count == 0) {
                    return Err(invalid_artifact("subtype counter placement requires two distinct positive placements"));
                }
                Ok(())
            }
            Self::AddCountersAndCreatureSubtype { .. } => Err(invalid_artifact("subtype counter placement requires target zero")),
            Self::SetCreatureSubtypeSet { recipients, set, delta } => {
                let valid = match recipients {
                    SubtypeSetRecipients::OneCreature => delta.is_none() || *set == CreatureSubtypeSet::None,
                    SubtypeSetRecipients::UpToTwoCreatures => delta.is_some() && *set == CreatureSubtypeSet::All,
                    SubtypeSetRecipients::TargetPlayersCreatures => delta.is_some(),
                };
                if !valid || *delta == Some([0, 0]) {
                    return Err(invalid_artifact("invalid creature subtype set composition"));
                }
                Ok(())
            }
            Self::ModifyTarget { condition, .. } => {
                if let Some(predicate) = condition {
                    predicate.validate()?;
                }
                Ok(())
            }
            Self::SuppressSourceSelfPrevention { ability } => {
                if ability.is_empty() || ability.trim() != ability {
                    return Err(invalid_artifact("missing suppressed damage rule"));
                }
                Ok(())
            }
            Self::ModifyCreatureSelectionWhileSourceTapped { modifier } => {
                if modifier != &(Modifier { power: 2, toughness: 2, ..Modifier::default() }) {
                    return Err(invalid_artifact("unsupported source-tapped creature cohort"));
                }
                Ok(())
            }
            Self::ModifyCreatureWhileSourceTapped { target, modifier } => {
                if *target != 0 || !modifier.is_valid() || !modifier.remove_keywords.is_empty()
                    || !modifier.granted_abilities.is_empty() || !modifier.protection.is_empty()
                {
                    return Err(invalid_artifact("invalid tapped-source creature modifier"));
                }
                Ok(())
            }
            Self::ModifyTargetDynamic {
                power,
                toughness,
                keywords,
                up_to,
                condition,
                ..
            } => {
                power.validate()?;
                toughness.validate()?;
                if !crate::game::layers::keywords_unique(keywords) {
                    return Err(invalid_artifact("duplicate keyword in dynamic target modifier"));
                }
                if let Some(limit) = up_to {
                    if *limit != 1 {
                        return Err(invalid_artifact(
                            "modify_target_dynamic up_to must be 1",
                        ));
                    }
                }
                if let Some(predicate) = condition {
                    predicate.validate()?;
                }
                Ok(())
            }
            Self::ModifySourceDynamic {
                power,
                toughness,
                keywords,
            } => {
                power.validate()?;
                toughness.validate()?;
                if !crate::game::layers::keywords_unique(keywords) {
                    return Err(invalid_artifact("duplicate keyword in dynamic source modifier"));
                }
                Ok(())
            }
            Self::ModifyBoundAttackerDynamic {
                per,
                power,
                toughness,
                keywords,
            } => {
                power.validate()?;
                toughness.validate()?;
                if let Some(count) = per {
                    let expected = match count {
                        AttackerCount::OtherControlledCreatures => 1,
                        AttackerCount::OtherAttackersSharingCreatureType => 0,
                    };
                    if !keywords.is_empty() || *power != AmountExpr::Fixed(1)
                        || *toughness != AmountExpr::Fixed(expected)
                    {
                        return Err(invalid_artifact("unbound attacker count multiplier"));
                    }
                }
                if !crate::game::layers::keywords_unique(keywords) {
                    return Err(invalid_artifact(
                        "duplicate keyword in dynamic bound attacker modifier",
                    ));
                }
                Ok(())
            }
            Self::ModifyBoundPowerCostPermanent { modifier } => {
                if !modifier.is_valid() || !modifier.granted_abilities.is_empty()
                    || !modifier.protection.is_empty() || !modifier.remove_keywords.is_empty()
                {
                    return Err(invalid_artifact("invalid power cost permanent modifier"));
                }
                Ok(())
            }
            Self::GrantBoundEntrantHasteUntilNextTurn => Ok(()),
            Self::ModifyBoundEntryObject { modifier } => {
                if !modifier.is_valid() {
                    return Err(invalid_artifact("invalid bound entry object modifier"));
                }
                Ok(())
            }
            Self::ModifyTurnedFaceUpCreature { power: 2, toughness: 2 } => Ok(()),
            Self::ModifyTurnedFaceUpCreature { .. } =>
                Err(invalid_artifact("unsupported face-up creature modifier")),
            Self::ModifySourceCharacteristics {
                protection_color,
                persistent,
                base_power,
                base_toughness,
                card_types,
                colors,
                subtypes,
                keywords,
                ..
            } => {
                if base_power.is_some() != base_toughness.is_some() {
                    return Err(invalid_artifact(
                        "ModifySourceCharacteristics requires base_power and base_toughness together",
                    ));
                }
                if let Some(color) = protection_color
                    && (*color == ManaColor::Colorless || !*persistent
                        || base_power.is_none()
                        || card_types.as_deref() != Some(&[CardType::Creature]))
                {
                    return Err(invalid_artifact("protection requires a persistent source creature animation"));
                }
                if let Some(types) = card_types {
                    let mut seen = BTreeSet::new();
                    if types.is_empty() || types.iter().any(|t| !seen.insert(*t)) {
                        return Err(invalid_artifact(
                            "ModifySourceCharacteristics requires non-empty unique card_types",
                        ));
                    }
                }
                if let Some(cols) = colors {
                    let mut seen = BTreeSet::new();
                    if cols.contains(&ManaColor::Colorless)
                        || cols.iter().any(|c| !seen.insert(*c))
                    {
                        return Err(invalid_artifact(
                            "ModifySourceCharacteristics requires unique non-colorless colors",
                        ));
                    }
                }
                if let Some(subs) = subtypes {
                    let mut seen = BTreeSet::new();
                    for sub in subs {
                        if sub.is_empty()
                            || sub.trim() != sub
                            || *sub != sub.to_ascii_lowercase()
                            || !seen.insert(sub.as_str())
                        {
                            return Err(invalid_artifact(
                                "ModifySourceCharacteristics requires non-empty unique lowercase subtypes",
                            ));
                        }
                    }
                }
                if !crate::game::layers::keywords_unique(keywords) {
                    return Err(invalid_artifact(
                        "duplicate keyword in ModifySourceCharacteristics",
                    ));
                }
                Ok(())
            }
            Self::InspectHandAndAct {
                target,
                visibility,
                chooser,
                action,
                predicate,
                optional_owner_play_tax,
            } => {
                if *action == HandInspectionAction::DiscardUpToVerse
                    && (*target != (HandInspectionTarget::TargetSlot { slot: 0 })
                        || *visibility != HandVisibility::Look || *chooser != HandChooser::Controller
                        || predicate.as_ref() != Some(&ObjectPredicate {
                            zones: vec![Zone::Hand], ..Default::default()
                        }) || optional_owner_play_tax.is_some())
                {
                    return Err(invalid_artifact("verse discard needs one private unfiltered hand"));
                }
                if let HandInspectionAction::ExileLinked { lifetime } = action {
                    if matches!(lifetime, ExileLinkLifetime::Encoded { .. }) {
                        return Err(invalid_artifact("hand inspection cannot encode a spell"));
                    }
                    let mut expected = ObjectPredicate {
                        zones: vec![Zone::Hand], types_none: vec![CardType::Land],
                        ..ObjectPredicate::default()
                    };
                    let ordinary = predicate.as_ref() == Some(&expected);
                    expected.types_none.push(CardType::Creature);
                    if *target != (HandInspectionTarget::TargetSlot { slot: 0 })
                        || *visibility != HandVisibility::Reveal || *chooser != HandChooser::Controller
                        || optional_owner_play_tax.is_some()
                        || matches!(lifetime, ExileLinkLifetime::Champion { .. })
                        || !(ordinary || (*lifetime == ExileLinkLifetime::ReturnOnSourceDeparture
                            && predicate.as_ref() == Some(&expected)))
                    {
                        return Err(invalid_artifact("unsupported linked hand exile"));
                    }
                }
                if predicate.is_some() != (*action != HandInspectionAction::Observe) {
                    return Err(invalid_artifact(
                        "InspectHandAndAct predicate presence must match non-observe action",
                    ));
                }
                if let Some(pred) = predicate {
                    if pred.zones != [Zone::Hand] {
                        return Err(invalid_artifact(
                            "InspectHandAndAct predicate must target Zone::Hand",
                        ));
                    }
                    pred.validate()?;
                }
                if let Some(cost) = optional_owner_play_tax
                    && (*visibility != HandVisibility::Look
                        || *action != HandInspectionAction::Exile
                        || cost.colored != [0; 6]
                        || cost.generic == 0)
                {
                    return Err(invalid_artifact(
                        "InspectHandAndAct optional_owner_play_tax requires look+exile and positive generic mana",
                    ));
                }
                if (*chooser == HandChooser::TargetSelectsRevealThenControllerChooses)
                    != (*visibility == HandVisibility::RevealSelectedThree)
                {
                    return Err(invalid_artifact(
                        "InspectHandAndAct chooser must match RevealSelectedThree visibility",
                    ));
                }
                if *visibility == HandVisibility::RevealSelectedThree
                    && (*action != HandInspectionAction::Discard
                        || !matches!(target, HandInspectionTarget::TargetSlot { .. }))
                {
                    return Err(invalid_artifact(
                        "InspectHandAndAct RevealSelectedThree requires Discard and TargetSlot",
                    ));
                }
                if *action == HandInspectionAction::DiscardAll
                    && *visibility != HandVisibility::Reveal
                {
                    return Err(invalid_artifact(
                        "InspectHandAndAct DiscardAll requires Reveal visibility",
                    ));
                }
                if *target == HandInspectionTarget::DefendingPlayer
                    && (*visibility != HandVisibility::Look
                        || *action != HandInspectionAction::Observe
                        || predicate.is_some())
                {
                    return Err(invalid_artifact(
                        "InspectHandAndAct DefendingPlayer requires Look+Observe without predicate",
                    ));
                }
                Ok(())
            }
            Self::InspectTargetLibrary { count, mode, .. } => {
                if !(1..=3).contains(count) {
                    return Err(invalid_artifact(
                        "InspectTargetLibrary count must be within 1..=3",
                    ));
                }
                if *mode == TargetLibraryInspectionMode::MayGraveyard && *count != 1 {
                    return Err(invalid_artifact(
                        "InspectTargetLibrary may_graveyard requires count=1",
                    ));
                }
                Ok(())
            }
            Self::ModifyTargetSubtypes { subtypes, modifier, .. }
            | Self::ModifySourceSubtypes { subtypes, modifier } => {
                if subtypes.is_empty() {
                    return Err(invalid_artifact(
                        "modify_target_subtypes requires at least one creature subtype",
                    ));
                }
                let mut seen = BTreeSet::new();
                for subtype in subtypes {
                    if subtype.is_empty()
                        || subtype.trim() != subtype
                        || *subtype != subtype.to_ascii_lowercase()
                    {
                        return Err(invalid_artifact(
                            "modify_target_subtypes requires non-empty trimmed lowercase subtypes",
                        ));
                    }
                    if !seen.insert(subtype.as_str()) {
                        return Err(invalid_artifact(
                            "modify_target_subtypes contains duplicate subtype",
                        ));
                    }
                }
                if let Some(modifier) = modifier
                    && !modifier.is_valid()
                {
                    return Err(invalid_artifact(
                        "modify_target_subtypes modifier must be valid",
                    ));
                }
                Ok(())
            }
            Self::ModifySelection { predicate, .. } => predicate.validate(),
            Self::ModifyTargetBoundSelection {
                selector,
                modifier,
                ..
            } => {
                match selector {
                    TargetBoundSelection::SameNameAsTarget { predicate, .. }
                    | TargetBoundSelection::ControlledByTargetPlayer { predicate, .. } => {
                        predicate.validate()?
                    }
                }
                if !modifier.is_valid() {
                    return Err(invalid_artifact(
                        "invalid target-bound selection modifier",
                    ));
                }
                Ok(())
            }
            Self::ModifyControllerCreaturesThenUntap { power, toughness } => {
                if *power <= 0 || *toughness <= 0 {
                    return Err(invalid_artifact("controller stat and untap needs positive deltas"));
                }
                Ok(())
            }
            Self::AnimateAnnouncedLand { base, subtype, keywords } => {
                use super::quantity::{EffectiveStat, ObjectRead};
                if *base != (AmountExpr::SourceStat {
                    characteristic: EffectiveStat::Power, read: ObjectRead::CurrentOrDeparture,
                })
                    || subtype.is_empty() || subtype.trim() != subtype
                    || *subtype != subtype.to_lowercase() || subtype.chars().any(char::is_control)
                    || !crate::game::layers::keywords_unique(keywords)
                {
                    return Err(invalid_artifact("invalid source-power land animation recipe"));
                }
                Ok(())
            }
            Self::AnimateSourceLand { color, subtype, keywords, .. } => {
                if *color == ManaColor::Colorless
                    || subtype.is_empty()
                    || subtype.trim() != subtype
                    || *subtype != subtype.to_lowercase()
                    || subtype.chars().any(char::is_control)
                    || !crate::game::layers::keywords_unique(keywords)
                {
                    return Err(invalid_artifact("invalid source land animation characteristics"));
                }
                Ok(())
            }
            Self::SetControlledCreatureBaseToX { amount, .. } => {
                if *amount != AmountExpr::Captured(BoundAmountRef::AnnouncedX) {
                    return Err(invalid_artifact("creature base setting requires announced X"));
                }
                Ok(())
            }
            Self::ModifyControllerSubtypesThenUntap { subtypes, power, toughness } => {
                if *power <= 0 || *toughness <= 0 || subtypes.is_empty() {
                    return Err(invalid_artifact("subtype stat and untap needs subtypes and positive deltas"));
                }
                ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    subtypes_any: subtypes.clone(),
                    ..ObjectPredicate::default()
                }.validate()
            }
            Self::ModifySelectionAsymmetric {
                predicate, power, toughness, ..
            } => {
                use super::quantity::{AmountArithmetic, EffectiveStat, ObjectRead, QueryDomain, QueryReduction};
                predicate.validate()?;
                power.validate()?;
                toughness.validate()?;
                let negative = AmountArithmetic { multiplier: -1, ..AmountArithmetic::default() };
                match (power, toughness) {
                    (AmountExpr::SourceStat {
                        characteristic: EffectiveStat::Power,
                        read: ObjectRead::CurrentOrDeparture,
                    }, AmountExpr::Fixed(0)) => Ok(()),
                    (AmountExpr::PublicQuery { quantity, read: ObjectRead::Current }, AmountExpr::Fixed(0))
                        if matches!((&quantity.domain, &quantity.reduction),
                            (QueryDomain::Battlefield, QueryReduction::Count | QueryReduction::DistinctPublicNames)
                            | (QueryDomain::OpponentCount, QueryReduction::Count)) => Ok(()),
                    (AmountExpr::Adjusted { expr, arithmetic }, AmountExpr::Fixed(0))
                        if *arithmetic == negative
                            && matches!(expr.as_ref(), AmountExpr::Captured(BoundAmountRef::CastManaColorCount)) => Ok(()),
                    (AmountExpr::Captured(BoundAmountRef::AnnouncedX), AmountExpr::Adjusted { expr, arithmetic })
                        if *arithmetic == negative && expr.as_ref() == power => Ok(()),
                    (AmountExpr::Adjusted { expr, arithmetic }, _)
                        if *arithmetic == negative && power == toughness
                            && matches!(expr.as_ref(), AmountExpr::Captured(BoundAmountRef::AnnouncedX)) => Ok(()),
                    _ => Err(invalid_artifact("unsupported asymmetric selection operands")),
                }
            }
            Self::ModifySelectionDynamic {
                predicate, amount, ..
            } => {
                predicate.validate()?;
                amount.validate()
            }
            Self::MovePublicZoneSet { selection } => selection.validate(),
            Self::MovePublicZoneSetWithFollowup {
                selection,
                followup,
            } => {
                selection.validate()?;
                if !followup.matches_selection(selection) {
                    return Err(invalid_artifact(
                        "public zone move followup does not match its required filtered move",
                    ));
                }
                followup.validate()
            }
            Self::ModifyBlockedAttacker { modifier }
            | Self::ModifyBlockCounterpart { modifier } => {
                modifier.validate()?;
                if !modifier.remove_keywords.is_empty() || !modifier.protection.is_empty()
                    || !modifier.granted_abilities.is_empty()
                {
                    return Err(Error::new(
                        ErrorCode::InvalidArtifact,
                        "block occurrence modifier requires fixed stats or keyword additions",
                    ));
                }
                Ok(())
            }
            Self::ModifySourcePerExtraBlocker { amount, shrink } => {
                if let Some([power, toughness]) = shrink {
                    if *amount != 0 || *power >= 0 || *toughness >= 0 {
                        return Err(invalid_artifact("an extra blocker penalty requires two negative deltas"));
                    }
                    return Ok(());
                }
                validate_positive_u32(*amount, "extra blocker modifier amount must be positive")
                    .map_err(invalid_artifact)
            }
            Self::OfferOptionalPayment {
                payer,
                cost,
                then_body,
                else_body,
                mandatory,
            } => {
                if matches!(cost, OptionalPaymentCost::DiscardOneAtRandom)
                    && (*mandatory || !matches!(payer,RecipientRef::Controller)
                        || !then_body.is_empty() || !matches!(else_body.as_slice(), [Self::SacrificeSource]))
                {
                    return Err(invalid_artifact("invalid random discard payment branches"));
                }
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
            Self::CounterSpellIf { target, .. } => {
                if *target != 0 {
                    return Err(invalid_artifact("conditional counter requires target slot zero"));
                }
                Ok(())
            }
            Self::CounterSpellIfColor { target, color } => {
                if *target != 0 || *color == ManaColor::Colorless {
                    return Err(invalid_artifact("resolution color requires one spell target and a color"));
                }
                Ok(())
            }
            Self::DestroyCreatureIf { target, condition } => {
                if *target != 0 || matches!(condition,
                    CreatureDestructionCondition::ManaValueWithBattlefieldDeparture { maximum, raised_maximum }
                        if maximum >= raised_maximum)
                {
                    return Err(invalid_artifact("invalid conditional creature destruction"));
                }
                Ok(())
            }
            Self::DestroyByManaValue { predicate, .. } => {
                if predicate.zones != [Zone::Battlefield] || predicate.mana_value.is_some() {
                    return Err(invalid_artifact("mana value sweep needs a single battlefield predicate"));
                }
                predicate.validate()
            }
            Self::SacrificeSourceForTokens { token, count } => {
                if token.is_empty() {
                    return Err(invalid_artifact("source sacrifice token definition is missing"));
                }
                validate_positive_u32(*count, "source sacrifice token count must be positive")
                    .map_err(invalid_artifact)
            }
            Self::SacrificeSourceForLandSearch { subtypes } => {
                if subtypes.len() != 3
                    || subtypes.windows(2).any(|pair| pair[0] >= pair[1])
                    || subtypes.iter().any(|subtype| !matches!(
                        subtype.as_str(), "forest" | "island" | "mountain" | "plains" | "swamp"
                    ))
                {
                    return Err(invalid_artifact("sacrifice search needs exactly three ordered basic land types"));
                }
                Ok(())
            }
            Self::SacrificeSourceAtAttackerCounterThreshold { minimum } => {
                validate_positive_u32(*minimum, "attacker counter threshold must be positive").map_err(invalid_artifact)
            }
            Self::SacrificeSourceUnlessEscaped => Ok(()),
            Self::SacrificeSourceUnlessCastWith { color } => {
                if *color == ManaColor::Colorless {
                    return Err(invalid_artifact("entry sacrifice requires a mana color"));
                }
                Ok(())
            }
            Self::TransformSubtypeSet { subtype } if subtype == "human" => Ok(()),
            Self::TransformSubtypeSet { .. } => Err(invalid_artifact("unsupported mass transform subtype")),
            Self::SetPublicTapState { predicate, .. } => predicate.validate(),
            Self::TapTargetPlayerLandsAndEmptyMana { target: 0 } => Ok(()),
            Self::TapTargetPlayerLandsAndEmptyMana { .. } => {
                Err(invalid_artifact("tap and empty mana requires the first player target"))
            }
            Self::TapSelectionWhileSourceRemainsTapped { predicate } => {
                if predicate != &(ObjectPredicate { zones: vec![Zone::Battlefield],
                    types_all: vec![super::CardType::Artifact], exclude_source: true,
                    ..ObjectPredicate::default()
                }) {
                    return Err(invalid_artifact("tap-lock cohort requires all other artifacts"));
                }
                Ok(())
            }
            Self::TapPublicSetAndProhibitUntap { predicate, target_player, use_target_player_untap } => {
                if predicate.zones != [Zone::Battlefield]
                    || predicate.include_phased_out
                    || target_player.is_some_and(|target| target != 0)
                    || (*use_target_player_untap && target_player.is_none())
                {
                    return Err(invalid_artifact("invalid public tap and untap snapshot"));
                }
                predicate.validate()
            }
            Self::ScheduleExtraCombat { plan } => plan.validate(),
            Self::PreventCombatDamageFromTargetPlayersCreatures => Ok(()),
            Self::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::CurrentCreaturesAndPlayers
                    | DamagePreventionSubject::TargetAndCreaturesSharingColor { .. },
                mode,
                damage_kind,
                application_group,
                scope,
                aftermath,
            } => {
                if !matches!(mode, DamagePreventionMode::Amount { amount: AmountExpr::Fixed(_) })
                    || *damage_kind != DamagePreventionKind::Any
                    || application_group.is_some()
                    || scope.is_some()
                    || aftermath.is_some()
                {
                    return Err(invalid_artifact(
                        "current creature and player shields require an unfiltered fixed amount",
                    ));
                }
                let DamagePreventionMode::Amount { amount } = mode else { unreachable!() };
                validate_positive_amount_expr(amount, "damage prevention shield amount must be positive")
            }
            Self::CreateDamagePreventionShield {
                subject,
                mode,
                damage_kind,
                application_group,
                scope,
                aftermath,
            } => {
                if let Some(scope) = scope {
                    scope.validate()?;
                }
                if let Some(aftermath) = aftermath {
                    aftermath.validate(*subject)?;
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
                    DamagePreventionMode::All | DamagePreventionMode::NextInstance => Ok(()),
                    DamagePreventionMode::Amount { amount } => {
                        let source_pool = amount == &AmountExpr::Fixed(1)
                            && *damage_kind == DamagePreventionKind::Any
                            && application_group.is_none()
                            && aftermath.is_none()
                            && scope.as_ref() == Some(&super::prevention_scope::DamagePreventionScope::only_source());
                        if *subject == DamagePreventionSubject::Any && !source_pool {
                            return Err(invalid_artifact(
                                "finite damage prevention shield requires a single recipient or its exact source pool",
                            ));
                        }
                        validate_positive_amount_expr(
                            amount,
                            "damage prevention shield amount must be positive",
                        )
                    }
                }
            }
            Self::CreateDamageRedirection {
                scope,
                maximum_damage,
                consume_on_application,
                ..
            } => {
                if *consume_on_application && matches!(maximum_damage, Some(0)) {
                    return Err(invalid_artifact(
                        "damage redirection maximum_damage must be positive",
                    ));
                }
                if *consume_on_application && maximum_damage.is_none() {
                    return Err(invalid_artifact(
                        "consumable damage redirection requires maximum_damage",
                    ));
                }
                if !*consume_on_application && maximum_damage.is_some() {
                    return Err(invalid_artifact(
                        "non-consumable damage redirection must not set maximum_damage",
                    ));
                }
                if matches!(
                    scope,
                    DamageRedirectionScope::Subject {
                        subject: DamagePreventionSubject::Any
                            | DamagePreventionSubject::CurrentCreaturesAndPlayers
                            | DamagePreventionSubject::TargetAndCreaturesSharingColor { .. }
                    }
                ) {
                    return Err(invalid_artifact(
                        "damage redirection requires a single recipient",
                    ));
                }
                Ok(())
            }
            Self::MoveToOwnerLibrary { position, .. }
            | Self::PutGraveyardTargetsInLibrary { position, .. } => {
                if matches!(self, Self::PutGraveyardTargetsInLibrary {
                    scope: GraveyardTargetScope::AnnouncedPlayer, ..
                }) && *position != crate::game::state::LibraryPosition::Shuffle
                {
                    return Err(invalid_artifact("target player graveyard placement requires one shuffle"));
                }
                position.validate().map_err(invalid_artifact)
            }
            Self::MoveEnchantedCreature { destination, position } => match (destination, position) {
                (Zone::Hand, None)
                | (Zone::Library, Some(LibraryPosition::FromTop(3) | LibraryPosition::Shuffle)) => Ok(()),
                _ => Err(invalid_artifact("invalid enchanted creature move destination")),
            },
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
            Self::EncodeCipher | Self::CastEncodedCopy | Self::SiegeDefeatCast => Ok(()),
            Self::LinkedExileSetup { lifetime: ExileLinkLifetime::Encoded { .. }, .. } => {
                Err(invalid_artifact("generic linked exile cannot encode a spell"))
            }
            Self::LinkedExileSetup { lifetime: ExileLinkLifetime::Champion { .. }, .. } => {
                Err(invalid_artifact("champion links require a champion choice"))
            }
            Self::LinkedExileSetup { subject, lifetime } => match subject {
                LinkedExileSubject::SourceObject => Ok(()),
                LinkedExileSubject::AnnouncedOpponentNonlands | LinkedExileSubject::AnnouncedNonSagaNonlands => {
                    if *lifetime != ExileLinkLifetime::ReturnOnSourceDeparture {
                        return Err(invalid_artifact("announced opponent exile requires its source departure duration"));
                    }
                    Ok(())
                }
                LinkedExileSubject::GraveyardCreatures => {
                    if *lifetime != ExileLinkLifetime::LinkedSourceEffect {
                        return Err(invalid_artifact("graveyard exile cohort requires linked source lifetime"));
                    }
                    Ok(())
                }
                LinkedExileSubject::ZoneEntrant => {
                    if *lifetime != ExileLinkLifetime::ReturnOnSourceDeparture {
                        return Err(invalid_artifact("entrant link requires source departure"));
                    }
                    Ok(())
                }
                LinkedExileSubject::CombatDamageSource => {
                    if *lifetime != crate::game::state::ExileLinkLifetime::LinkedSourceEffect {
                        return Err(invalid_artifact("combat damage source blink requires linked source lifetime"));
                    }
                    Ok(())
                }
                LinkedExileSubject::SameNameNonlands { .. } => {
                    if *lifetime != crate::game::state::ExileLinkLifetime::ReturnOnSourceDeparture {
                        return Err(invalid_artifact("same-name linked exile requires a source-departure duration"));
                    }
                    Ok(())
                }
                LinkedExileSubject::DelayedBlinkSet { .. } => {
                    if *lifetime != ExileLinkLifetime::LinkedSourceEffect {
                        return Err(invalid_artifact("delayed blink needs independent source links"));
                    }
                    Ok(())
                }
                LinkedExileSubject::BattlefieldSet { .. } => {
                    if *lifetime != crate::game::state::ExileLinkLifetime::LinkedSourceEffect {
                        return Err(invalid_artifact("battlefield-set linked exile requires linked source lifetime"));
                    }
                    Ok(())
                }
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
            Self::ExileSameGraveyardThenDrain | Self::ExileGraveyardGroupWithLife { .. }
            | Self::ExileGraveyardGroupForCopies { .. } => Ok(()),
            Self::ExileGraveyardGroupForClue { token } => {
                if token.trim().is_empty() {
                    return Err(invalid_artifact("graveyard exile Clue requires a token definition"));
                }
                Ok(())
            }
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
            Self::BolsterArtifactTokenNames | Self::BolsterTappedCreatures => Ok(()),
            Self::Bolster { amount } => {
                validate_positive_u32(*amount, "bolster amount must be positive")
                    .map_err(invalid_artifact)
            }
            Self::ChooseTurnMana { amount } => {
                if !matches!(amount, AmountExpr::Fixed(1 | 2)
                    | AmountExpr::Captured(BoundAmountRef::CommittedEventAmount))
                {
                    return Err(invalid_artifact("unsupported retained mana operand"));
                }
                amount.validate()
            }
            Self::OfferManaForOpponentsIslands => Ok(()),
            Self::ChooseManaAmount { amount, combination, colors, restriction } => {
                amount.validate()?;
                let permitted = match (amount, restriction) {
                    (AmountExpr::PublicQuery { .. }, None) => !*combination && *colors == [true; 5],
                    (AmountExpr::Captured(BoundAmountRef::PaidObject {
                        characteristic: super::quantity::PaidObjectCharacteristic::ManaValue, ..
                    }), None) => *combination && *colors == [false, false, true, true, false],
                    (AmountExpr::Fixed(2 | 4), Some(ManaSpendRestriction::SpellSubtypesAny(subtypes))) =>
                        *combination && *colors == [true; 5] && subtypes.len() == 1 && subtypes[0] == "dragon",
                    _ => false,
                };
                if !permitted {
                    return Err(invalid_artifact("invalid variable or restricted mana choice"));
                }
                Ok(())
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
            Self::DiscardRandomAmount { amount } => {
                if !matches!(amount, AmountExpr::Captured(BoundAmountRef::AnnouncedX)) {
                    return Err(invalid_artifact("random discard needs the declared spell X"));
                }
                amount.validate()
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
            Self::DiscardDrawUpTo {
                maximum,
                draw_offset,
            } => {
                if matches!(maximum, Some(0)) {
                    return Err(invalid_artifact(
                        "discard_draw_up_to fixed maximum must be positive",
                    ));
                }
                if *draw_offset > 1 {
                    return Err(invalid_artifact(
                        "discard_draw_up_to draw_offset must be 0 or 1",
                    ));
                }
                Ok(())
            }
            Self::ShuffleHandThenDraw { .. } | Self::DiscardHandsDrawGreatest => Ok(()),
            Self::OptionalWholeHandRedraw { plan } => match plan {
                OptionalHandRedrawPlan::Table { draw, damage_to_discarding_opponents }
                    if *draw > 0 && *damage_to_discarding_opponents != Some(0) => Ok(()),
                OptionalHandRedrawPlan::ControllerForTargetDamage { target: 0 } => Ok(()),
                _ => Err(invalid_artifact("Optional hand redraw needs a positive fixed draw or its sole opponent target")),
            },
            Self::DiscardHandsThenDraw { players, .. } => {
                players.validate()?;
                if !is_player_recipient(players) {
                    return Err(invalid_artifact(
                        "discard hands then draw recipient must be a player recipient",
                    ));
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
            Self::SearchTargetNamedLibrary { name, .. } => {
                if name.trim().is_empty() {
                    return Err(invalid_artifact(
                        "target named library search requires a non-empty card name",
                    ));
                }
                Ok(())
            }
            Self::ProhibitControllerLandsNextUntap
            | Self::ProhibitSourceUntapDuringActorsNextUntap
            | Self::ProhibitUntapSnapshot { .. } => Ok(()),
            Self::ProhibitNextUntap { steps, .. } => {
                if *steps == 0 {
                    return Err(invalid_artifact(
                        "prohibit next untap steps must be positive",
                    ));
                }
                Ok(())
            }
            Self::ProhibitNextUntapEventObject { steps, .. } => {
                if !matches!(steps, 1 | 2) {
                    return Err(invalid_artifact(
                        "prohibit next untap event object steps must be 1 or 2",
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
            Self::CumulativeUpkeepObjects { cost_per_counter } => {
                use super::object_predicate::{ControllerRelation, SeatRelation};
                let exact = match cost_per_counter {
                    OptionalPaymentCost::Sacrifice { predicate, .. } => {
                        matches!(predicate.types_all.as_slice(), [CardType::Land | CardType::Creature])
                            && *predicate == ObjectPredicate {
                                zones: vec![Zone::Battlefield],
                                types_all: predicate.types_all.clone(),
                                controller: ControllerRelation::ContextController,
                                ..ObjectPredicate::default()
                            }
                    }
                    OptionalPaymentCost::Discard { predicate, .. } => *predicate == ObjectPredicate {
                        zones: vec![Zone::Hand], owner: Some(SeatRelation::ContextController),
                        ..ObjectPredicate::default()
                    },
                    _ => false,
                };
                if !exact {
                    return Err(invalid_artifact("cumulative upkeep needs controlled sacrifice objects or the payer's hand"));
                }
                cost_per_counter.validate()
            }
            Self::CumulativeUpkeepUnits { .. } => Ok(()),
            Self::CumulativeUpkeepAddMana { color } => {
                if *color != ManaColor::Red { return Err(invalid_artifact("unsupported cumulative upkeep mana color")); }
                Ok(())
            }
            Self::CumulativeUpkeepLife { life_per_counter } => {
                if *life_per_counter == 0 {
                    return Err(invalid_artifact("cumulative upkeep life price must be positive"));
                }
                Ok(())
            }
            Self::CumulativeUpkeepHybrid { colors }
                if colors[0] < colors[1] && !colors.contains(&ManaColor::Colorless) => Ok(()),
            Self::CumulativeUpkeepHybrid { .. } =>
                Err(invalid_artifact("hybrid upkeep requires two distinct colored mana symbols")),
            Self::CumulativeUpkeep { cost_per_counter } => validate_nonzero_mana_cost(
                *cost_per_counter,
                "cumulative upkeep cost per counter must be non-zero",
            ),
            Self::UntapControlledCreaturesOnAttack => Ok(()),
            Self::ScheduleDelayedTrigger { timing, ability_id, .. } => {
                if matches!(timing, DelayedScheduleTiming::SameTurnNextSpellCast {
                    scope: NextCastSpellScope::Creature | NextCastSpellScope::Noncreature, ..
                }) {
                    return Err(invalid_artifact("creature cast watcher requires repeating same-turn timing"));
                }
                if ability_id.trim().is_empty() {
                    return Err(invalid_artifact(
                        "delayed trigger ability id must be non-empty",
                    ));
                }
                Ok(())
            }
            Self::CounterStackFollowup { target, body, destination, follow_if_uncounterable, guard } => {
                use super::quantity::BoundAmountRef::CounterTargetManaValue;
                let exact_body = match (guard, body.as_slice()) {
                    (None, [Self::DamageTo { amount: 1.., recipient: RecipientRef::TargetController { slot: 0 } }])
                    | (None, [Self::GrantCastPermission {
                        grant: CastPermissionGrant::ProhibitCounterTargetControllerSpellsThisTurn,
                    }]) => true,
                    (None, [Self::OptionalControlled { optional }]) => optional.is_counter_controller_draw(),
                    (None, [Self::DrawFor { amount: 1, recipient: RecipientRef::TargetController { slot: 0 } }])
                    | (Some(CounterSpellGuard::JacePlaneswalker), [Self::Library {
                        instruction: super::library::LibraryInstruction::Scry { count: 2 },
                    }])
                    | (Some(CounterSpellGuard::LegendaryCreature), [Self::TemptWithTheRing])
                    | (Some(CounterSpellGuard::ManaValueAtMostThree), [Self::Proliferate])
                    | (None, [Self::DrawAmount { amount: AmountExpr::Captured(CounterTargetManaValue) }])
                    | (None, [Self::GainLifeAmount {
                        recipient: RecipientRef::TargetController { slot: 0 },
                        amount: AmountExpr::Captured(CounterTargetManaValue),
                    }])
                    | (None, [Self::AddSourceCountersAmount {
                        kind: CounterKind::PlusOnePlusOne, amount: AmountExpr::Captured(CounterTargetManaValue),
                    }])
                    | (None, [Self::CreateTokenAmount {
                        amount: AmountExpr::Captured(CounterTargetManaValue), recipient: None,
                        tapped: false, attacking: false, cleanup: None, ..
                    }])
                    | (None, [Self::CreateTokenDynamicPT {
                        amount: AmountExpr::Fixed(1),
                        power_expr: Some(AmountExpr::Captured(CounterTargetManaValue)),
                        toughness_expr: Some(AmountExpr::Captured(CounterTargetManaValue)),
                        recipient: None, tapped: false, attacking: false, cleanup: None, ..
                    }]) => true,
                    (None, [Self::PlacePlayerCountersAmount {
                        recipient: RecipientRef::Controller, counter,
                        amount: AmountExpr::Captured(CounterTargetManaValue),
                    }]) => *counter == PlayerCounterName::energy(),
                    _ => false,
                };
                if guard.is_some() && !*follow_if_uncounterable {
                    return Err(invalid_artifact("spell snapshot guard requires a valid targeted spell"));
                }
                if *follow_if_uncounterable
                    && (*target != 0 || *destination != CounterTargetDestination::Graveyard || !exact_body)
                {
                    return Err(invalid_artifact("unsupported unconditional counter followup"));
                }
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
            Self::PlaceCountersOnTargetPlayerSet { predicate, count, .. } => {
                validate_battlefield_predicate(predicate).map_err(invalid_artifact)?;
                if predicate.controller != super::object_predicate::ControllerRelation::Any
                    || predicate.controller_seat.is_some()
                {
                    return Err(invalid_artifact("target-player counter set conflicts with controller filter"));
                }
                validate_positive_u32(*count, "counter count must be positive")
                    .map_err(invalid_artifact)
            }
            Self::PlaceCountersThenFollowup { .. } => Ok(()),
            Self::PlaceCounterGroup { include_source, kind, count } => {
                if matches!((*include_source, *kind, *count),
                    (true, CounterKind::MinusOneMinusOne | CounterKind::PlusOnePlusOne, 1)
                    | (false, CounterKind::PlusOnePlusOne, 1..=3))
                {
                    Ok(())
                } else {
                    Err(invalid_artifact("unsupported fixed grouped counter amount or kind"))
                }
            }
            Self::PlaceScaledCountersOnThreeCreatures => Ok(()),
            Self::PlaceCounterGroups { placements } => match placements {
                [(CounterKind::PlusOnePlusOne,1),(CounterKind::PlusOnePlusOne,1)]
                | [(CounterKind::PlusOnePlusOne,1),(CounterKind::Charge,2)] => Ok(()),
                _ => Err(invalid_artifact("unsupported paired counter placements")),
            },
            Self::PlaceCountersOnSet {
                predicate, count, ..
            } => {
                validate_battlefield_predicate(predicate).map_err(invalid_artifact)?;
                validate_positive_u32(*count, "counter count must be positive")
                    .map_err(invalid_artifact)
            }
            Self::CounterOtherCreaturesByToughness
            | Self::CounterControlledCreaturesByPowerAboveBase
            | Self::CounterCreaturesThatAttacked
            | Self::CounterQualifiedAttackers
            | Self::DoubleEnchantedPlusCounters
            | Self::CounterEquippedCreatureBySubtype
            | Self::CounterEnchantedPermanentByEntryX
            | Self::CounterSourceByArrivalCount => Ok(()),
            Self::DoubleCountersOnSet { predicate, .. } => {
                validate_battlefield_predicate(predicate).map_err(invalid_artifact)
            }
            Self::PlacePlayerCountersAmount {
                recipient, amount, ..
            } => {
                recipient.validate()?;
                if !is_player_recipient(recipient) {
                    return Err(invalid_artifact(
                        "player counter recipient must be a player recipient",
                    ));
                }
                validate_positive_amount_expr(amount, "player counter amount must be positive")
            }
            Self::PlaceCountersOnSetAmount {
                predicate, amount, ..
            } => {
                validate_battlefield_predicate(predicate).map_err(invalid_artifact)?;
                validate_positive_amount_expr(amount, "counter amount must be positive")
            }
            Self::AddManaForEntryLandSubtype { subtype, .. } => {
                if subtype != "mountain" {
                    return Err(invalid_artifact("unsupported land subtype on entry mana"));
                }
                Ok(())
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
            Self::ReanimateAfterMill | Self::BounceForPowerCounters |
            Self::ReanimateAttacking | Self::OfferLifeToCounterCast { .. }
            | Self::DrawOpponentHandSurplus | Self::DrawTargetOpponentHandSurplus
            | Self::SpareBeforeDestruction { .. }
            | Self::ChoosePublicObject { .. } => Ok(()),
            Self::ChooseControlRecipient { target: ControlTarget::Source | ControlTarget::Target { slot: 0 } } => Ok(()),
            Self::ChooseControlRecipient { .. } => Err(invalid_artifact("control recipient accepts only its single permanent slot")),
            Self::CollectiveSourceDamage { amount, opponents_only, result } => {
                use super::library::MillPlayer;
                let valid = match (*opponents_only, *amount, result.as_slice()) {
                    (true, 4 | 5, [Self::SacrificeSource])
                    | (false, 5, [Self::DrawFor {
                        amount: 3, recipient: RecipientRef::AnnouncedTarget { slot: 0 }
                    }])
                    | (false, 6, [Self::Library { instruction: LibraryInstruction::Mill {
                        count: 6, player: MillPlayer::Target { slot: 0 },
                    }}]) => true,
                    (false, 6, [Self::DestructionBatch { batch: DestructionBatch {
                        recipients: RecipientRef::Battlefield { predicate },
                        regeneration: RegenerationPolicy::Prohibited,
                    }}]) => *predicate == (ObjectPredicate {
                        zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                        ..Default::default()
                    }),
                    _ => false,
                };
                if !valid { return Err(invalid_artifact("Invalid collective damage result")); }
                result[0].validate()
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
            Self::ExchangePermanentControl { left, right } => {
                if left == right {
                    return Err(invalid_artifact(
                        "exchange_permanent_control requires two distinct permanent references",
                    ));
                }
                Ok(())
            }
            Self::RestoreCreatureControlToOwners | Self::RestorePermanentControlToOwners
            | Self::RestoreNontokenPermanentControlToOwners | Self::GiveOtherControlledPermanents
            | Self::GainControlAnnouncedCreatures | Self::GainControlAnnouncedPermanents => Ok(()),
            Self::GainControlSet {
                predicate,
                duration,
                untap,
                untap_before_control,
                ..
            } => {
                predicate.validate()?;
                if !matches!(duration, Duration::UntilEndOfTurn | Duration::ZoneObject) {
                    return Err(invalid_artifact(
                        "gain_control_set duration must be until_end_of_turn or zone_object",
                    ));
                }
                if predicate.zones != [Zone::Battlefield] {
                    return Err(invalid_artifact(
                        "gain_control_set predicate zones must be [battlefield]",
                    ));
                }
                if predicate.include_phased_out {
                    return Err(invalid_artifact(
                        "gain_control_set does not admit include_phased_out predicates",
                    ));
                }
                if !*untap && *untap_before_control {
                    return Err(invalid_artifact(
                        "gain_control_set untap_before_control requires untap=true",
                    ));
                }
                Ok(())
            }
            Self::GiveControl {
                target,
                recipient,
                duration,
            } => {
                if *recipient == RecipientRef::OccurrenceController {
                    if *target == ControlTarget::Source && *duration == Duration::ZoneObject {
                        return Ok(());
                    }
                    return Err(invalid_artifact("occurrence controller must receive the source zone object"));
                }
                if let RecipientRef::UniquePlayerMaximum { metric } = recipient {
                    if *target != ControlTarget::Source || *duration != Duration::ZoneObject {
                        return Err(invalid_artifact("unique maximum must control the source zone object"));
                    }
                    return super::quantity::PublicCondition::UniquePlayerMaximum {
                        metric: metric.clone(),
                    }.validate_stable();
                }
                if !matches!(duration, Duration::UntilEndOfTurn | Duration::ZoneObject) {
                    return Err(invalid_artifact(
                        "give_control duration must be until_end_of_turn or zone_object",
                    ));
                }
                if !matches!(
                    recipient,
                    RecipientRef::AnnouncedTarget { .. } | RecipientRef::TargetController { .. }
                ) {
                    return Err(invalid_artifact(
                        "give_control recipient must be announced_target or target_controller",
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
            Self::ReanimateDepartedPermanent => Ok(()),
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
            Self::CreateAttackingOpponentToken { token }
            | Self::CreateDeclaredAttackerToken { token, .. }
            | Self::CreateTokenIfCastSpellAllColors { token }
            | Self::CreateTokensForPlayerTotals { token, .. }
            | Self::CreateTokensForDepartureCounters { token } => {
                if token.trim().is_empty() {
                    return Err(invalid_artifact("departure token creation requires a token definition"));
                }
                Ok(())
            }
            Self::CreateTokenBySourceCounterThreshold { token, minimum, .. } => {
                if token.trim().is_empty() || *minimum == 0 {
                    return Err(invalid_artifact("source counter threshold requires a definition and positive threshold"));
                }
                Ok(())
            }
            Self::CreatePromisedToken { token } => {
                if token.trim().is_empty() { return Err(invalid_artifact("promised token requires a definition")); }
                Ok(())
            }
            Self::InvestigateSequential { clue_token, count } => {
                if clue_token.trim().is_empty() {
                    return Err(invalid_artifact(
                        "investigate_sequential requires a non-empty clue_token id",
                    ));
                }
                if let InvestigateCount::Amount { expr } = count {
                    expr.validate()?;
                    if matches!(expr, AmountExpr::Fixed(n) if *n <= 0) {
                        return Err(invalid_artifact(
                            "investigate_sequential fixed count must be positive",
                        ));
                    }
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
            Self::RevealColoredHandThenEffect { color, followup } => match followup {
                ColoredHandFollowup::GainLife { coefficient } => {
                    if color.is_none() {
                        return Err(invalid_artifact(
                            "reveal_colored_hand gain_life requires a reveal color",
                        ));
                    }
                    if *coefficient <= 0 {
                        return Err(invalid_artifact(
                            "reveal_colored_hand gain_life coefficient must be positive",
                        ));
                    }
                    Ok(())
                }
                ColoredHandFollowup::DealDamage { coefficient, .. } => {
                    if color.is_none() {
                        return Err(invalid_artifact(
                            "reveal_colored_hand deal_damage requires a reveal color",
                        ));
                    }
                    if *coefficient <= 0 {
                        return Err(invalid_artifact(
                            "reveal_colored_hand deal_damage coefficient must be positive",
                        ));
                    }
                    Ok(())
                }
                ColoredHandFollowup::CounterUnlessPay {
                    generic_coefficient,
                    ..
                } => {
                    if color.is_none() {
                        return Err(invalid_artifact(
                            "reveal_colored_hand counter_unless_pay requires a reveal color",
                        ));
                    }
                    if *generic_coefficient == 0 {
                        return Err(invalid_artifact(
                            "reveal_colored_hand counter_unless_pay generic_coefficient must be positive",
                        ));
                    }
                    Ok(())
                }
                ColoredHandFollowup::ModifyTargetStatsUntilEndOfTurn { .. } => {
                    if color.is_none() {
                        return Err(invalid_artifact(
                            "reveal_colored_hand modify_stats requires a reveal color",
                        ));
                    }
                    Ok(())
                }
                ColoredHandFollowup::MatchingManaValueTreasures {
                    maximum,
                    treasure_token,
                } => {
                    if color.is_some() {
                        return Err(invalid_artifact(
                            "reveal_colored_hand matching_mana_value_treasures must not specify a color",
                        ));
                    }
                    if *maximum == 0 || *maximum > 5 {
                        return Err(invalid_artifact(
                            "reveal_colored_hand matching_mana_value_treasures maximum must be in 1..=5",
                        ));
                    }
                    if treasure_token.trim().is_empty() {
                        return Err(invalid_artifact(
                            "reveal_colored_hand matching_mana_value_treasures requires a non-empty treasure_token id",
                        ));
                    }
                    Ok(())
                }
                ColoredHandFollowup::BeholdSubtypeTreasure {
                    subtype,
                    treasure_token,
                } => {
                    if color.is_some() {
                        return Err(invalid_artifact(
                            "reveal_colored_hand behold_subtype_treasure must not specify a color",
                        ));
                    }
                    if subtype.is_empty() || subtype.trim() != subtype {
                        return Err(invalid_artifact(
                            "reveal_colored_hand behold_subtype_treasure requires a non-empty trimmed subtype",
                        ));
                    }
                    if treasure_token.trim().is_empty() {
                        return Err(invalid_artifact(
                            "reveal_colored_hand behold_subtype_treasure requires a non-empty treasure_token id",
                        ));
                    }
                    Ok(())
                }
            },
            Self::ManifestDreadWithCounters { count } if *count > 0 => Ok(()),
            Self::ManifestDreadWithCounters { .. } => Err(invalid_artifact("manifest dread counter count must be positive")),
            Self::ManifestTopWithCounters { amount } => match amount {
                AmountExpr::Fixed(1 | 2) | AmountExpr::Captured(BoundAmountRef::AnnouncedX) => Ok(()),
                _ => Err(invalid_artifact("unsupported manifest counter amount")),
            },
            Self::Discover { amount, tapped_treasure_difference } => {
                amount.validate()?;
                if tapped_treasure_difference.as_ref().is_some_and(|token| {
                    token.is_empty() || !matches!(amount, AmountExpr::Fixed(1..))
                }) {
                    return Err(invalid_artifact("Discover treasure difference requires a fixed ceiling and token"));
                }
                Ok(())
            },
            Self::ReturnOwnCommanderToHand
            | Self::DrawAndLoseLifeByOwnedCommanderManaValue => Ok(()),
            Self::KinshipReveal { followup } => {
                if followup.is_empty() || followup.len() > 3 {
                    return Err(invalid_artifact(
                        "kinship reveal requires 1 to 3 followup operations",
                    ));
                }
                for op in followup {
                    op.validate()?;
                }
                Ok(())
            }
            Self::Populate
            | Self::PopulateWithHasteAndCleanup
            | Self::LoseLifeForTargetSpellManaValue
            | Self::ChangeSingleSpellTarget
            | Self::RedirectStackTargetToSource { .. }
            | Self::ChangeSingleStackTarget
            | Self::ChooseNewStackTargets
            | Self::CopyStackItem { .. }
            | Self::PhaseOutTargets {}
            | Self::PhaseOutControlledLands
            | Self::UntapAndHoldCreaturesWithTimeCounters
            | Self::PhaseOutTargetWhileSourceControlled
            | Self::PhaseOutEquippedCreature
            | Self::PhaseOutPermanent { .. }
            | Self::Goad { .. }
            | Self::GoadCreatures { .. }
            | Self::Detain { .. }
            | Self::DetainOpponentsNonlands { .. }
            | Self::Suspect { .. }
            | Self::ManifestTop
            | Self::ManifestTopTwo | Self::ManifestHand | Self::CloakTop | Self::CloakTopFiveChooseTwo
            | Self::ManifestDread
            | Self::ManifestDreadAttachSource
            | Self::ManifestForTargetController { .. }
            | Self::ManifestTopAttachSourceAsAura
            | Self::DistributeCounters { .. }
            | Self::PlaceSourceDepartureCounters { .. }
            | Self::OfferModularCounterTransfer { .. }
            | Self::OfferGraftCounterMovement
            | Self::ChooseMyriadTokenDestinations
            | Self::EncoreTokens
            | Self::Extort
            | Self::PrepareSource
            | Self::PrepareTarget { .. }
            | Self::SoulbondChoice
            | Self::UntapTarget { .. }
            | Self::UntapSource
            | Self::UntapTappedEntrant
            | Self::ControllerHexproofUntilEndOfTurn
            | Self::AdditionalLandPlay
            | Self::AddOneMana
            | Self::ReturnToHand { .. }
            | Self::ReturnElfCardAndGainPowerLife { .. }
            | Self::ExileCreatureAndLoseToughnessLifeWithoutHuman { .. }
            | Self::ReturnSpellToHand { .. }
            | Self::ReturnOpponentSpellOrNonlandToHand
            | Self::MoveSpellOrPermanent { .. }
            | Self::Destroy { .. }
            | Self::Exile { .. }
            | Self::ExileOwnGraveyardPermanentForPlay
            | Self::ExileSourceWithAttacker
            | Self::ExileBelowRevealedManaValue
            | Self::ExileTargetUpToRevealedPower
            | Self::AirbendTargets { .. }
            | Self::ReanimateSourceTapped
            | Self::DestroyAttachedSet { .. }
            | Self::UnearthSource
            | Self::FlipSourcePermanent
            | Self::SolveCase
            | Self::Transform { .. }
            | Self::MadnessCastChoice { .. }
            | Self::TapTarget { .. }
            | Self::ApplyCreatureClause { .. }
            | Self::PlaceCounterKindsOnAnnouncedGroups { .. }
            | Self::SetAnnouncedTargetsTapped { .. }
            | Self::TapAnnouncedPermanentsOfTargetPlayer
            | Self::TapWhileSourceControlled { .. }
            | Self::ReturnAnnouncedGraveyardTargetsToHand
            | Self::MoveAnnouncedTargets { .. }
            | Self::TapTargetWhileSourceRemainsTapped { .. }
            | Self::TapTargetForManaValue
            | Self::Regenerate { .. }
            | Self::RegenerateSource
            | Self::RegenerateControlledCreatures
            | Self::GrantDeclarationRestriction { .. }
            | Self::GrantSelfDeclarationRestriction { .. }
            | Self::CreaturePowerDamage { .. }
            | Self::Explore
            | Self::ShuffleTargetIntoOwnerLibrary { .. }
            | Self::CounterAbilityAndDestroySource
            | Self::CounterStackTarget { .. }
            | Self::ExileAnnouncedSpells
            | Self::ExileOtherSpellsThenCounterAbilities
            | Self::CounterOpponentsStackAbilities
            | Self::AttachSource { .. }
            | Self::UnattachSource
            | Self::ControlledAttachmentSet { .. }
            | Self::ModifySource { .. }
            | Self::SacrificeSource
            | Self::SacrificeSourceByCurrentController
            | Self::ReturnSourceToHand
            | Self::ModifyBoundAttacker { .. }
            | Self::GrantMenaceToAttackRecipientGroup
            | Self::ModifyOtherDeclaredAttackers { .. }
            | Self::ModifyOtherCreaturesAttackingOpponents { .. }
            | Self::ModifyAttackersWithArtifactEntryBonus { .. }
            | Self::ShareCombatKeywords { .. }
            | Self::GrantZoneObjectKeyword { .. }
            | Self::ProhibitRegenerationThisTurn { .. }
            | Self::ModifySourcePerDistinctDefendingPlayer
            | Self::ModifySourceAttachment { .. }
            | Self::UntapSourceAttachment { .. }
            | Self::RegenerateSourceAttachment { .. }
            | Self::GrantSourceAttachmentDeclarationRestriction { .. }
            | Self::ExileSourceAttachment { .. }
            | Self::DestroySourceAttachment { .. }
            | Self::TapSourceAttachment { .. }
            | Self::TapEventObject { .. }
            | Self::PhaseOutSource
            | Self::ApplyDelayedReferredObject { .. }
            | Self::ExileDeathArrivals
            | Self::ExileDeathArrivalsThenReturnTargetToHand { .. }
            | Self::ShuffleTargetIntoLibraryThenOwnerDiscovers { .. }
            | Self::ReanimateGraveyardTargetsWithSelfDamage
            | Self::ExileDiscardedCardForPlay { .. }
            | Self::AttachTargetEquipment { .. }
            | Self::AttachTargetAuraOrEquipment
            | Self::AttachSourceAura
            | Self::AttachTargetToEntry { .. }
            | Self::AttachSourceToEntry
            | Self::AttachEntryToTarget { .. }
            | Self::ReturnCounterlessDeathTapped
            | Self::ReturnDeathArrivalTappedToOwner
            | Self::ReanimateDeathArrivalAndAttachEquipment
            | Self::ReturnControlledDeathWithFlyingCounter
            | Self::ReanimateSmallGraveyardCreaturesThenCounter
            | Self::ReanimateSourceUntapped
            | Self::Exploit
            | Self::SpellAscend
            | Self::TemptWithTheRing
            | Self::VentureIntoDungeon | Self::VentureIntoUndercity
            | Self::TakeInitiative
            | Self::Proliferate | Self::ProliferateForCreatureArrivals | Self::ProliferateThenPhaseOut | Self::TimeTravel
            | Self::AdjustTargetCounterKinds | Self::AdjustOneTargetCounter { .. }
            | Self::UntapControlledCreaturesAfterDungeon => Ok(()),
            Self::AdjustTargetTimeCountersWithX { .. }
            | Self::AdjustTimeCountersAcrossZones { amount: 1.., .. } => Ok(()),
            Self::AdjustTimeCountersAcrossZones { amount: 0, .. } =>
                Err(invalid_artifact("time-counter adjustment must be positive")),
            Self::ChooseUntapLands { maximum, .. } => {
                if *maximum == 0 || *maximum > 10 {
                    return Err(invalid_artifact(
                        "ChooseUntapLands maximum must be in 1..=10",
                    ));
                }
                Ok(())
            }
            Self::CastTargetedGraveyardSpell {
                source,
                subtype,
                ..
            } => {
                if let Some(sub) = subtype
                    && sub.trim().is_empty()
                {
                    return Err(invalid_artifact(
                        "CastTargetedGraveyardSpell subtype must be non-empty",
                    ));
                }
                if let GraveyardSpellSource::ChooseFromGraveyard {
                    types_any: choose_types,
                    ..
                } = source
                    && choose_types.is_empty()
                    && subtype.is_none()
                {
                    return Err(invalid_artifact(
                        "CastTargetedGraveyardSpell ChooseFromGraveyard requires types_any or subtype",
                    ));
                }
                Ok(())
            }
            Self::CastFromTopLibrary { .. }
            | Self::DungeonRunestoneCaverns | Self::DungeonMadWizardLair
            | Self::DungeonThroneOfTheDeadThree
            | Self::PublicLibraryPiles { .. }
            | Self::SearchDepartedNameAcrossZones { .. } => Ok(()),
            Self::BoundedHandCast { .. } => {
                self.bounded_cast_origin().map(|_| ()).ok_or_else(|| invalid_artifact(
                    "bounded casting requires a supported immediate origin and ceiling",
                ))
            }
            Self::GrantCastPermission { grant } => grant.validate(),
            Self::ExileTopAndChooseForPlay { count, .. } => {
                if *count == 0 {
                    return Err(invalid_artifact(
                        "exile-top chosen-play count must be positive",
                    ));
                }
                Ok(())
            }
            Self::ModifySelectionCharacteristics {
                predicate,
                target_player,
                until_controller_next_turn,
                remove_all_abilities,
                retain_types,
                retain_creature_subtypes,
                base_power,
                base_toughness,
                card_types,
                colors,
                subtypes,
                keywords,
                ..
            } => {
                predicate.validate()?;
                if target_player.is_some() || *until_controller_next_turn {
                    let form_matches = if *until_controller_next_turn {
                        !*remove_all_abilities && *base_power == Some(1) && *base_toughness == Some(1)
                            && card_types.is_none() && colors.is_none() && subtypes.is_none()
                    } else if subtypes.is_some() {
                        *remove_all_abilities && *base_power == Some(1) && *base_toughness == Some(1)
                            && card_types.is_none()
                            && colors.as_deref() == Some(&[ManaColor::Blue][..])
                            && subtypes.as_ref().is_some_and(|names| names.len() == 1 && names[0] == "frog")
                    } else {
                        *remove_all_abilities && *base_power == Some(0) && *base_toughness == Some(2)
                            && card_types.is_none() && colors.is_none() && subtypes.is_none()
                    };
                    if *target_player != Some(0) || !form_matches
                        || !keywords.is_empty() || *retain_types || *retain_creature_subtypes
                        || predicate != &(ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            controller: super::object_predicate::ControllerRelation::ContextController,
                            types_all: vec![CardType::Creature],
                            ..Default::default()
                        })
                    {
                        return Err(invalid_artifact("invalid targeted creature selection form"));
                    }
                }
                if base_power.is_some() != base_toughness.is_some() {
                    return Err(invalid_artifact(
                        "ModifySelectionCharacteristics requires base_power and base_toughness together",
                    ));
                }
                if let Some(types) = card_types {
                    let mut seen = BTreeSet::new();
                    if types.is_empty() || types.iter().any(|t| !seen.insert(*t)) {
                        return Err(invalid_artifact(
                            "ModifySelectionCharacteristics requires non-empty unique card_types",
                        ));
                    }
                }
                if let Some(cols) = colors {
                    let mut seen = BTreeSet::new();
                    if cols.contains(&ManaColor::Colorless)
                        || cols.iter().any(|c| !seen.insert(*c))
                    {
                        return Err(invalid_artifact(
                            "ModifySelectionCharacteristics requires unique non-colorless colors",
                        ));
                    }
                }
                if let Some(subs) = subtypes {
                    let mut seen = BTreeSet::new();
                    for sub in subs {
                        if sub.is_empty()
                            || sub.trim() != sub
                            || *sub != sub.to_ascii_lowercase()
                            || !seen.insert(sub.as_str())
                        {
                            return Err(invalid_artifact(
                                "ModifySelectionCharacteristics requires non-empty unique lowercase subtypes",
                            ));
                        }
                    }
                }
                if !crate::game::layers::keywords_unique(keywords) {
                    return Err(invalid_artifact(
                        "duplicate keyword in ModifySelectionCharacteristics",
                    ));
                }
                Ok(())
            }
            Self::ModifyTargetCharacteristics {
                target,
                until_controller_next_turn,
                persistent,
                retain_types,
                retain_creature_subtypes,
                remove_all_abilities,
                derived_base,
                base_power,
                base_toughness,
                card_types,
                colors,
                subtypes,
                keywords,
                ..
            } => {
                if *until_controller_next_turn && (*target != 0 || *persistent || !*retain_types
                    || !*retain_creature_subtypes || *remove_all_abilities || !keywords.is_empty()
                    || colors.is_some() || subtypes.is_some()
                    || card_types.as_deref() != Some(&[CardType::Artifact, CardType::Creature][..])
                    || !matches!(derived_base, Some(AmountExpr::Captured(BoundAmountRef::TargetCharacteristic {
                        slot: 0, characteristic: super::quantity::PaidObjectCharacteristic::ManaValue
                    }))))
                {
                    return Err(invalid_artifact("invalid controller-turn target animation"));
                }
                if let Some(amount) = derived_base {
                    use super::quantity::{
                        AmountArithmetic, ObjectRead, PaidObjectCharacteristic, QueryDomain,
                        QueryReduction,
                    };
                    amount.validate()?;
                    let supported = match amount {
                        AmountExpr::Captured(BoundAmountRef::TargetCharacteristic {
                            slot, characteristic: PaidObjectCharacteristic::ManaValue,
                        }) => slot == target,
                        AmountExpr::Adjusted { expr, arithmetic } => {
                            (matches!(expr.as_ref(), AmountExpr::Captured(BoundAmountRef::AnnouncedX))
                                && *arithmetic == (AmountArithmetic { offset: 1, ..Default::default() }))
                                || self.is_gate_count_land_animation()
                        }
                        AmountExpr::PublicQuery { quantity, read: ObjectRead::Current } => {
                            quantity.domain == QueryDomain::Battlefield
                                && quantity.reduction == QueryReduction::Count
                                && quantity.predicate == (ObjectPredicate {
                                    zones: vec![Zone::Battlefield],
                                    controller: super::object_predicate::ControllerRelation::ContextController,
                                    types_all: vec![CardType::Enchantment],
                                    ..Default::default()
                                })
                        }
                        _ => false,
                    };
                    if !supported || base_power.is_some() || base_toughness.is_some() {
                        return Err(invalid_artifact("unsupported or ambiguous derived target base"));
                    }
                }
                let zero_power_only = *base_power == Some(0) && base_toughness.is_none()
                    && *target == 0 && !*until_controller_next_turn && !*persistent
                    && derived_base.is_none() && card_types.is_none() && colors.is_none()
                    && subtypes.is_none() && keywords.is_empty() && !*retain_types
                    && !*retain_creature_subtypes && !*remove_all_abilities;
                if base_power.is_some() != base_toughness.is_some() && !zero_power_only {
                    return Err(invalid_artifact(
                        "ModifyTargetCharacteristics requires a paired base or zero power only",
                    ));
                }
                if let Some(types) = card_types {
                    let mut seen = BTreeSet::new();
                    if types.is_empty() || types.iter().any(|t| !seen.insert(*t)) {
                        return Err(invalid_artifact(
                            "ModifyTargetCharacteristics requires non-empty unique card_types",
                        ));
                    }
                }
                if let Some(cols) = colors {
                    let mut seen = BTreeSet::new();
                    if cols.contains(&ManaColor::Colorless)
                        || cols.iter().any(|c| !seen.insert(*c))
                    {
                        return Err(invalid_artifact(
                            "ModifyTargetCharacteristics requires unique non-colorless colors",
                        ));
                    }
                }
                if let Some(subs) = subtypes {
                    let mut seen = BTreeSet::new();
                    for sub in subs {
                        if sub.is_empty()
                            || sub.trim() != sub
                            || *sub != sub.to_ascii_lowercase()
                            || !seen.insert(sub.as_str())
                        {
                            return Err(invalid_artifact(
                                "ModifyTargetCharacteristics requires non-empty unique lowercase subtypes",
                            ));
                        }
                    }
                }
                if !crate::game::layers::keywords_unique(keywords) {
                    return Err(invalid_artifact(
                        "duplicate keyword in ModifyTargetCharacteristics",
                    ));
                }
                Ok(())
            }
            Self::RecycleGraveyardsIntoLibraries { players, .. } => {
                players.validate()?;
                if matches!(self, Self::RecycleGraveyardsIntoLibraries {
                    placement: RecycleLibraryPlacement::ShuffleGainLifePerArrival, ..
                }) && !matches!(self, Self::RecycleGraveyardsIntoLibraries {
                    players: RecipientRef::Controller, include_hand: false, include_source: false,
                    nonland_only: true, return_owned_commanders: false,
                    placement: RecycleLibraryPlacement::ShuffleGainLifePerArrival,
                }) {
                    return Err(invalid_artifact("arrival life requires the controller's nonland graveyard"));
                }
                let arrival_owner = matches!(self, Self::RecycleGraveyardsIntoLibraries {
                    players: RecipientRef::OccurrenceOwner,
                    include_hand: false, include_source: false, nonland_only: false,
                    return_owned_commanders: false, placement: RecycleLibraryPlacement::Shuffle,
                });
                if !is_player_recipient(players) && !arrival_owner {
                    return Err(invalid_artifact(
                        "recycle graveyards recipient must be a player recipient or an exact arrival owner",
                    ));
                }
                Ok(())
            }
            Self::ReturnRandomGraveyardCards {
                count,
                subject,
                subtype,
                creature_to_battlefield,
            } => {
                match count {
                    RandomGraveyardCount::Fixed(0) => {
                        return Err(invalid_artifact(
                            "return random graveyard cards requires count >= 1",
                        ));
                    }
                    RandomGraveyardCount::CastXEffectAmount { coefficient: 0 } => {
                        return Err(invalid_artifact(
                            "return random graveyard cards cast_x_effect_amount requires coefficient >= 1",
                        ));
                    }
                    _ => {}
                }
                if let Some(sub) = subtype
                    && sub.trim().is_empty()
                {
                    return Err(invalid_artifact(
                        "return random graveyard cards subtype must be non-empty",
                    ));
                }
                if *creature_to_battlefield && *subject != RandomGraveyardSubject::Card {
                    return Err(invalid_artifact(
                        "return random graveyard cards creature_to_battlefield requires subject=card",
                    ));
                }
                Ok(())
            }
            Self::GainClassLevel { level } => {
                if *level < 2 {
                    return Err(invalid_artifact("gain class level requires level >= 2"));
                }
                Ok(())
            }
            Self::Connive {
                card,
                player,
                count,
            } => {
                if *count == 0 {
                    return Err(invalid_artifact("connive requires count >= 1"));
                }
                if *card == ConniveCardRef::EquippedCombatDealer
                    && (*player != ConnivePlayerRef::SourceConniveController || *count != 1)
                {
                    return Err(invalid_artifact("equipped connive uses its dealt amount and wearer controller"));
                }
                if let (
                    ConniveCardRef::Target { slot: card_slot },
                    ConnivePlayerRef::TargetCurrentController { slot: player_slot },
                ) = (card, player)
                    && card_slot != player_slot
                {
                    return Err(invalid_artifact(
                        "connive target card slot must match target_current_controller player slot",
                    ));
                }
                Ok(())
            }
            Self::SetTargetBasicLandType { target, duration, .. } => {
                if *target != 0 || !matches!(duration,
                    Duration::UntilEndOfTurn | Duration::ZoneObject | Duration::UntilRecipientControllerUntap
                        | Duration::UntilSourceLeaves | Duration::UntilSourceBattlefieldExit)
                {
                    return Err(invalid_artifact("invalid target basic land type duration or slot"));
                }
                Ok(())
            }
            Self::ChooseBasicLandType { choices, .. } => {
                if choices
                    .iter()
                    .enumerate()
                    .any(|(i, c)| choices[..i].contains(c))
                {
                    return Err(invalid_artifact(
                        "choose_basic_land_type choices must be unique",
                    ));
                }
                Ok(())
            }
            Self::ChooseCreatureType { excluded, effect } => {
                if let Some(excluded) = excluded {
                    if excluded.is_empty()
                        || excluded.trim() != excluded
                        || excluded.chars().count() > MAX_CREATURE_TYPE_LEN
                        || excluded.chars().any(char::is_control)
                    {
                        return Err(invalid_artifact(
                            "excluded creature type must be nonempty, trimmed, bounded, and free of control characters",
                        ));
                    }
                    if !matches!(effect, CreatureTypeChoiceEffect::SetSubtypes { .. }) {
                        return Err(invalid_artifact(
                            "excluded creature type is only valid for set_subtypes",
                        ));
                    }
                }
                match effect {
                    CreatureTypeChoiceEffect::SetSubtypes { .. }
                    | CreatureTypeChoiceEffect::Destroy { .. }
                    | CreatureTypeChoiceEffect::ApnapGraveyardReturn => Ok(()),
                    CreatureTypeChoiceEffect::TreasureForControlledCreatures { token } =>
                        if token.is_empty() { Err(invalid_artifact("chosen-type Treasure requires a token definition")) }
                        else { Ok(()) },
                    CreatureTypeChoiceEffect::ModifyMatching {
                        power, toughness, ..
                    } => {
                        if matches!(power, CreatureTypeAmount::CastX { coefficient: 0 })
                            || matches!(toughness, CreatureTypeAmount::CastX { coefficient: 0 })
                        {
                            return Err(invalid_artifact(
                                "choose_creature_type cast_x coefficient must be non-zero",
                            ));
                        }
                        Ok(())
                    }
                    CreatureTypeChoiceEffect::Result {
                        kind,
                        target_player,
                    } => {
                        let needs_target_player =
                            *kind == ChosenCreatureTypeResult::TargetPlayerCreatureDrawAndLoss;
                        match (needs_target_player, target_player) {
                            (true, Some(player)) => {
                                player.validate()?;
                                if !is_player_recipient(player) || player.announced_slot().is_none()
                                {
                                    return Err(invalid_artifact(
                                        "target_player_creature_draw_and_loss requires a targeted player recipient",
                                    ));
                                }
                                Ok(())
                            }
                            (true, None) => Err(invalid_artifact(
                                "target_player_creature_draw_and_loss requires target_player",
                            )),
                            (false, Some(_)) => Err(invalid_artifact(
                                "target_player is only valid for target_player_creature_draw_and_loss",
                            )),
                            (false, None) => Ok(()),
                        }
                    }
                }
            }
            Self::AddCountersToAttached { target, amount, required_color, .. } => {
                if required_color.is_some()
                    && (*target != SourceAttachmentRelation::EquippedObject
                        || *required_color == Some(ManaColor::Colorless))
                {
                    return Err(invalid_artifact("colored counter placement requires a chromatic equipped creature"));
                }
                validate_positive_u32(*amount, "add_counters_to_attached amount must be positive")
                    .map_err(invalid_artifact)
            }
            Self::AddCountersToTargets {
                targets,
                count,
                up_to,
                announced_target_count,
                ..
            } => {
                if (!*announced_target_count && targets.is_empty()) || targets.len() > 6 {
                    return Err(invalid_artifact(
                        "add_counters_to_targets requires 1 to 6 target slots unless announced_target_count is true",
                    ));
                }
                for (index, slot) in targets.iter().enumerate() {
                    if targets[..index].contains(slot) {
                        return Err(invalid_artifact(
                            "add_counters_to_targets cannot repeat a target slot",
                        ));
                    }
                }
                if let MultiTargetCounterAmount::Fixed(n) = count {
                    validate_positive_u32(*n, "add_counters_to_targets fixed count must be positive")
                        .map_err(invalid_artifact)?;
                }
                if let Some(limit) = up_to {
                    if *limit == 0
                        || ((!targets.is_empty() || !*announced_target_count)
                            && *limit > targets.len() as u32)
                    {
                        return Err(invalid_artifact(
                            "add_counters_to_targets up_to must be in 1..=targets.len()",
                        ));
                    }
                }
                Ok(())
            }
            Self::CounterContextStack { .. }
            | Self::SuspectSourceAttachment
            | Self::SuspectSource => Ok(()),
            Self::ReturnGraveyardAuraAttached { minimum_mana_value } => {
                if *minimum_mana_value == 0 {
                    return Err(invalid_artifact("graveyard Aura return requires a positive entry threshold"));
                }
                Ok(())
            }
            Self::ReanimateAttachmentDeparture { graveyard_scope, timing, transformed } => {
                // Exactly the image of the four admitted source contracts.
                match (*graveyard_scope, *timing, *transformed) {
                    (AttachmentReturnGraveyardScope::Controller, AttachmentReturnTiming::Immediate, false)
                    | (AttachmentReturnGraveyardScope::Any, AttachmentReturnTiming::Immediate, _)
                    | (AttachmentReturnGraveyardScope::Any, AttachmentReturnTiming::NextEndStep, false) => Ok(()),
                    _ => Err(invalid_artifact("unsupported attachment departure tuple")),
                }
            }
            Self::ClearSuspected { predicate } => {
                if let Some(pred) = predicate {
                    pred.validate()?;
                }
                Ok(())
            }
            Self::Endure { amount } => {
                validate_positive_amount_expr(amount, "endure amount must be positive")
            }
            Self::ReanimateOwnCreatureWithRider { .. } => Ok(()),
            Self::ReanimateTargetToOwner { target } => {
                if *target != 0 {
                    return Err(invalid_artifact(
                        "owner reanimation must reference its only graveyard target",
                    ));
                }
                Ok(())
            }
            Self::ReanimateWithFollowup {
                entry_counter,
                followup,
                ..
            } => {
                if let Some(entry) = entry_counter {
                    entry.validate()?;
                }
                followup.validate()
            }
            Self::ReanimateControllerGraveyardTop { followup, .. } => {
                if let Some(followup) = followup {
                    followup.validate()?;
                }
                Ok(())
            }
            Self::ReanimateContextCardLki { entry_counter, .. } => {
                if let Some(entry) = entry_counter {
                    entry.validate()?;
                }
                Ok(())
            }
            Self::ReturnContextCardLkiToOwnerHand { .. } => Ok(()),
            Self::ProhibitDamageGroupBlocking => Ok(()),
            Self::AddTargetColorUntilEndOfTurn { target, color } => {
                if *target != 0 || *color == ManaColor::Colorless {
                    return Err(invalid_artifact("color addition requires one permanent and a color"));
                }
                Ok(())
            }
            Self::SetTargetZoneColor { target, colors } => {
                if *target != 0 || colors.len() > 1 || colors.contains(&ManaColor::Colorless) {
                    return Err(invalid_artifact("invalid fixed zone-object color"));
                }
                Ok(())
            }
            Self::GrantFlyingToAnnouncedAttackers => Ok(()),
            Self::SetTargetGroupColorUntilEndOfTurn { color } => {
                validate_unique_colors(std::slice::from_ref(color))
            }
            Self::UntapAndModifyAnnouncedCreatures { power, toughness } => {
                if (*power, *toughness) != (2, 2) {
                    return Err(invalid_artifact("unsupported shared creature modifier"));
                }
                Ok(())
            }
            Self::GrantTemporaryLandMana { .. } => Ok(()),
            Self::GrantTemporaryBounceActivation { ability } =>
                super::temporary_activation::validate_bounce(ability),
            Self::ModifyAnnouncedCreatures { modifier } => {
                if !modifier.is_valid() || !modifier.remove_keywords.is_empty()
                    || !modifier.protection.is_empty() || !modifier.granted_abilities.is_empty()
                {
                    return Err(invalid_artifact("announced modifier requires fixed stats or keyword grants"));
                }
                Ok(())
            }
            Self::ModifyTargets {
                targets,
                modifier,
                up_to,
                condition,
            } => {
                if targets.is_empty() || targets.len() > 5 {
                    return Err(invalid_artifact(
                        "modify_targets requires 1 to 5 target slots",
                    ));
                }
                for (index, slot) in targets.iter().enumerate() {
                    if targets[..index].contains(slot) {
                        return Err(invalid_artifact(
                            "modify_targets cannot repeat a target slot",
                        ));
                    }
                }
                if !modifier.is_valid() {
                    return Err(invalid_artifact("modify_targets modifier must be valid"));
                }
                if let Some(limit) = up_to {
                    if *limit == 0 || *limit > targets.len() as u32 {
                        return Err(invalid_artifact(
                            "modify_targets up_to must be in 1..=targets.len()",
                        ));
                    }
                }
                if let Some(predicate) = condition {
                    predicate.validate()?;
                }
                Ok(())
            }
            Self::ChooseAttackingTokenDestinations { source, amount, .. } => {
                match source {
                    AttackingTokenSource::Fixed { token } => {
                        if token.is_empty() {
                            return Err(invalid_artifact(
                                "attacking token definition id must be non-empty",
                            ));
                        }
                    }
                    AttackingTokenSource::CopyOf { copy_exception, .. } => {
                        if let Some(exc) = copy_exception {
                            exc.validate()?;
                        }
                    }
                }
                validate_positive_amount_expr(amount, "attacking token amount must be positive")
            }
            Self::PutExiledCardInOwnerGraveyard { target: 0 } => Ok(()),
            Self::PutExiledCardInOwnerGraveyard { .. } =>
                Err(invalid_artifact("exiled card move requires target zero")),
            Self::MoveEventCardToOwnerZone {
                destination,
                position,
                ..
            } => match (destination, position) {
                (Zone::Hand | Zone::Exile | Zone::Graveyard, None) => Ok(()),
                (Zone::Library, Some(position)) => position.validate().map_err(invalid_artifact),
                _ => Err(invalid_artifact(
                    "event card owner-zone move requires hand/exile/graveyard without position or library with position",
                )),
            },
            Self::GrantSetDeclarationRestriction {
                predicate,
                restriction,
            } => {
                validate_battlefield_predicate(predicate).map_err(invalid_artifact)?;
                restriction.validate(6)
            }
            Self::DestroyAllWithFollowup { batch, scope, followup } => {
                batch.recipients.validate()?;
                validate_battlefield_predicate(scope).map_err(invalid_artifact)?;
                followup.validate()
            }
            Self::CreateEmblem(spec) => spec.validate(),
            Self::DamageWithDeathExile { amount, .. } => validate_positive_amount_expr(
                amount,
                "damage-with-death-exile amount must be positive",
            ),
            Self::CreaturePowerDamageBy { source, recipient, mode } => {
                if matches!(source, PowerDamageParticipantRef::Itself | PowerDamageParticipantRef::ControllerOfTarget { .. })
                    || (matches!(recipient, PowerDamageParticipantRef::ControllerOfTarget { .. })
                        && !matches!((source, recipient, mode),
                            (PowerDamageParticipantRef::Target { slot: a },
                             PowerDamageParticipantRef::ControllerOfTarget { slot: b },
                             CreatureDamageMode::OneSided) if a == b))
                    || (*recipient == PowerDamageParticipantRef::Itself
                        && (*source != PowerDamageParticipantRef::EachCreature
                            || *mode != CreatureDamageMode::OneSided))
                {
                    return Err(invalid_artifact("invalid paired creature power damage"));
                }
                Ok(())
            }
            Self::Station => Ok(()),
            Self::Incubate {
                amount,
                repetitions,
            } => {
                validate_positive_amount_expr(amount, "incubate amount must be positive")?;
                validate_positive_u32(*repetitions, "incubate repetitions must be positive")
                    .map_err(invalid_artifact)
            }
            Self::Earthbend { amount, .. } => {
                validate_positive_amount_expr(amount, "earthbend amount must be positive")
            }
            Self::CreateTokenThenCounters { token, amount } => {
                if !token.validate_for_pack(6) {
                    return Err(invalid_artifact(
                        "create_token_then_counters token definition failed v6 validation",
                    ));
                }
                validate_positive_amount_expr(
                    amount,
                    "create_token_then_counters counter amount must be positive",
                )
            }
            Self::ChooseDamageSource {
                prompt,
                source_predicate,
                outcome,
            } => {
                if prompt.trim().is_empty() {
                    return Err(invalid_artifact(
                        "choose_damage_source prompt must be non-empty",
                    ));
                }
                source_predicate.validate()?;
                outcome.validate()
            }
            Self::RemoveChosenCounters { target, .. } => {
                if *target == 0 { Ok(()) } else { Err(invalid_artifact("chosen counter removal requires target zero")) }
            }
            Self::RemoveAllSourceCounters { .. } => Ok(()),
            Self::ClearSourceCountersThenUntap { minimum, .. } =>
                validate_positive_u32(*minimum, "source counter reset threshold must be positive")
                    .map_err(invalid_artifact),
            Self::RemoveAllTargetCounters { counter, .. } => {
                if matches!(counter, None | Some(CounterKind::MinusOneMinusOne)) {
                    Ok(())
                } else {
                    Err(invalid_artifact("unsupported targeted counter removal kind"))
                }
            }
            Self::CreateTokenWithTemporaryHaste { token, count, cleanup } => {
                if token.is_empty() || !(1..=2).contains(count)
                    || !matches!(cleanup, None | Some(TokenCleanup::SacrificeAtEndStep))
                {
                    return Err(invalid_artifact("unsupported temporary haste token batch"));
                }
                Ok(())
            }
            Self::RemoveCounters { count, .. } => {
                validate_positive_u32(*count, "remove_counters count must be positive")
                    .map_err(invalid_artifact)
            }
            Self::AddDoublePlusCountersAndGainLife { target } => {
                if *target != 0 {
                    return Err(invalid_artifact("counter growth requires target slot zero"));
                }
                Ok(())
            }
            Self::DoubleControllerCounters => Ok(()),
            Self::IncrementTargetCounterKinds { target } => {
                if *target != 0 {
                    return Err(invalid_artifact("counter-kind increment requires target zero"));
                }
                Ok(())
            }
            Self::DoubleCountersOnTargets {
                targets,
                announced_target_count,
                ..
            } => {
                if !*announced_target_count && targets.is_empty() {
                    return Err(invalid_artifact(
                        "double_counters_on_targets requires at least one target slot unless announced_target_count is true",
                    ));
                }
                for (index, slot) in targets.iter().enumerate() {
                    if targets[..index].contains(slot) {
                        return Err(invalid_artifact(
                            "double_counters_on_targets cannot repeat a target slot",
                        ));
                    }
                }
                Ok(())
            }
            Self::DestroyTargets {
                targets,
                announced_target_count,
                ..
            } => {
                if !*announced_target_count && targets.is_empty() {
                    return Err(invalid_artifact(
                        "destroy_targets requires at least one target slot unless announced_target_count is true",
                    ));
                }
                for (index, slot) in targets.iter().enumerate() {
                    if targets[..index].contains(slot) {
                        return Err(invalid_artifact(
                            "destroy_targets cannot repeat a target slot",
                        ));
                    }
                }
                Ok(())
            }
            Self::MoveCounters {
                from, to, count, ..
            } => {
                if from == to {
                    return Err(invalid_artifact(
                        "move_counters requires distinct source and destination",
                    ));
                }
                if let Some(n) = count {
                    validate_positive_u32(*n, "move_counters count must be positive")
                        .map_err(invalid_artifact)?;
                }
                Ok(())
            }
            Self::DestroySource | Self::GoadAttackTargets | Self::DestroyBlockingPair | Self::DestroyEventObject { .. } => Ok(()),
            Self::CopyUntilEndOfTurn { scope, .. } => scope.validate(),
            Self::GrantNextUncounterable { .. } => Ok(()),
            Self::GrantCastBenefits { benefits } => validate_cast_benefits(benefits),
            Self::GrantNextSpellCostReduction { grants } => {
                if grants.is_empty() {
                    return Err(invalid_artifact(
                        "grant_next_spell_cost_reduction requires at least one grant",
                    ));
                }
                for grant in grants {
                    grant.validate()?;
                }
                Ok(())
            }
            Self::ReflexiveTrigger {
                controller,
                target_schema_present,
                targets,
                target_groups,
                body,
                mechanic_ids,
                ..
            } => {
                controller.validate()?;
                if !is_player_recipient(controller) {
                    return Err(invalid_artifact(
                        "reflexive_trigger controller must be a player recipient",
                    ));
                }
                if !targets.is_empty() && !target_groups.is_empty() {
                    return Err(invalid_artifact(
                        "reflexive_trigger cannot mix flat targets and target_groups",
                    ));
                }
                if (!targets.is_empty() || !target_groups.is_empty()) && !*target_schema_present {
                    return Err(invalid_artifact(
                        "reflexive_trigger with targets requires target_schema_present",
                    ));
                }
                for requirement in targets {
                    requirement.validate().map_err(invalid_artifact)?;
                }
                for (index, group) in target_groups.iter().enumerate() {
                    if usize::from(group.id.0) != index {
                        return Err(invalid_artifact(
                            "reflexive_trigger target_groups IDs must follow authored order",
                        ));
                    }
                    group.validate().map_err(invalid_artifact)?;
                }
                if body.is_empty() {
                    return Err(invalid_artifact(
                        "reflexive_trigger requires a non-empty body",
                    ));
                }
                for op in body {
                    op.validate()?;
                }
                let mut seen = BTreeSet::new();
                for id in mechanic_ids {
                    if id.is_empty() || id.trim() != id {
                        return Err(invalid_artifact(
                            "reflexive_trigger mechanic_ids entries must be non-empty and trimmed",
                        ));
                    }
                    if !seen.insert(id.as_str()) {
                        return Err(invalid_artifact(
                            "reflexive_trigger mechanic_ids must be unique",
                        ));
                    }
                }
                Ok(())
            }
            Self::LoseTargetPlayer | Self::LoseControllerAtGrantedEndStep => Ok(()),
            Self::ExtraTurnWithEndStepLoss { ability_id } => {
                if ability_id.trim().is_empty() {
                    return Err(invalid_artifact("extra turn loss lacks its delayed companion"));
                }
                Ok(())
            }
            Self::LoseOnUnpaidUpkeep => Ok(()),
            Self::WinOnAttackTotals => Ok(()),
            Self::WinGame { recipient } => {
                recipient.validate()?;
                if !is_player_recipient(recipient) {
                    return Err(invalid_artifact(
                        "win_game recipient must be a player recipient",
                    ));
                }
                Ok(())
            }
            Self::SetLifeTotal { recipient, value } => {
                recipient.validate()?;
                if *value == SetLifeTotalValue::ControlledCreatureTotalToughness
                    && *recipient != RecipientRef::Controller
                {
                    return Err(invalid_artifact("total creature toughness requires the controller"));
                }
                if !is_player_recipient(recipient) {
                    return Err(invalid_artifact(
                        "set_life_total recipient must be a player recipient",
                    ));
                }
                Ok(())
            }
            Self::ExchangeLifeTotals { first, second } => {
                first.validate()?;
                second.validate()?;
                let single_player = |r: &RecipientRef| {
                    matches!(r, RecipientRef::Controller | RecipientRef::AnnouncedTarget { .. })
                };
                if !single_player(first) || !single_player(second) {
                    return Err(invalid_artifact(
                        "exchange_life_totals requires controller or announced player targets",
                    ));
                }
                if first == second {
                    return Err(invalid_artifact(
                        "exchange_life_totals requires two distinct participants",
                    ));
                }
                Ok(())
            }
            Self::ExchangeLifeAndSourceCharacteristic { recipient, .. } => {
                recipient.validate()?;
                if !matches!(
                    recipient,
                    RecipientRef::Controller | RecipientRef::AnnouncedTarget { .. }
                ) {
                    return Err(invalid_artifact(
                        "exchange_life_and_source_characteristic requires controller or announced player target",
                    ));
                }
                Ok(())
            }
            Self::SwitchAnnouncedCreatureStats => Ok(()),
            Self::SwitchPowerToughness { target, predicate } => {
                if target.is_some() && predicate.is_some() {
                    return Err(invalid_artifact(
                        "switch_power_toughness cannot set both target and predicate",
                    ));
                }
                if let Some(predicate) = predicate {
                    validate_battlefield_predicate(predicate).map_err(invalid_artifact)?;
                }
                Ok(())
            }
            Self::MultiplyStats {
                target,
                stat: _,
                factor,
                keywords,
            } => {
                if *factor < 2 {
                    return Err(invalid_artifact(
                        "multiply_stats requires factor >= 2",
                    ));
                }
                if !crate::game::layers::keywords_unique(keywords) {
                    return Err(invalid_artifact(
                        "duplicate keyword in multiply_stats",
                    ));
                }
                match target {
                    MultiplyStatsTarget::Predicate { predicate, .. } => {
                        validate_battlefield_predicate(predicate).map_err(invalid_artifact)?;
                    }
                    MultiplyStatsTarget::SourceAttachment { required_types, .. } => {
                        let mut seen = std::collections::BTreeSet::new();
                        for card_type in required_types {
                            if !seen.insert(*card_type) {
                                return Err(invalid_artifact(
                                    "duplicate required_type in multiply_stats source_attachment",
                                ));
                            }
                        }
                    }
                    MultiplyStatsTarget::Source
                    | MultiplyStatsTarget::Target { .. }
                    | MultiplyStatsTarget::EventPermanent => {}
                }
                Ok(())
            }
            Self::ModifyTargetThroughNextTurn { target, modifier } => {
                if target.is_some_and(|slot| slot != 0) || !modifier.is_valid()
                    || !modifier.protection.is_empty() || !modifier.granted_abilities.is_empty()
                {
                    return Err(invalid_artifact("invalid next-turn targeted modifier"));
                }
                Ok(())
            }
            Self::ApplyCreatureModifierPlan { plan } => match plan {
                CreatureModifierPlan::ShrinkAndExileOnDeath { amount: 5 | 13 } => Ok(()),
                CreatureModifierPlan::ShrinkAndExileOnDeath { .. } =>
                    Err(invalid_artifact("unsupported fixed stat-and-exile effect")),
                CreatureModifierPlan::GrowBySameNameInGraveyard { name }
                    if !super::quantity::is_valid_card_name(name) =>
                    Err(invalid_artifact("same-name creature modifier requires a valid card name")),
                _ => Ok(()),
            },
            Self::ApplyCreatureCohortModifierPlan { .. } | Self::ProtectCounteredPermanents => Ok(()),
            Self::ModifySelectionThroughNextTurn { predicate, modifier } => {
                predicate.validate()?;
                if !modifier.is_valid() || !modifier.protection.is_empty() || !modifier.granted_abilities.is_empty() {
                    return Err(invalid_artifact("invalid next-turn selection modifier"));
                }
                Ok(())
            }
            Self::ModifyCreatureUntilControllerNextTurn { target, .. } => {
                if *target == 0 {
                    Ok(())
                } else {
                    Err(invalid_artifact("next-turn creature change requires target slot zero"))
                }
            }
            Self::RequireBlockingThisCombat { .. } => Ok(()),
            Self::NinjutsuEntry => Ok(()),
            Self::BecomeBlocked { .. } => Ok(()),
            Self::RemoveFromCombat { subject, untap_before, untap_after } => {
                if *subject == RemoveFromCombatSubject::AttackingSource && (!*untap_before || *untap_after) {
                    return Err(invalid_artifact("the attacking source must untap before its removal"));
                }
                if *untap_after && (*untap_before || !matches!(subject, RemoveFromCombatSubject::Target { slot:0 })) {
                    return Err(invalid_artifact("conflicting combat removal untap order or subject"));
                }
                Ok(())
            }
            Self::ChooseGraveyardCardToZone { spec } => spec.validate(),
        }
    }

    pub(crate) fn is_cast_entry_graveyard_exchange(body: &[Self]) -> bool {
        matches!(body, [Self::SacrificeOtherBattlefieldCreatures, Self::ReturnGraveyardCreaturesExceptSacrificed])
    }

    pub(crate) fn requires_v6(&self) -> bool {
        if self.amount_operands().any(AmountExpr::requires_v6) {
            return true;
        }
        match self {
            Self::ExtraTurnIfOpponentCastColor { .. }
            | Self::UnpreventableDamage { .. }
            | Self::ChooseChampionExile { .. }
            | Self::EncodeCipher
            | Self::CastEncodedCopy
            | Self::SoulbondChoice
            | Self::ModifyCreatureUntilControllerNextTurn { .. }
            | Self::TargetPowerToOtherCreaturesAndOpponents { .. }
            | Self::CreatureCohortDamageToControllers { .. }
            | Self::FightWithEnchantedCreature { .. }
            | Self::ModifyTargetThroughNextTurn { .. }
            | Self::ModifySelectionThroughNextTurn { .. }
            | Self::ApplyCreatureModifierPlan { .. }
            | Self::ApplyCreatureCohortModifierPlan { .. }
            | Self::ProtectCounteredPermanents
            | Self::SetCreatureSubtypeSet { .. }
            | Self::AddCountersAndCreatureSubtype { .. }
            | Self::SetControllerCreatureBasesToHandSize
            | Self::SetSourceCreatureSubtypeAndLoseKeyword { .. }
            | Self::ModifyEquippedPowerByPaidX
            | Self::UnearthSource
            | Self::AllocatedDamage { .. }
            | Self::DamageFromOccurrence { .. }
            | Self::DamageFromBlockedAttacker { .. }
            | Self::GoadedAttackerDamagesItsController
            | Self::DamageAttackedPlayerOrPlaneswalker
            | Self::EquippedAttackerDealsPowerToAttackedPlayerOrPlaneswalker
            | Self::SuppressOccurrenceCombatDamage
            | Self::DamageOpponentsByArrivalCount
            | Self::ReflexiveOwnDeathPowerDamage { .. }
            | Self::DrawIfAnotherCreatureDiedAttacking { .. }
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
            | Self::DoubleTargetPowerAnnouncedX
            | Self::CreateTreasureForDamagedPlayersArtifacts { .. }
            | Self::TargetedDamageWithExcessTreasure { .. }
            | Self::DamageEachPlayerHalfLife
            | Self::DamageByPlayerCount { .. }
            | Self::LoseLifeByPlayerCount { .. }
            | Self::DamageBatchWithFollowup { .. }
            | Self::DamageToAmount { .. }
            | Self::CounterUnlessPaid { .. }
            | Self::CounterUnlessPaidAmount { .. }
            | Self::UntapTarget { .. }
            | Self::UntapSource
            | Self::UntapTappedEntrant
            | Self::UnattachSource
            | Self::RegenerateSource
            | Self::RegenerateControlledCreatures
            | Self::GrantSelfDeclarationRestriction { .. }
            | Self::ControllerHexproofUntilEndOfTurn
            | Self::AdditionalLandPlay
            | Self::AdditionalLandPlays { .. }
            | Self::AddOneMana
            | Self::MovePublicZoneSet { .. }
            | Self::MovePublicZoneSetWithFollowup { .. }
            | Self::ControlledAttachmentSet { .. }
            | Self::CreateAttachedArmorToken { .. }
            | Self::CreateAttachedRoleToken { .. }
            | Self::CreateRoleOnSource { .. }
            | Self::CreateTokenThenAttachSource { .. }
            | Self::CreateTokenFightOpponents { .. }
            | Self::CreateTokensFromD20 { .. }
            | Self::DrawBySelfCombatD20 | Self::GrantUnlimitedHandSizeForGame
            | Self::CreateFoodByPaidToughness { .. }
            | Self::CreateTokenCopyBatch { .. }
            | Self::CreateTokenCopy { .. }
            | Self::ChooseCardsApnap { .. }
            | Self::ExileTopWithTypeRewards { .. }
            | Self::TombChoice { .. }
            | Self::CommittedSacrifice { .. }
            | Self::OfferOptionalManaPayment { .. }
            | Self::OfferFlexibleManaPayment { .. }
            | Self::ReturnToHandTargets { .. }
            | Self::ReturnElfCardAndGainPowerLife { .. }
            | Self::ExileCreatureAndLoseToughnessLifeWithoutHuman { .. }
            | Self::GainLifeForSliverDamageDealer
            | Self::ReturnSpellToHand { .. }
            | Self::ReturnOpponentSpellOrNonlandToHand
            | Self::MoveSpellOrPermanent { .. }
            | Self::ReanimateTargets { .. }
            | Self::ReanimateTargetToOwner { .. }
            | Self::ReanimateOwnCreatureWithRider { .. }
            | Self::ReanimateWithForm { .. }
            | Self::ReanimateObservedDeathWithForm { .. }
            | Self::ReanimateOpposingGraveyardCohort
            | Self::ModifyTargetSubtypes { .. }
            | Self::ModifySourceSubtypes { .. }
            | Self::ReturnLinkedExiled { .. }
            | Self::SacrificeAllBattlefieldCreatures
            | Self::SacrificeOtherBattlefieldCreatures
            | Self::ReturnGraveyardCreaturesExceptSacrificed
            | Self::ReturnLinkedExiledWithSubtypeCounter { .. }
            | Self::ReturnDelayedLinkedCohort { .. }
            | Self::ReturnLinkedWithFirstStrike
            | Self::ReturnLinkedWithSubtypeDraw { .. }
            | Self::FlipSourcePermanent
            | Self::SolveCase
            | Self::Transform { .. }
            | Self::TransformSubtypeSet { .. }
            | Self::MadnessCastChoice { .. }
            | Self::Explore
            | Self::RemoveChosenCounters { .. }
            | Self::RemoveAllSourceCounters { .. }
            | Self::ClearSourceCountersThenUntap { .. }
            | Self::RemoveAllTargetCounters { .. }
            | Self::CreateTokenWithTemporaryHaste { .. }
            | Self::RemoveAllCounters { .. }
            | Self::RemoveAllOpponentPlayerCounters
            | Self::DrawAmount { .. }
            | Self::DrawForSourceDeathCounter { .. }
            | Self::LoseLifeForSourceDeathCounter { .. }
            | Self::ReceivedCombatLife { .. }
            | Self::DrawForAmount { .. }
            | Self::DrawByPublicCount { .. }
            | Self::OfferSeatDraw { .. }
            | Self::DrawEachPlayer { .. }
            | Self::DrawRevealDiscardNonland
            | Self::DrawForAttackAvoidingController
            | Self::DrawFromResult { .. }
            | Self::DrawEachPlayerAmount { .. }
            | Self::DrawControllerAndOpponents { .. }
            | Self::ModifySelectionDynamic { .. }
            | Self::ModifySelectionAsymmetric { .. }
            | Self::SacrificeSource
            | Self::SacrificeSourceByCurrentController
            | Self::SacrificeSourceUnlessCastWith { .. }
            | Self::SacrificeSourceUnlessEscaped
            | Self::SacrificeSourceAtAttackerCounterThreshold { .. }
            | Self::SacrificeSourceForLandSearch { .. }
            | Self::SacrificeSourceForTokens { .. }
            | Self::ReturnSourceToHand
            | Self::ModifyBoundAttacker { .. }
            | Self::ModifyBlockedAttacker { .. }
            | Self::ModifyBlockCounterpart { .. }
            | Self::GrantMenaceToAttackRecipientGroup
            | Self::ModifyOtherDeclaredAttackers { .. }
            | Self::ModifyOtherCreaturesAttackingOpponents { .. }
            | Self::ModifyAttackersWithArtifactEntryBonus { .. }
            | Self::ShareCombatKeywords { .. }
            | Self::ModifySourcePerDistinctDefendingPlayer
            | Self::ModifySourcePerExtraBlocker { .. }
            | Self::OfferOptionalPayment { .. }
            | Self::SetPublicTapState { .. }
            | Self::TapTargetPlayerLandsAndEmptyMana { .. }
            | Self::TapPublicSetAndProhibitUntap { .. }
            | Self::TapSelectionWhileSourceRemainsTapped { .. }
            | Self::ScheduleExtraCombat { .. }
            | Self::PreventCombatDamageFromTargetPlayersCreatures
            | Self::CreateDamagePreventionShield { .. }
            | Self::CreateDamageRedirection { .. }
            | Self::MoveToOwnerLibrary { .. }
            | Self::PutGraveyardTargetsInLibrary { .. }
            | Self::MoveSourceToOwnerZone { .. }
            | Self::SiegeDefeatCast
            | Self::MoveEnchantedCreature { .. }
            | Self::LinkedExileSetup { .. }
            | Self::ExileOwnGraveyardPermanentForPlay
            | Self::ExileTargets { .. }
            | Self::ExileSameGraveyardThenDrain
            | Self::ExileGraveyardGroupWithLife { .. }
            | Self::ExileGraveyardGroupForClue { .. }
            | Self::ExileGraveyardGroupForCopies { .. }
            | Self::ExileSourceWithAttacker
            | Self::ExileBelowRevealedManaValue
            | Self::ExileTargetUpToRevealedPower
            | Self::AirbendTargets { .. }
            | Self::Bolster { .. }
            | Self::ChooseTurnMana { .. }
            | Self::OfferManaForOpponentsIslands
            | Self::BolsterArtifactTokenNames
            | Self::BolsterTappedCreatures
            | Self::ChooseMana { .. }
            | Self::DiscardRandomAmount { .. }
            | Self::ChooseManaAmount { .. }
            | Self::DiscardHands { .. }
            | Self::DiscardDrawUpTo { .. }
            | Self::ShuffleHandThenDraw { .. }
            | Self::DiscardHandsDrawGreatest
            | Self::DiscardHandsThenDraw { .. }
            | Self::OptionalWholeHandRedraw { .. }
            | Self::SearchDepartedNameAcrossZones { .. }
            | Self::SearchNamedLibraryOrGraveyard { .. }
            | Self::SearchTargetNamedLibrary { .. }
            | Self::ProhibitNextUntap { .. }
            | Self::ProhibitControllerLandsNextUntap
            | Self::ProhibitSourceUntapDuringActorsNextUntap
            | Self::ProhibitUntapSnapshot { .. }
            | Self::TapWhileSourceControlled { .. }
            | Self::TapTargetWhileSourceRemainsTapped { .. }
            | Self::TapTargetForManaValue
            | Self::Exploit
            | Self::TemptWithTheRing
            | Self::VentureIntoDungeon | Self::VentureIntoUndercity
            | Self::TakeInitiative
            | Self::AcquireMonarch { .. }
            | Self::CumulativeUpkeepLife { .. }
            | Self::CumulativeUpkeepAddMana { .. }
            | Self::CumulativeUpkeepUnits { .. }
            | Self::CumulativeUpkeepObjects { .. }
            | Self::CumulativeUpkeep { .. }
            | Self::CumulativeUpkeepHybrid { .. }
            | Self::UntapControlledCreaturesOnAttack
            | Self::ScheduleDelayedTrigger { .. }
            | Self::CounterStackFollowup { .. }
            | Self::PlacePlayerCounters { .. }
            | Self::PlaceCountersOnTargetPlayerSet { .. }
            | Self::PlaceCountersThenFollowup { .. }
            | Self::PlaceCounterGroup { .. }
            | Self::PlaceCounterGroups { .. }
            | Self::PlaceScaledCountersOnThreeCreatures
            | Self::PlaceCountersOnSet { .. }
            | Self::CounterOtherCreaturesByToughness
            | Self::CounterControlledCreaturesByPowerAboveBase
            | Self::CounterCreaturesThatAttacked
            | Self::CounterQualifiedAttackers
            | Self::DoubleEnchantedPlusCounters
            | Self::CounterEquippedCreatureBySubtype
            | Self::CounterEnchantedPermanentByEntryX
            | Self::CounterSourceByArrivalCount
            | Self::DoubleCountersOnSet { .. }
            | Self::AddCountersAmount { .. }
            | Self::AddSourceCountersAmount { .. }
            | Self::EntrantPower { .. }
            | Self::AddEventPlusOneCounters { .. }
            | Self::AddEventObjectCounters { .. }
            | Self::PlacePlayerCountersAmount { .. }
            | Self::PlaceCountersOnSetAmount { .. }
            | Self::GrantZoneObjectKeyword { .. }
            | Self::ProhibitRegenerationThisTurn { .. }
            | Self::ModifyTargetDynamic { .. }
            | Self::ModifySourceDynamic { .. }
            | Self::ModifyBoundAttackerDynamic { .. }
            | Self::ModifyCreatureWhileSourceTapped { .. }
            | Self::ModifyCreatureSelectionWhileSourceTapped { .. }
            | Self::SuppressSourceSelfPrevention { .. }
            | Self::ModifyBoundEntryObject { .. }
            | Self::GrantBoundEntrantHasteUntilNextTurn
            | Self::ModifyBoundPowerCostPermanent { .. }
            | Self::ModifyTurnedFaceUpCreature { .. }
            | Self::ModifySourceCharacteristics { .. }
            | Self::ModifySelectionCharacteristics { .. }
            | Self::ModifyTargetCharacteristics { .. }
            | Self::ModifySourceAttachment { .. }
            | Self::UntapSourceAttachment { .. }
            | Self::RegenerateSourceAttachment { .. }
            | Self::GrantSourceAttachmentDeclarationRestriction { .. }
            | Self::ReturnCounterlessDeathTapped
            | Self::ReturnDeathArrivalTappedToOwner
            | Self::ReanimateDeathArrivalAndAttachEquipment
            | Self::ReturnControlledDeathWithFlyingCounter
            | Self::ReanimateSmallGraveyardCreaturesThenCounter
            | Self::ReanimateSourceUntapped
            | Self::ReturnGraveyardAuraAttached { .. }
            | Self::ReanimateSourceWithCounter { .. }
            | Self::InspectHandAndAct { .. }
            | Self::InspectTargetLibrary { .. }
            | Self::Proliferate
            | Self::ProliferateForCreatureArrivals
            | Self::AdjustTargetCounterKinds | Self::AdjustOneTargetCounter { .. }
            | Self::ProliferateThenPhaseOut
            | Self::TimeTravel
            | Self::AdjustTimeCountersAcrossZones { .. }
            | Self::AdjustTargetTimeCountersWithX { .. }
            | Self::ChooseUntapLands { .. }
            | Self::UntapControlledCreaturesAfterDungeon
            | Self::GainControl { .. }
            | Self::ExchangePermanentControl { .. }
            | Self::RestoreCreatureControlToOwners
            | Self::GiveOtherControlledPermanents
            | Self::RestorePermanentControlToOwners
            | Self::RestoreNontokenPermanentControlToOwners
            | Self::ReanimateWithSubtypeEntryCounter { .. }
            | Self::GainControlSet { .. }
            | Self::GainControlAnnouncedCreatures
            | Self::GainControlAnnouncedPermanents
            | Self::GainLifeFromDestroyTargetSubtype { .. }
            | Self::DamageNonbasicDestroyTargetController { .. }
            | Self::GiveControl { .. }
            | Self::AddMana { .. }
            | Self::AddManaForEntryLandSubtype { .. }
            | Self::ReanimateAfterMill | Self::BounceForPowerCounters
            | Self::ReanimateAttacking
            | Self::OfferLifeToCounterCast { .. }
            | Self::DrawOpponentHandSurplus
            | Self::ChooseControlRecipient { .. }
            | Self::DrawTargetOpponentHandSurplus
            | Self::SpareBeforeDestruction { .. }
            | Self::ChoosePublicObject { .. }
            | Self::CollectiveSourceDamage { .. }
            | Self::PublicLibraryPiles { .. }
            | Self::ChooseOption { .. }
            | Self::AddSourceTypesUntilEndOfTurn { .. }
            | Self::ReanimateDepartedPermanent
            | Self::DeathReturnWithCounter { .. }
            | Self::Amass { .. }
            | Self::Populate
            | Self::PopulateWithHasteAndCleanup
            | Self::CreatePromisedToken { .. }
            | Self::InvestigateSequential { .. }
            | Self::CreateAttackingOpponentToken { .. }
            | Self::CreateDeclaredAttackerToken { .. }
            | Self::CreateTokenIfCastSpellAllColors { .. }
            | Self::CreateTokenBySourceCounterThreshold { .. }
            | Self::CreateTokensForPlayerTotals { .. }
            | Self::CreateTokensForDepartureCounters { .. }
            | Self::Monstrosity { .. } | Self::MonstrosityFromControlledCreatureCounters
            | Self::Renown { .. }
            | Self::SpellAscend
            | Self::BecomeSaddled
            | Self::LoseLifeForTargetSpellManaValue
            | Self::ChangeSingleSpellTarget
            | Self::RedirectStackTargetToSource { .. }
            | Self::ChangeSingleStackTarget
            | Self::ExileAnnouncedSpells
            | Self::ExileOtherSpellsThenCounterAbilities
            | Self::CounterOpponentsStackAbilities
            | Self::ChooseNewStackTargets
            | Self::CopyStackItem { .. }
            | Self::PhaseOutTargets {}
            | Self::PhaseOutControlledLands
            | Self::UntapAndHoldCreaturesWithTimeCounters
            | Self::PhaseOutTargetWhileSourceControlled
            | Self::PhaseOutEquippedCreature
            | Self::PhaseOutPermanent { .. }
            | Self::Goad { .. }
            | Self::GoadCreatures { .. }
            | Self::Detain { .. }
            | Self::DetainOpponentsNonlands { .. }
            | Self::Suspect { .. }
            | Self::ManifestTopWithCounters { .. }
            | Self::ManifestDreadWithCounters { .. }
            | Self::ManifestTop
            | Self::ManifestTopTwo | Self::ManifestHand | Self::CloakTop | Self::CloakTopFiveChooseTwo
            | Self::ManifestDread
            | Self::ManifestDreadAttachSource
            | Self::ManifestForTargetController { .. }
            | Self::ManifestTopAttachSourceAsAura
            | Self::KinshipReveal { .. }
            | Self::RevealColoredHandThenEffect { .. }
            | Self::Discover { .. }
            | Self::ReturnOwnCommanderToHand
            | Self::DrawAndLoseLifeByOwnedCommanderManaValue
            | Self::DistributeCounters { .. }
            | Self::PlaceSourceDepartureCounters { .. }
            | Self::OfferModularCounterTransfer { .. }
            | Self::OfferGraftCounterMovement
            | Self::ChooseMyriadTokenDestinations
            | Self::EncoreTokens
            | Self::Extort
            | Self::RecycleGraveyardsIntoLibraries { .. }
            | Self::ReturnRandomGraveyardCards { .. }
            | Self::PrepareSource
            | Self::PrepareTarget { .. }
            | Self::GainClassLevel { .. }
            | Self::Connive { .. }
            | Self::ChooseCreatureType { .. }
            | Self::ChooseBasicLandType { .. }
            | Self::SetTargetBasicLandType { .. }
            | Self::AddCountersToAttached { .. }
            | Self::AddCountersToTargets { .. }
            | Self::CounterContextStack { .. }
            | Self::SuspectSourceAttachment
            | Self::SuspectSource
            | Self::ClearSuspected { .. }
            | Self::Endure { .. }
            | Self::ReanimateWithFollowup { .. }
            | Self::ReanimateThenGainToughness
            | Self::ReanimateControllerGraveyardTop { .. }
            | Self::ReanimateContextCardLki { .. }
            | Self::ReturnContextCardLkiToOwnerHand { .. }
            | Self::ReanimateAttachmentDeparture { .. }
            | Self::ModifyTargets { .. }
            | Self::ModifyAnnouncedCreatures { .. }
            | Self::GrantTemporaryLandMana { .. }
            | Self::GrantTemporaryBounceActivation { .. }
            | Self::ModifyControllerCreaturesThenUntap { .. }
            | Self::ModifyControllerSubtypesThenUntap { .. }
            | Self::AnimateSourceLand { .. }
            | Self::AnimateAnnouncedLand { .. }
            | Self::SetControlledCreatureBaseToX { .. }
            | Self::ProhibitDamageGroupBlocking
            | Self::ProhibitPreventionUntilEndOfTurn
            | Self::ProhibitLifeGainUntilEndOfTurn { .. }
            | Self::LockControllerLifeTotalUntilEndOfTurn
            | Self::SetTargetGroupColorUntilEndOfTurn { .. }
            | Self::GrantFlyingToAnnouncedAttackers
            | Self::SetTargetZoneColor { .. }
            | Self::AddTargetColorUntilEndOfTurn { .. }
            | Self::ChooseAttackingTokenDestinations { .. }
            | Self::ExileSourceAttachment { .. }
            | Self::DestroySourceAttachment { .. }
            | Self::TapSourceAttachment { .. }
            | Self::TapEventObject { .. }
            | Self::ProhibitNextUntapEventObject { .. }
            | Self::PhaseOutSource
            | Self::ApplyDelayedReferredObject { .. }
            | Self::MoveEventCardToOwnerZone { .. }
            | Self::PutExiledCardInOwnerGraveyard { .. }
            | Self::ExileDeathArrivals
            | Self::Haunt { .. }
            | Self::ExileDeathForReflexive { .. }
            | Self::ExileDistinctControllerTargets
            | Self::ReturnDistinctOpponentPermanentsToHand
            | Self::ExileDeathArrivalsThenReturnTargetToHand { .. }
            | Self::ShuffleTargetIntoLibraryThenOwnerDiscovers { .. }
            | Self::ReanimateGraveyardTargetsWithSelfDamage
            | Self::ExileDiscardedCardForPlay { .. }
            | Self::CastTargetedGraveyardSpell { .. }
            | Self::CastFromTopLibrary { .. }
            | Self::DungeonRunestoneCaverns
            | Self::DungeonMadWizardLair
            | Self::DungeonThroneOfTheDeadThree
            | Self::BoundedHandCast { .. }
            | Self::ExileTopAndChooseForPlay { .. }
            | Self::GrantCastPermission { .. }
            | Self::GrantSetDeclarationRestriction { .. }
            | Self::DestroyAllWithFollowup { .. }
            | Self::AttachTargetEquipment { .. }
            | Self::AttachTargetAuraOrEquipment
            | Self::AttachSourceAura
            | Self::AttachTargetToEntry { .. }
            | Self::AttachSourceToEntry
            | Self::AttachEntryToTarget { .. }
            | Self::DamageWithDeathExile { .. }
            | Self::CreaturePowerDamageBy { .. }
            | Self::Station
            | Self::Incubate { .. }
            | Self::Earthbend { .. }
            | Self::CreateTokenThenCounters { .. }
            | Self::ChooseDamageSource { .. }
            | Self::RemoveCounters { .. }
            | Self::AddDoublePlusCountersAndGainLife { .. }
            | Self::DoubleControllerCounters
            | Self::IncrementTargetCounterKinds { .. }
            | Self::DoubleCountersOnTargets { .. }
            | Self::DestroyByManaValue { .. }
            | Self::DestroyCreatureIf { .. }
            | Self::DestroyAttachedSet { .. }
            | Self::ApplyCreatureClause { .. }
            | Self::PlaceCounterKindsOnAnnouncedGroups { .. }
            | Self::UntapAndModifyAnnouncedCreatures { .. }
            | Self::SetAnnouncedTargetsTapped { .. }
            | Self::TapAnnouncedPermanentsOfTargetPlayer
            | Self::DestroyForControllerTokens { .. }
            | Self::ReturnAnnouncedGraveyardTargetsToHand
            | Self::MoveAnnouncedTargets { .. }
            | Self::DestroyTargets { .. }
            | Self::MoveCounters { .. }
            | Self::DestroySource
            | Self::GoadAttackTargets
            | Self::DestroyBlockingPair
            | Self::DestroyEventObject { .. }
            | Self::CopyUntilEndOfTurn { .. }
            | Self::GrantNextUncounterable { .. }
            | Self::GrantNextSpellCostReduction { .. }
            | Self::GrantCastBenefits { .. }
            | Self::ReflexiveTrigger { .. }
            | Self::LoseOnUnpaidUpkeep
            | Self::LoseTargetPlayer
            | Self::LoseControllerAtGrantedEndStep
            | Self::ExtraTurnWithEndStepLoss { .. }
            | Self::WinGame { .. }
            | Self::WinOnAttackTotals
            | Self::SetLifeTotal { .. }
            | Self::ExchangeLifeTotals { .. }
            | Self::ExchangeLifeAndSourceCharacteristic { .. }
            | Self::SwitchAnnouncedCreatureStats
            | Self::SwitchPowerToughness { .. }
            | Self::MultiplyStats { .. }
            | Self::RequireBlockingThisCombat { .. }
            | Self::NinjutsuEntry
            | Self::BecomeBlocked { .. }
            | Self::RemoveFromCombat { .. }
            | Self::ChooseGraveyardCardToZone { .. }
            | Self::CreateTokenDynamicPT { .. } => true,
            Self::CreateEmblem(spec) => spec.requires_v6(),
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
            Self::CounterAbilityAndDestroySource
            | Self::CounterSpellIfColor { .. }
            | Self::CounterSpellIf { .. } => true,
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
            Self::ScheduleTurnSkip { .. } => true,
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
                matches!(instruction, HandSelection::PutLandTapped) || instruction.requires_v6()
            }
            Self::Library { instruction } => instruction.clone().requires_v6(),
            Self::EntryXTokenCohort { .. } | Self::AnnouncedXTokenThreshold { .. } => true,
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
                optional.has_controller_trigger_body()
                    || matches!(optional.actor, RecipientRef::TargetController { .. })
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
            Self::ModifyTargetBoundSelection {
                selector,
                modifier,
                ..
            } => {
                let predicate = match selector {
                    TargetBoundSelection::SameNameAsTarget { predicate, .. }
                    | TargetBoundSelection::ControlledByTargetPlayer { predicate, .. } => predicate,
                };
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
            | Self::ScheduleTurnSkip { .. }
            | Self::GainLifeAmount { .. }
            | Self::Reanimate { .. }
            | Self::TapTarget { .. }
            | Self::TapTargetWhileSourceRemainsTapped { .. }
            | Self::TapTargetForManaValue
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
            Self::ModifyTargetBoundSelection {
                selector,
                modifier,
                ..
            } => {
                let predicate = match selector {
                    TargetBoundSelection::SameNameAsTarget { predicate, .. }
                    | TargetBoundSelection::ControlledByTargetPlayer { predicate, .. } => predicate,
                };
                predicate.requires_v4() || modifier.keywords.contains(&super::Keyword::Shroud)
            }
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
            | Self::UnearthSource
            | Self::GrantDeclarationRestriction { .. }
            | Self::CreateTokenAttackThisCombat { .. } => true,
            Self::Library { instruction } => matches!(
                instruction,
                LibraryInstruction::Selection { .. }
                    | LibraryInstruction::Shuffle
                    | LibraryInstruction::PlayAttackerTopWhileExiled
                    | LibraryInstruction::PlayOpponentsTopWhileExiled
                    | LibraryInstruction::PlayOpponentTopThisTurn
                    | LibraryInstruction::PlayOpponentTopThreeNextOwnTurn
                    | LibraryInstruction::ShuffleTargetPlayer
                    | LibraryInstruction::ExileTopAndPermit { .. }
                    | LibraryInstruction::ExileAmountAndPermit { .. }
                    | LibraryInstruction::ExileTop { .. }
            ),
            Self::OptionalControlled { optional } => !optional.has_legacy_closed_body(),
            Self::Reanimate { entry_counter, .. } => entry_counter.is_some(),
            Self::AddCounters { kind, .. } | Self::AddSourceCounters { kind, .. } => {
                *kind == CounterKind::Page
            }
            _ => false,
        }
    }

    pub(crate) fn is_upkeep_loss_payment(&self) -> bool {
        matches!(self, Self::OfferOptionalManaPayment {
            payer: RecipientRef::Controller, then_body, else_body, ..
        } if then_body.is_empty() && matches!(else_body.as_slice(), [Self::LoseOnUnpaidUpkeep]))
    }

    pub(crate) fn is_spell_controller_damage_choice(&self) -> bool {
        matches!(self, Self::ChooseOption {
            player: RecipientRef::TargetController { slot: 0 }, target: Some(0), options,
        } if matches!(options.as_slice(), [accept, decline]
            if matches!(accept.as_slice(), [Self::DamageTo {
                amount: 1.., recipient: RecipientRef::TargetController { slot: 0 }
            }]) && matches!(decline.as_slice(), [Self::CounterStackTarget {
                target: 0, destination: CounterTargetDestination::Graveyard,
            }])))
    }

    pub(crate) fn is_creature_mana_parity_choice(&self) -> bool {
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

    pub(crate) fn is_announced_x_color_damage_choice(&self) -> bool {
        matches!(self, Self::ChooseOption { player: RecipientRef::Controller, target: None, .. })
            && *self == Self::announced_x_color_damage_choice()
    }

    pub(crate) fn is_target_color_choice(&self) -> bool {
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

    pub(crate) fn is_counter_library_choice(&self) -> bool {
        matches!(self, Self::ChooseOption {
            player: RecipientRef::Controller, target: Some(0), options,
        } if matches!(options.as_slice(), [top, bottom]
            if matches!(top.as_slice(), [Self::CounterStackTarget {
                target: 0, destination: CounterTargetDestination::OwnerLibraryTop
            }]) && matches!(bottom.as_slice(), [Self::CounterStackTarget {
                target: 0, destination: CounterTargetDestination::OwnerLibraryBottom
            }])))
    }

    pub(crate) fn is_retarget_payment(&self) -> bool {
        matches!(self, Self::OfferOptionalManaPayment {
            payer: RecipientRef::TargetController { slot: 0 }, price, then_body, else_body,
        } if price.generic == 2 && price.colored == [0; 6] && then_body.is_empty()
            && matches!(else_body.as_slice(), [Self::ChangeSingleSpellTarget]))
    }

    pub fn attached_player_attack_untap_body() -> [Self; 2] {
        use crate::game::artifacts::object_predicate::ControllerSeatBinding;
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

    pub(crate) fn uses_source_power_damage(&self) -> bool {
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

    pub(crate) fn is_gate_count_land_animation(&self) -> bool {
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

fn requires_v4_recipient(recipient: &RecipientRef) -> bool {
    matches!(recipient, RecipientRef::Battlefield { predicate } if predicate.requires_v4())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::game::combat::declaration_rules::DeclarationRestriction;

    #[test]
    fn reanimation_for_owner_requires_the_declared_single_slot() {
        let first = super::Operation::ReanimateTargetToOwner { target: 0 };
        assert!(first.validate().is_ok());
        assert!(first.requires_v6());
        let extra = super::Operation::ReanimateTargetToOwner { target: 1 };
        assert!(extra.validate().is_err());
    }

    #[test]
    fn temporary_haste_and_counter_removal_preserve_bindings() {
        let haste = Operation::CreateTokenWithTemporaryHaste {
            token: "fixture".into(), count: 2, cleanup: Some(TokenCleanup::SacrificeAtEndStep),
        };
        let remove = Operation::RemoveAllTargetCounters {
            target: 0, counter: Some(CounterKind::MinusOneMinusOne),
        };
        assert_eq!(remove.target_slot(), Some(0));
        assert_eq!(haste.token_definition().map(String::as_str), Some("fixture"));
        for op in [haste, remove] {
            assert!(op.requires_v6());
            assert_eq!(serde_json::from_value::<Operation>(serde_json::to_value(&op).unwrap()).unwrap(), op);
        }
    }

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
            entry_counters: Vec::new(),
            transformed: false,
        };
        assert!(linked_return.requires_v6());
        assert!(linked_return.validate().is_ok());
        assert!(Operation::ReturnLinkedExiled {
            lifetime: ExileLinkLifetime::LinkedSourceEffect,
            destination: LinkedReturnDestination::BattlefieldController,
            tapped: false,
            delayed_next_end_step: false,
            entry_counters: Vec::new(),
            transformed: true,
        }
        .validate()
        .is_ok());
        assert!(Operation::ReturnLinkedExiled {
            lifetime: ExileLinkLifetime::LinkedSourceEffect,
            destination: LinkedReturnDestination::BattlefieldOwner,
            tapped: false,
            delayed_next_end_step: false,
            entry_counters: Vec::new(),
            transformed: true,
        }
        .validate()
        .is_ok());
        assert!(Operation::ReturnLinkedExiled {
            lifetime: ExileLinkLifetime::LinkedSourceEffect,
            destination: LinkedReturnDestination::Hand,
            tapped: false,
            delayed_next_end_step: false,
            entry_counters: Vec::new(),
            transformed: true,
        }
        .validate()
        .is_err());
        assert!(Operation::ReturnLinkedExiled {
            lifetime: ExileLinkLifetime::ReturnOnSourceDeparture,
            destination: LinkedReturnDestination::BattlefieldOwner,
            tapped: false,
            delayed_next_end_step: false,
            entry_counters: Vec::new(),
            transformed: true,
        }
        .validate()
        .is_err());
        assert!(Operation::ReturnLinkedExiled {
            lifetime: ExileLinkLifetime::LinkedSourceEffect,
            destination: LinkedReturnDestination::BattlefieldController,
            tapped: true,
            delayed_next_end_step: false,
            entry_counters: Vec::new(),
            transformed: true,
        }
        .validate()
        .is_err());
        assert!(Operation::ReturnLinkedExiled {
            lifetime: ExileLinkLifetime::LinkedSourceEffect,
            destination: LinkedReturnDestination::BattlefieldController,
            tapped: false,
            delayed_next_end_step: true,
            entry_counters: Vec::new(),
            transformed: true,
        }
        .validate()
        .is_err());
        assert!(Operation::ReturnLinkedExiled {
            lifetime: ExileLinkLifetime::LinkedSourceEffect,
            destination: LinkedReturnDestination::BattlefieldController,
            tapped: false,
            delayed_next_end_step: false,
            entry_counters: vec![LinkedEntryCounter {
                kind: CounterKind::PlusOnePlusOne,
                count: 1,
            }],
            transformed: true,
        }
        .validate()
        .is_err());
        assert!(Operation::ReturnLinkedExiled {
            lifetime: ExileLinkLifetime::LinkedSourceEffect,
            destination: LinkedReturnDestination::Hand,
            tapped: true,
            delayed_next_end_step: false,
            entry_counters: Vec::new(),
            transformed: false,
        }
        .validate()
        .is_err());
        assert!(Operation::ReturnLinkedExiled {
            lifetime: ExileLinkLifetime::ReturnOnSourceDeparture,
            destination: LinkedReturnDestination::BattlefieldOwner,
            tapped: false,
            delayed_next_end_step: true,
            entry_counters: Vec::new(),
            transformed: false,
        }
        .validate()
        .is_err());
        assert!(Operation::ReturnLinkedExiled {
            lifetime: ExileLinkLifetime::LinkedSourceEffect,
            destination: LinkedReturnDestination::Hand,
            tapped: false,
            delayed_next_end_step: true,
            entry_counters: Vec::new(),
            transformed: false,
        }
        .validate()
        .is_err());
        assert!(Operation::ReturnLinkedExiled {
            lifetime: ExileLinkLifetime::LinkedSourceEffect,
            destination: LinkedReturnDestination::BattlefieldOwner,
            tapped: false,
            delayed_next_end_step: true,
            entry_counters: vec![LinkedEntryCounter {
                kind: CounterKind::PlusOnePlusOne,
                count: 1,
            }],
            transformed: false,
        }
        .validate()
        .is_ok());
        assert!(Operation::ReturnLinkedExiled {
            lifetime: ExileLinkLifetime::LinkedSourceEffect,
            destination: LinkedReturnDestination::Hand,
            tapped: false,
            delayed_next_end_step: false,
            entry_counters: vec![LinkedEntryCounter {
                kind: CounterKind::PlusOnePlusOne,
                count: 1,
            }],
            transformed: false,
        }
        .validate()
        .is_err());
        assert!(Operation::ReturnLinkedExiled {
            lifetime: ExileLinkLifetime::LinkedSourceEffect,
            destination: LinkedReturnDestination::BattlefieldOwner,
            tapped: false,
            delayed_next_end_step: false,
            entry_counters: vec![
                LinkedEntryCounter {
                    kind: CounterKind::PlusOnePlusOne,
                    count: 1,
                },
                LinkedEntryCounter {
                    kind: CounterKind::PlusOnePlusOne,
                    count: 2,
                },
            ],
            transformed: false,
        }
        .validate()
        .is_err());
        assert!(Operation::ReturnLinkedExiled {
            lifetime: ExileLinkLifetime::LinkedSourceEffect,
            destination: LinkedReturnDestination::BattlefieldOwner,
            tapped: false,
            delayed_next_end_step: false,
            entry_counters: vec![LinkedEntryCounter {
                kind: CounterKind::Keyword(CounterKeyword::Flying),
                count: 0,
            }],
            transformed: false,
        }
        .validate()
        .is_err());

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
            mandatory: false,
        }
        .validate()
        .is_ok());
        assert!(Operation::OfferOptionalPayment {
            payer: RecipientRef::Controller,
            cost: OptionalPaymentCost::PayLife { amount: 2 },
            then_body: vec![Operation::Draw { amount: 1 }],
            else_body: Vec::new(),
            mandatory: false,
        }
        .validate()
        .is_ok());
        let empty_optional_payment_err = Operation::OfferOptionalPayment {
            payer: RecipientRef::Controller,
            cost: OptionalPaymentCost::PayLife { amount: 2 },
            then_body: Vec::new(),
            else_body: Vec::new(),
            mandatory: false,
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
        .is_ok());
        assert!(Operation::CreateToken {
            token: "tok-1".into(),
            count: 1,
            recipient: Some(RecipientRef::Battlefield {
                predicate: ObjectPredicate::default(),
            }),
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

        // Optional mana payment accepts DeclaredAttack, rejects non-player payer,
        // and exposes target_controller_slot.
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
        .is_ok());
        assert!(Operation::OfferOptionalManaPayment {
            payer: RecipientRef::Battlefield {
                predicate: ObjectPredicate::default(),
            },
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
            remove_keywords: Vec::new(),
            protection: Vec::new(),
            granted_abilities: Vec::new(),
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
            Operation::ModifyBoundAttackerDynamic {
                per: None,
                power: AmountExpr::Fixed(2),
                toughness: AmountExpr::Fixed(0),
                keywords: vec![Keyword::Trample],
            },
            Operation::ModifyBoundEntryObject {
                modifier: modifier.clone(),
            },
            Operation::ModifyOtherDeclaredAttackers { modifier },
            Operation::ModifySourcePerDistinctDefendingPlayer,
            Operation::ModifySourcePerExtraBlocker { amount: 2, shrink: None },
            Operation::OfferOptionalPayment {
                payer: RecipientRef::TargetController { slot: 1 },
                cost: OptionalPaymentCost::PayLife { amount: 2 },
                then_body: vec![Operation::Draw { amount: 1 }],
                else_body: Vec::new(),
                mandatory: false,
            },
            Operation::SetPublicTapState {
                predicate: battlefield_predicate.clone(),
                tapped: true,
                exclude_source: true,
                target_player: Some(0),
            },
            Operation::ScheduleExtraCombat {
                plan: ExtraCombatPlan {
                    untap: ExtraCombatUntapScope::ControlledCreatures,
                    phase_mode: ExtraCombatPhaseMode::CombatAndMainAfterMain,
                    rider: ExtraCombatRider::None,
                },
            },
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Target { slot: 0 },
                mode: DamagePreventionMode::Amount {
                    amount: AmountExpr::Fixed(3),
                },
                damage_kind: DamagePreventionKind::Combat,
                application_group: Some("stack:1".into()),
                scope: None,
                aftermath: None,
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
            Operation::DiscardDrawUpTo {
                maximum: Some(2),
                draw_offset: 0,
            },
            Operation::DiscardDrawUpTo {
                maximum: None,
                draw_offset: 1,
            },
            Operation::DiscardHandsThenDraw {
                players: RecipientRef::Controller,
                draw_offset: 1,
            },
            Operation::SearchNamedLibraryOrGraveyard {
                name: "Example".into(),
                optional: true,
            },
            Operation::ProhibitNextUntap {
                target: 0,
                steps: 1,
            },
            Operation::TapTargetWhileSourceRemainsTapped { target: 0 },
            Operation::Exploit,
            Operation::TemptWithTheRing,
            Operation::VentureIntoDungeon,
            Operation::TakeInitiative,
            Operation::AcquireMonarch {
                recipient: RecipientRef::Controller,
            },
            Operation::CumulativeUpkeep {
                cost_per_counter: one_mana,
            },
            Operation::ScheduleDelayedTrigger {
                timing: DelayedScheduleTiming::SameTurnCreatureCasts,
                ability_id: "delayed_creatures".into(),
                bind_source: false,
                object_binding: None,
            },
            Operation::ScheduleDelayedTrigger {
                timing: DelayedScheduleTiming::NextEndStep,
                ability_id: "delayed_1".into(),
                bind_source: true,
                object_binding: Some(DelayedObjectBinding::Source),
            },
            Operation::ApplyDelayedReferredObject {
                action: DelayedFixedObjectAction::Destroy {
                    regeneration: RegenerationPolicy::Allowed,
                },
            },
            Operation::CounterStackFollowup {
                guard: None,
                follow_if_uncounterable: false,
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
                    battlefield_controller: None,
                    battlefield_tapped: false,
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

        // ShieldAftermath validation, token_definition(), and serde roundtrip.
        for aftermath in [
            ShieldAftermath::GainLifeToController { per_prevented: 1 },
            ShieldAftermath::PutCountersOnRecipient {
                counter: CounterKind::PlusOnePlusOne,
                per_prevented: 1,
            },
            ShieldAftermath::CreateTokens {
                token: "tok:inkling".into(),
                per_prevented: 1,
            },
            ShieldAftermath::DealDamageToPreventedSourceCreatureOrController { per_prevented: 1 },
        ] {
            let op = Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Target { slot: 0 },
                mode: DamagePreventionMode::All,
                damage_kind: DamagePreventionKind::Any,
                application_group: None,
                scope: None,
                aftermath: Some(aftermath.clone()),
            };
            assert!(op.validate().is_ok(), "{op:?} must validate");
            assert!(op.requires_v6());
            let json = serde_json::to_value(&op).unwrap();
            assert_eq!(serde_json::from_value::<Operation>(json).unwrap(), op);
            if let ShieldAftermath::CreateTokens { token, .. } = &aftermath {
                assert_eq!(op.token_definition(), Some(token));
            } else {
                assert_eq!(op.token_definition(), None);
            }
        }
        assert!(ShieldAftermath::GainLifeToController { per_prevented: 2 }
            .validate(DamagePreventionSubject::Controller)
            .is_err());
        assert!(ShieldAftermath::PutCountersOnRecipient {
            counter: CounterKind::PlusOnePlusOne,
            per_prevented: 1,
        }
        .validate(DamagePreventionSubject::Any)
        .is_err());
        assert!(ShieldAftermath::PutCountersOnRecipient {
            counter: CounterKind::PlusOnePlusOne,
            per_prevented: 0,
        }
        .validate(DamagePreventionSubject::Target { slot: 0 })
        .is_err());
        assert!(ShieldAftermath::CreateTokens {
            token: "   ".into(),
            per_prevented: 1,
        }
        .validate(DamagePreventionSubject::Controller)
        .is_err());
        assert!(ShieldAftermath::DealDamageToPreventedSourceCreatureOrController {
            per_prevented: 0,
        }
        .validate(DamagePreventionSubject::Any)
        .is_err());

        // Key negative validations and helper dispatch checks.
        assert!(Operation::CreateDamagePreventionShield {
            subject: DamagePreventionSubject::Any,
            mode: DamagePreventionMode::Amount {
                amount: AmountExpr::Fixed(1),
            },
            damage_kind: DamagePreventionKind::Any,
            application_group: None,
            scope: None,
            aftermath: None,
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
                battlefield_controller: None,
                battlefield_tapped: false,
            },
        }
        .validate()
        .is_err());
        assert!(Operation::CounterStackFollowup {
            guard: None,
            follow_if_uncounterable: false,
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
                mandatory: false,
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

        let manifest_dread = Operation::ManifestDread;
        assert!(manifest_dread.requires_v6());
        assert!(!manifest_dread.requires_v4());
        assert!(!manifest_dread.requires_v5());
        assert_eq!(manifest_dread.target_slot(), None);
        assert!(manifest_dread.target_slots().is_empty());
        assert!(!manifest_dread.uses_damage_source());
        assert!(manifest_dread.validate().is_ok());
        let dread_json = serde_json::to_value(&manifest_dread).unwrap();
        assert_eq!(dread_json["op"], "manifest_dread");
        assert_eq!(
            serde_json::from_value::<Operation>(dread_json).unwrap(),
            manifest_dread
        );
        // Note: serde ignores unknown fields on unit variants inside internally tagged enums
        // (`#[serde(tag = "op")]`); `ManifestDread` is referenced across other files so it
        // remains a unit variant here (matching `UnattachSource` above).
        assert!(
            serde_json::from_value::<Operation>(
                serde_json::json!({ "op": "manifest_dread", "extra": true })
            )
            .is_ok()
        );

        for bad in [
            serde_json::json!({ "op": "goad", "target": 0, "extra": true }),
            serde_json::json!({ "op": "detain", "target": 0, "extra": true }),
            serde_json::json!({ "op": "suspect", "target": 0, "extra": true }),
        ] {
            assert!(serde_json::from_value::<Operation>(bad).is_err());
        }
    }

    #[test]
    fn wave6_batch7_operations_serde_v6_targets_and_validation() {
        let modular = Operation::OfferModularCounterTransfer { target: 2 };
        assert!(modular.requires_v6());
        assert_eq!(modular.target_slot(), Some(2));
        assert_eq!(modular.target_slots(), vec![2]);
        assert!(modular.validate().is_ok());
        assert_eq!(
            serde_json::from_value::<Operation>(serde_json::to_value(&modular).unwrap()).unwrap(),
            modular
        );

        for (op, name) in [
            (
                Operation::OfferGraftCounterMovement,
                "offer_graft_counter_movement",
            ),
            (
                Operation::ChooseMyriadTokenDestinations,
                "choose_myriad_token_destinations",
            ),
            (Operation::EncoreTokens, "encore_tokens"),
            (Operation::Extort, "extort"),
            (Operation::PrepareSource, "prepare_source"),
            (Operation::BecomeSaddled, "become_saddled"),
        ] {
            assert!(op.requires_v6());
            assert_eq!(op.target_slot(), None);
            assert!(op.validate().is_ok());
            let json = serde_json::to_value(&op).unwrap();
            assert_eq!(json["op"], name);
            assert_eq!(serde_json::from_value::<Operation>(json).unwrap(), op);
        }

        let recycle = Operation::RecycleGraveyardsIntoLibraries {
            players: RecipientRef::TargetController { slot: 1 },
            include_hand: false,
            include_source: true,
            nonland_only: false,
            return_owned_commanders: false,
            placement: RecycleLibraryPlacement::RandomBottom,
        };
        assert!(recycle.requires_v6());
        assert_eq!(recycle.target_slot(), Some(1));
        assert_eq!(recycle.target_controller_slot(), Some(1));
        assert!(recycle.validate().is_ok());
        let json = serde_json::to_value(&recycle).unwrap();
        assert!(json.get("include_hand").is_none());
        assert_eq!(json["include_source"], true);
        assert_eq!(json["placement"], "random_bottom");
        assert_eq!(serde_json::from_value::<Operation>(json).unwrap(), recycle);

        assert!(Operation::RecycleGraveyardsIntoLibraries {
            players: RecipientRef::Battlefield {
                predicate: ObjectPredicate::default(),
            },
            include_hand: false,
            include_source: false,
            nonland_only: false,
            return_owned_commanders: false,
            placement: RecycleLibraryPlacement::Shuffle,
        }
        .validate()
        .is_err());

        let class_lvl = Operation::GainClassLevel { level: 2 };
        assert!(class_lvl.requires_v6());
        assert_eq!(class_lvl.target_slot(), None);
        assert!(class_lvl.validate().is_ok());
        assert_eq!(
            serde_json::from_value::<Operation>(serde_json::to_value(&class_lvl).unwrap()).unwrap(),
            class_lvl
        );
        assert!(Operation::GainClassLevel { level: 0 }.validate().is_err());
        assert!(Operation::GainClassLevel { level: 1 }.validate().is_err());

        // Mass reanimation via PublicZoneSelection::Filtered.
        let mass_reanimate = Operation::MovePublicZoneSet {
            selection: PublicZoneSelection::Filtered {
                origin: Zone::Graveyard,
                destination: Zone::Battlefield,
                axis: PublicZoneRelationAxis::Owner,
                scope: PublicZoneSeatScope::Any,
                exclude_source: false,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    ..ObjectPredicate::default()
                },
                battlefield_controller: Some(RecipientRef::TargetController { slot: 0 }),
                battlefield_tapped: true,
            },
        };
        assert!(mass_reanimate.requires_v6());
        assert_eq!(mass_reanimate.target_slot(), Some(0));
        assert_eq!(mass_reanimate.target_controller_slot(), Some(0));
        assert!(mass_reanimate.validate().is_ok());
        assert_eq!(
            serde_json::from_value::<Operation>(serde_json::to_value(&mass_reanimate).unwrap())
                .unwrap(),
            mass_reanimate
        );

        // Battlefield destination requires graveyard origin.
        assert!(Operation::MovePublicZoneSet {
            selection: PublicZoneSelection::Filtered {
                origin: Zone::Battlefield,
                destination: Zone::Battlefield,
                axis: PublicZoneRelationAxis::Owner,
                scope: PublicZoneSeatScope::Any,
                exclude_source: false,
                predicate: ObjectPredicate::default(),
                battlefield_controller: None,
                battlefield_tapped: false,
            },
        }
        .validate()
        .is_err());

        // Battlefield options rejected for non-battlefield destination.
        assert!(Operation::MovePublicZoneSet {
            selection: PublicZoneSelection::Filtered {
                origin: Zone::Graveyard,
                destination: Zone::Hand,
                axis: PublicZoneRelationAxis::Owner,
                scope: PublicZoneSeatScope::Any,
                exclude_source: false,
                predicate: ObjectPredicate::default(),
                battlefield_controller: None,
                battlefield_tapped: true,
            },
        }
        .validate()
        .is_err());
        assert!(Operation::MovePublicZoneSet {
            selection: PublicZoneSelection::Filtered {
                origin: Zone::Graveyard,
                destination: Zone::Exile,
                axis: PublicZoneRelationAxis::Owner,
                scope: PublicZoneSeatScope::Any,
                exclude_source: false,
                predicate: ObjectPredicate::default(),
                battlefield_controller: Some(RecipientRef::Controller),
                battlefield_tapped: false,
            },
        }
        .validate()
        .is_err());

        // Non-player battlefield_controller rejected.
        assert!(Operation::MovePublicZoneSet {
            selection: PublicZoneSelection::Filtered {
                origin: Zone::Graveyard,
                destination: Zone::Battlefield,
                axis: PublicZoneRelationAxis::Owner,
                scope: PublicZoneSeatScope::Any,
                exclude_source: false,
                predicate: ObjectPredicate::default(),
                battlefield_controller: Some(RecipientRef::Battlefield {
                    predicate: ObjectPredicate::default(),
                }),
                battlefield_tapped: false,
            },
        }
        .validate()
        .is_err());

        // Legacy Filtered JSON without new fields still deserializes with defaults.
        let legacy: PublicZoneSelection = serde_json::from_value(serde_json::json!({
            "filtered": {
                "origin": "graveyard",
                "destination": "exile",
                "axis": "owner",
                "scope": "any",
                "predicate": {}
            }
        }))
        .unwrap();
        assert!(matches!(
            legacy,
            PublicZoneSelection::Filtered {
                battlefield_controller: None,
                battlefield_tapped: false,
                ..
            }
        ));
    }

    #[test]
    fn move_public_zone_set_same_name_target_owner_and_followup_validate_and_roundtrip() {
        let same_name = Operation::MovePublicZoneSet {
            selection: PublicZoneSelection::SameName {
                origin: Zone::Battlefield,
                destination: Zone::Hand,
                axis: PublicZoneRelationAxis::Controller,
                scope: PublicZoneSeatScope::Any,
                target: 0,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..ObjectPredicate::default()
                },
            },
        };
        assert!(same_name.validate().is_ok());
        assert_eq!(same_name.target_slot(), Some(0));
        let sn_json = serde_json::to_value(&same_name).unwrap();
        assert_eq!(
            serde_json::from_value::<Operation>(sn_json).unwrap(),
            same_name
        );

        // Graveyard same-name rejects Controller axis.
        assert!(Operation::MovePublicZoneSet {
            selection: PublicZoneSelection::SameName {
                origin: Zone::Graveyard,
                destination: Zone::Hand,
                axis: PublicZoneRelationAxis::Controller,
                scope: PublicZoneSeatScope::Actor,
                target: 0,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    ..ObjectPredicate::default()
                },
            },
        }
        .validate()
        .is_err());

        // TargetOwner scope exposes target slot.
        let target_owner = Operation::MovePublicZoneSet {
            selection: PublicZoneSelection::Filtered {
                origin: Zone::Graveyard,
                destination: Zone::Exile,
                axis: PublicZoneRelationAxis::Owner,
                scope: PublicZoneSeatScope::TargetOwner { slot: 0 },
                exclude_source: false,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    ..ObjectPredicate::default()
                },
                battlefield_controller: None,
                battlefield_tapped: false,
            },
        };
        assert!(target_owner.validate().is_ok());
        assert_eq!(target_owner.target_slot(), Some(0));

        // Followup variants roundtrip and validate.
        let with_token = Operation::MovePublicZoneSetWithFollowup {
            selection: PublicZoneSelection::Filtered {
                origin: Zone::Graveyard,
                destination: Zone::Exile,
                axis: PublicZoneRelationAxis::Owner,
                scope: PublicZoneSeatScope::TargetPlayer { slot: 0 },
                exclude_source: false,
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    ..ObjectPredicate::default()
                },
                battlefield_controller: None,
                battlefield_tapped: false,
            },
            followup: PublicZoneFollowup {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    types_all: vec![CardType::Creature],
                    token: Some(false),
                    ..ObjectPredicate::default()
                },
                action: PublicZoneFollowupAction::CreateTokenPerCard {
                    token: "tok-spirit".into(),
                    quantity_per_card: 1,
                },
            },
        };
        assert!(with_token.validate().is_ok());
        assert_eq!(with_token.target_slot(), Some(0));
        assert_eq!(
            with_token.token_definition().map(String::as_str),
            Some("tok-spirit")
        );
        let fu_json = serde_json::to_value(&with_token).unwrap();
        assert_eq!(
            serde_json::from_value::<Operation>(fu_json).unwrap(),
            with_token
        );

        // Zero quantity / empty token fail closed.
        assert!(Operation::MovePublicZoneSetWithFollowup {
            selection: PublicZoneSelection::Filtered {
                origin: Zone::Graveyard,
                destination: Zone::Exile,
                axis: PublicZoneRelationAxis::Owner,
                scope: PublicZoneSeatScope::TargetPlayer { slot: 0 },
                exclude_source: false,
                predicate: ObjectPredicate::default(),
                battlefield_controller: None,
                battlefield_tapped: false,
            },
            followup: PublicZoneFollowup {
                predicate: ObjectPredicate::default(),
                action: PublicZoneFollowupAction::GainLifePerCard { amount_per_card: 0 },
            },
        }
        .validate()
        .is_err());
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

    #[test]
    fn return_to_hand_targets_modify_subtypes_and_mandatory_optional_payment_serde() {
        let bounce = Operation::ReturnToHandTargets {
            targets: vec![0, 2],
        };
        assert!(bounce.requires_v6());
        assert_eq!(bounce.target_slot(), Some(0));
        assert_eq!(bounce.target_slots(), vec![0, 2]);
        assert!(bounce.validate().is_ok());
        assert_eq!(
            serde_json::from_value::<Operation>(serde_json::to_value(&bounce).unwrap()).unwrap(),
            bounce
        );
        for bad in [vec![], vec![0, 1, 2, 3, 4, 5, 6], vec![1, 1]] {
            assert!(
                Operation::ReturnToHandTargets { targets: bad }
                    .validate()
                    .is_err()
            );
        }

        let subtypes_only = Operation::ModifyTargetSubtypes {
            target: 1,
            subtypes: vec!["avatar".into()],
            modifier: None,
        };
        assert!(subtypes_only.requires_v6());
        assert_eq!(subtypes_only.target_slot(), Some(1));
        assert_eq!(subtypes_only.target_slots(), vec![1]);
        assert!(subtypes_only.validate().is_ok());
        let subtypes_only_json = serde_json::to_value(&subtypes_only).unwrap();
        assert!(subtypes_only_json.get("modifier").is_none());
        assert_eq!(
            serde_json::from_value::<Operation>(subtypes_only_json).unwrap(),
            subtypes_only
        );

        let subtypes_with_mod = Operation::ModifyTargetSubtypes {
            target: 0,
            subtypes: vec!["pirate".into()],
            modifier: Some(Modifier {
                power: 1,
                toughness: 0,
                keywords: vec![Keyword::Flying],
                remove_keywords: Vec::new(),
                protection: Vec::new(),
                granted_abilities: Vec::new(),
            }),
        };
        assert!(subtypes_with_mod.requires_v6());
        assert!(subtypes_with_mod.validate().is_ok());
        assert_eq!(
            serde_json::from_value::<Operation>(serde_json::to_value(&subtypes_with_mod).unwrap())
                .unwrap(),
            subtypes_with_mod
        );
        for bad_subtypes in [
            vec![],
            vec!["".into()],
            vec!["Avatar".into()],
            vec![" avatar".into()],
            vec!["avatar".into(), "avatar".into()],
        ] {
            assert!(
                Operation::ModifyTargetSubtypes {
                    target: 0,
                    subtypes: bad_subtypes,
                    modifier: None,
                }
                .validate()
                .is_err()
            );
        }
        assert!(
            Operation::ModifyTargetSubtypes {
                target: 0,
                subtypes: vec!["avatar".into()],
                modifier: Some(Modifier {
                    power: 0,
                    toughness: 0,
                    keywords: Vec::new(),
                    remove_keywords: Vec::new(),
                    protection: Vec::new(),
                    granted_abilities: Vec::new(),
                }),
            }
            .validate()
            .is_err()
        );

        let optional_false = Operation::OfferOptionalPayment {
            payer: RecipientRef::Controller,
            cost: OptionalPaymentCost::PayLife { amount: 2 },
            then_body: vec![Operation::Draw { amount: 1 }],
            else_body: Vec::new(),
            mandatory: false,
        };
        let optional_false_json = serde_json::to_value(&optional_false).unwrap();
        assert!(optional_false_json.get("mandatory").is_none());
        assert_eq!(
            serde_json::from_value::<Operation>(optional_false_json).unwrap(),
            optional_false
        );

        let mandatory_true = Operation::OfferOptionalPayment {
            payer: RecipientRef::Controller,
            cost: OptionalPaymentCost::SacrificeSource,
            then_body: vec![Operation::Draw { amount: 1 }],
            else_body: Vec::new(),
            mandatory: true,
        };
        let mandatory_true_json = serde_json::to_value(&mandatory_true).unwrap();
        assert_eq!(mandatory_true_json["mandatory"], serde_json::json!(true));
        assert_eq!(
            serde_json::from_value::<Operation>(mandatory_true_json).unwrap(),
            mandatory_true
        );
    }

    #[test]
    fn connive_serde_v6_targets_and_validation() {
        let source_connive = Operation::Connive {
            card: ConniveCardRef::Source,
            player: ConnivePlayerRef::SourceConniveController,
            count: 1,
        };
        assert!(source_connive.requires_v6());
        assert!(!source_connive.requires_v4());
        assert!(!source_connive.requires_v5());
        assert_eq!(source_connive.target_slot(), None);
        assert!(source_connive.target_slots().is_empty());
        assert!(!source_connive.uses_damage_source());
        assert!(source_connive.validate().is_ok());
        let source_json = serde_json::to_value(&source_connive).unwrap();
        assert_eq!(
            source_json,
            serde_json::json!({
                "op": "connive",
                "card": { "kind": "source" },
                "player": { "kind": "source_connive_controller" },
                "count": 1
            })
        );
        assert_eq!(
            serde_json::from_value::<Operation>(source_json).unwrap(),
            source_connive
        );

        let targeted_connive = Operation::Connive {
            card: ConniveCardRef::Target { slot: 2 },
            player: ConnivePlayerRef::TargetCurrentController { slot: 2 },
            count: 1,
        };
        assert!(targeted_connive.requires_v6());
        assert_eq!(targeted_connive.target_slot(), Some(2));
        assert_eq!(targeted_connive.target_slots(), vec![2]);
        assert!(targeted_connive.validate().is_ok());
        let targeted_json = serde_json::to_value(&targeted_connive).unwrap();
        assert_eq!(
            targeted_json,
            serde_json::json!({
                "op": "connive",
                "card": { "kind": "target", "slot": 2 },
                "player": { "kind": "target_current_controller", "slot": 2 },
                "count": 1
            })
        );
        assert_eq!(
            serde_json::from_value::<Operation>(targeted_json).unwrap(),
            targeted_connive
        );

        let player_only_target = Operation::Connive {
            card: ConniveCardRef::Source,
            player: ConnivePlayerRef::TargetCurrentController { slot: 1 },
            count: 2,
        };
        assert_eq!(player_only_target.target_slot(), Some(1));
        assert_eq!(player_only_target.target_slots(), vec![1]);
        assert!(player_only_target.validate().is_ok());

        let card_only_target = Operation::Connive {
            card: ConniveCardRef::Target { slot: 3 },
            player: ConnivePlayerRef::SourceConniveController,
            count: 1,
        };
        assert_eq!(card_only_target.target_slot(), Some(3));
        assert_eq!(card_only_target.target_slots(), vec![3]);
        assert!(card_only_target.validate().is_ok());

        assert!(
            Operation::Connive {
                card: ConniveCardRef::Source,
                player: ConnivePlayerRef::SourceConniveController,
                count: 0,
            }
            .validate()
            .is_err()
        );
        assert!(
            Operation::Connive {
                card: ConniveCardRef::Target { slot: 0 },
                player: ConnivePlayerRef::TargetCurrentController { slot: 1 },
                count: 1,
            }
            .validate()
            .is_err()
        );

        // deny_unknown_fields rejects unexpected keys on Operation struct variants and
        // on struct variants of internally tagged enums. Note: serde ignores unknown fields
        // on unit variants inside internally tagged enums (`#[serde(tag = "kind")]`).
        for bad in [
            serde_json::json!({
                "op": "connive",
                "card": { "kind": "source" },
                "player": { "kind": "source_connive_controller" },
                "count": 1,
                "extra": true
            }),
            serde_json::json!({
                "op": "connive",
                "card": { "kind": "target", "slot": 0, "extra": true },
                "player": { "kind": "target_current_controller", "slot": 0 },
                "count": 1
            }),
            serde_json::json!({
                "op": "connive",
                "card": { "kind": "target", "slot": 0 },
                "player": { "kind": "target_current_controller", "slot": 0, "extra": true },
                "count": 1
            }),
        ] {
            assert!(serde_json::from_value::<Operation>(bad).is_err());
        }
        assert!(serde_json::from_value::<Operation>(serde_json::json!({
            "op": "connive",
            "card": { "kind": "source", "extra": true },
            "player": { "kind": "source_connive_controller" },
            "count": 1
        }))
        .is_ok());
        assert!(serde_json::from_value::<Operation>(serde_json::json!({
            "op": "connive",
            "card": { "kind": "source" },
            "player": { "kind": "source_connive_controller", "extra": true },
            "count": 1
        }))
        .is_ok());
    }

    #[test]
    fn source_attachment_ops_serde_v6_and_validation() {
        let untap = Operation::UntapSourceAttachment {
            relation: SourceAttachmentRelation::EnchantedObject,
        };
        let regen = Operation::RegenerateSourceAttachment {
            relation: SourceAttachmentRelation::EquippedObject,
        };
        let restrict = Operation::GrantSourceAttachmentDeclarationRestriction {
            relation: SourceAttachmentRelation::EnchantedObject,
            restriction: DeclarationRestriction::CantBeBlocked,
        };
        for op in [&untap, &regen, &restrict] {
            assert!(op.requires_v6());
            assert!(op.validate().is_ok());
            assert_eq!(op.target_slot(), None);
            let json = serde_json::to_value(op).unwrap();
            assert_eq!(&serde_json::from_value::<Operation>(json).unwrap(), op);
        }
        assert_eq!(
            serde_json::to_value(&untap).unwrap(),
            serde_json::json!({
                "op": "untap_source_attachment",
                "relation": "enchanted_object"
            })
        );
        assert_eq!(
            serde_json::to_value(&regen).unwrap(),
            serde_json::json!({
                "op": "regenerate_source_attachment",
                "relation": "equipped_object"
            })
        );
        assert_eq!(
            serde_json::to_value(&restrict).unwrap(),
            serde_json::json!({
                "op": "grant_source_attachment_declaration_restriction",
                "relation": "enchanted_object",
                "restriction": { "kind": "cant_be_blocked" }
            })
        );
    }

    #[test]
    fn choose_creature_type_serde_v6_slots_and_validation() {
        let valid_ops = [
            Operation::ChooseCreatureType {
                excluded: Some("wall".into()),
                effect: CreatureTypeChoiceEffect::SetSubtypes {
                    targets: CreatureTypeTargetSet::Target0,
                },
            },
            Operation::ChooseCreatureType {
                excluded: None,
                effect: CreatureTypeChoiceEffect::SetSubtypes {
                    targets: CreatureTypeTargetSet::SourceZoneObject,
                },
            },
            Operation::ChooseCreatureType {
                excluded: None,
                effect: CreatureTypeChoiceEffect::SetSubtypes {
                    targets: CreatureTypeTargetSet::SourceEnchantedPermanent,
                },
            },
            Operation::ChooseCreatureType {
                excluded: Some("wall".into()),
                effect: CreatureTypeChoiceEffect::SetSubtypes {
                    targets: CreatureTypeTargetSet::BattlefieldCreatures {
                        controller_only: false,
                    },
                },
            },
            Operation::ChooseCreatureType {
                excluded: None,
                effect: CreatureTypeChoiceEffect::SetSubtypes {
                    targets: CreatureTypeTargetSet::BattlefieldCreatures {
                        controller_only: true,
                    },
                },
            },
            Operation::ChooseCreatureType {
                excluded: None,
                effect: CreatureTypeChoiceEffect::ModifyMatching {
                    power: CreatureTypeAmount::CastX { coefficient: 1 },
                    toughness: CreatureTypeAmount::CastX { coefficient: 1 },
                    trample: true,
                },
            },
            Operation::ChooseCreatureType {
                excluded: None,
                effect: CreatureTypeChoiceEffect::ModifyMatching {
                    power: CreatureTypeAmount::Fixed(1),
                    toughness: CreatureTypeAmount::Fixed(0),
                    trample: false,
                },
            },
            Operation::ChooseCreatureType {
                excluded: None,
                effect: CreatureTypeChoiceEffect::Destroy { matching: false },
            },
            Operation::ChooseCreatureType {
                excluded: None,
                effect: CreatureTypeChoiceEffect::ApnapGraveyardReturn,
            },
            Operation::ChooseCreatureType {
                excluded: None,
                effect: CreatureTypeChoiceEffect::Result {
                    kind: ChosenCreatureTypeResult::TargetPlayerCreatureDrawAndLoss,
                    target_player: Some(RecipientRef::AnnouncedTarget { slot: 0 }),
                },
            },
        ];
        for op in &valid_ops {
            assert!(op.requires_v6(), "{op:?} must require v6");
            assert!(op.validate().is_ok(), "{op:?} must validate");
            let json = serde_json::to_value(op).unwrap();
            assert_eq!(&serde_json::from_value::<Operation>(json).unwrap(), op);
        }

        let target0 = &valid_ops[0];
        assert_eq!(target0.target_slot(), Some(0));
        assert_eq!(target0.target_slots(), vec![0]);
        assert_eq!(target0.target_controller_slot(), None);

        let result_target = Operation::ChooseCreatureType {
            excluded: None,
            effect: CreatureTypeChoiceEffect::Result {
                kind: ChosenCreatureTypeResult::TargetPlayerCreatureDrawAndLoss,
                target_player: Some(RecipientRef::TargetController { slot: 2 }),
            },
        };
        assert!(result_target.validate().is_ok());
        assert_eq!(result_target.target_slot(), Some(2));
        assert_eq!(result_target.target_slots(), vec![2]);
        assert_eq!(result_target.target_controller_slot(), Some(2));

        let no_target = &valid_ops[1];
        assert_eq!(no_target.target_slot(), None);
        assert!(no_target.target_slots().is_empty());

        for kind in [
            ChosenCreatureTypeResult::ControlledPermanentDraw,
            ChosenCreatureTypeResult::NonmatchingCreatureStats,
            ChosenCreatureTypeResult::NonmatchingCreatureReturn,
            ChosenCreatureTypeResult::ControlledCreaturePowerIndestructible,
            ChosenCreatureTypeResult::ControlledCreatureTreasure,
            ChosenCreatureTypeResult::OtherControlledPermanentProtection,
            ChosenCreatureTypeResult::OwnGraveyardCreatureReturn,
            ChosenCreatureTypeResult::RevealUntilEntry,
            ChosenCreatureTypeResult::ControlledCountRevealEntry,
        ] {
            let ok = Operation::ChooseCreatureType {
                excluded: None,
                effect: CreatureTypeChoiceEffect::Result {
                    kind,
                    target_player: None,
                },
            };
            assert!(ok.validate().is_ok());
            assert_eq!(ok.target_slot(), None);
            let json = serde_json::to_value(&ok).unwrap();
            assert_eq!(serde_json::from_value::<Operation>(json).unwrap(), ok);

            let extra_tp = Operation::ChooseCreatureType {
                excluded: None,
                effect: CreatureTypeChoiceEffect::Result {
                    kind,
                    target_player: Some(RecipientRef::AnnouncedTarget { slot: 0 }),
                },
            };
            assert!(extra_tp.validate().is_err());
        }

        // Validation rejections.
        let invalid_ops = [
            Operation::ChooseCreatureType {
                excluded: None,
                effect: CreatureTypeChoiceEffect::ModifyMatching {
                    power: CreatureTypeAmount::CastX { coefficient: 0 },
                    toughness: CreatureTypeAmount::Fixed(1),
                    trample: false,
                },
            },
            Operation::ChooseCreatureType {
                excluded: None,
                effect: CreatureTypeChoiceEffect::ModifyMatching {
                    power: CreatureTypeAmount::Fixed(1),
                    toughness: CreatureTypeAmount::CastX { coefficient: 0 },
                    trample: false,
                },
            },
            Operation::ChooseCreatureType {
                excluded: None,
                effect: CreatureTypeChoiceEffect::Result {
                    kind: ChosenCreatureTypeResult::TargetPlayerCreatureDrawAndLoss,
                    target_player: None,
                },
            },
            Operation::ChooseCreatureType {
                excluded: None,
                effect: CreatureTypeChoiceEffect::Result {
                    kind: ChosenCreatureTypeResult::TargetPlayerCreatureDrawAndLoss,
                    target_player: Some(RecipientRef::Controller),
                },
            },
            Operation::ChooseCreatureType {
                excluded: Some(String::new()),
                effect: CreatureTypeChoiceEffect::SetSubtypes {
                    targets: CreatureTypeTargetSet::SourceZoneObject,
                },
            },
            Operation::ChooseCreatureType {
                excluded: Some("   ".into()),
                effect: CreatureTypeChoiceEffect::SetSubtypes {
                    targets: CreatureTypeTargetSet::SourceZoneObject,
                },
            },
            Operation::ChooseCreatureType {
                excluded: Some(" wall".into()),
                effect: CreatureTypeChoiceEffect::SetSubtypes {
                    targets: CreatureTypeTargetSet::SourceZoneObject,
                },
            },
            Operation::ChooseCreatureType {
                excluded: Some("wa\nll".into()),
                effect: CreatureTypeChoiceEffect::SetSubtypes {
                    targets: CreatureTypeTargetSet::SourceZoneObject,
                },
            },
            Operation::ChooseCreatureType {
                excluded: Some("a".repeat(MAX_CREATURE_TYPE_LEN + 1)),
                effect: CreatureTypeChoiceEffect::SetSubtypes {
                    targets: CreatureTypeTargetSet::SourceZoneObject,
                },
            },
            Operation::ChooseCreatureType {
                excluded: Some("wall".into()),
                effect: CreatureTypeChoiceEffect::Destroy { matching: true },
            },
            Operation::ChooseCreatureType {
                excluded: Some("wall".into()),
                effect: CreatureTypeChoiceEffect::ApnapGraveyardReturn,
            },
        ];
        for op in &invalid_ops {
            assert!(op.validate().is_err(), "{op:?} must be rejected");
        }

        // Strict unknown-field rejection.
        for bad in [
            serde_json::json!({
                "op": "choose_creature_type",
                "effect": "apnap_graveyard_return",
                "extra": true
            }),
            serde_json::json!({
                "op": "choose_creature_type",
                "effect": { "destroy": { "matching": true, "extra": true } }
            }),
            serde_json::json!({
                "op": "choose_creature_type",
                "effect": {
                    "set_subtypes": {
                        "targets": { "battlefield_creatures": { "controller_only": true, "extra": true } }
                    }
                }
            }),
            serde_json::json!({
                "op": "choose_creature_type",
                "effect": {
                    "modify_matching": {
                        "power": { "cast_x": { "coefficient": 1, "extra": true } },
                        "toughness": { "fixed": 1 },
                        "trample": false
                    }
                }
            }),
        ] {
            assert!(serde_json::from_value::<Operation>(bad).is_err());
        }
    }

    #[test]
    fn wave3_additive_operations_serde_v6_and_validation() {
        let battlefield_predicate = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            ..ObjectPredicate::default()
        };
        let valid_ops = vec![
            Operation::AddCountersToTargets {
                targets: vec![0, 2],
                kind: CounterKind::PlusOnePlusOne,
                count: MultiTargetCounterAmount::Fixed(1),
                up_to: Some(2),
                support_source_context: Some(SupportSourceContext::Spell),
                announced_target_count: false,
            },
            Operation::AddCountersToTargets {
                targets: vec![1, 3],
                kind: CounterKind::PlusOnePlusOne,
                count: MultiTargetCounterAmount::SplitTwo,
                up_to: None,
                support_source_context: None,
                announced_target_count: false,
            },
            Operation::CounterContextStack {
                destination: CounterTargetDestination::Exile,
            },
            Operation::SuspectSourceAttachment,
            Operation::SuspectSource,
            Operation::ClearSuspected {
                predicate: Some(battlefield_predicate.clone()),
            },
            Operation::Endure {
                amount: AmountExpr::Fixed(2),
            },
            Operation::ReanimateWithFollowup {
                target: 0,
                tapped: true,
                entry_counter: Some(EntryCounterOperand {
                    kind: CounterKind::Finality,
                    count: 1,
                    required_type: CardType::Creature,
                }),
                followup: Box::new(ReanimateFollowup {
                    delayed_departure: Some(ReanimateDelayedDeparture {
                        departure: ReanimateDeparture::Exile,
                        end_step: ReanimateEndStep::ControllersNext,
                        exile_on_leave: true,
                    }),
                    haste_duration: Some(ReanimateHasteDuration::ZoneObject),
                    indestructible_own_turn_scry: false,
                    power_boost: 1,
                    entry_counter: None,
                    subtype_bonus_tokens: Some(ReanimateSubtypeBonusTokens {
                        count: 2,
                        subtype: "Elf".into(),
                        token: "elf_token".into(),
                    }),
                    transform_override: Some(ReanimateTransformOverride {
                        base_power: 1,
                        base_toughness: 1,
                        entry_counter: EntryCounterOperand {
                            kind: CounterKind::PlusOnePlusOne,
                            count: 1,
                            required_type: CardType::Creature,
                        },
                        keyword: Keyword::Flying,
                        subtype: "Spirit".into(),
                    }),
                }),
            },
            Operation::ReanimateControllerGraveyardTop {
                tapped: false,
                followup: Some(Box::new(ReanimateFollowup {
                    delayed_departure: Some(ReanimateDelayedDeparture {
                        departure: ReanimateDeparture::Exile,
                        end_step: ReanimateEndStep::Next,
                        exile_on_leave: false,
                    }),
                    haste_duration: Some(ReanimateHasteDuration::UntilEndOfTurn),
                    indestructible_own_turn_scry: true,
                    power_boost: 0,
                    entry_counter: None,
                    subtype_bonus_tokens: None,
                    transform_override: None,
                })),
            },
            Operation::ReanimateContextCardLki {
                controller: ReanimateReturnController::ContextOwner,
                tapped: false,
                entry_counter: None,
                return_as_enchantment: true,
                transformed_entry: false,
            },
            Operation::ReanimateAttachmentDeparture {
                graveyard_scope: AttachmentReturnGraveyardScope::Any,
                timing: AttachmentReturnTiming::Immediate,
                transformed: true,
            },
            Operation::ModifyTargets {
                targets: vec![0, 1, 2],
                modifier: Modifier {
                    power: 2,
                    toughness: 2,
                    ..Modifier::default()
                },
                up_to: Some(2),
                condition: Some(battlefield_predicate),
            },
            Operation::ChooseAttackingTokenDestinations {
                source: AttackingTokenSource::Fixed {
                    token: "soldier_1_1".into(),
                },
                amount: AmountExpr::Fixed(2),
                tapped: true,
                cleanup: Some(TokenCleanup::SacrificeAtEndStep),
                destination_scope: AttackDestinationScope::OpponentPlayerOrPlaneswalker,
                declared_defender_token: false,
                other_attacker_token_result: true,
            },
            Operation::ChooseAttackingTokenDestinations {
                source: AttackingTokenSource::CopyOf {
                    target: 1,
                    copy_exception: Some(TokenCopyException {
                        remove_legendary: true,
                        ..TokenCopyException::default()
                    }),
                },
                amount: AmountExpr::Fixed(1),
                tapped: true,
                cleanup: Some(TokenCleanup::ExileAtEndOfCombat),
                destination_scope: AttackDestinationScope::AnyOpponentOrPlaneswalker,
                declared_defender_token: true,
                other_attacker_token_result: false,
            },
        ];

        for op in &valid_ops {
            assert!(op.requires_v6(), "{op:?} must require v6");
            assert!(op.validate().is_ok(), "{op:?} must validate");
            let json = serde_json::to_value(op).unwrap();
            assert_eq!(&serde_json::from_value::<Operation>(json).unwrap(), op);
        }

        assert_eq!(valid_ops[0].target_slot(), Some(0));
        assert_eq!(valid_ops[0].target_slots(), vec![0, 2]);
        assert_eq!(valid_ops[2].target_slot(), None);
        assert_eq!(valid_ops[3].target_slot(), None);
        assert_eq!(valid_ops[4].target_slot(), None);
        assert_eq!(valid_ops[5].target_slot(), None);
        assert_eq!(valid_ops[6].target_slot(), None);
        assert_eq!(valid_ops[7].target_slot(), Some(0));
        assert_eq!(valid_ops[8].target_slot(), None);
        assert_eq!(valid_ops[9].target_slot(), None);
        assert_eq!(valid_ops[10].target_slot(), None);
        assert_eq!(valid_ops[11].target_slots(), vec![0, 1, 2]);
        assert_eq!(valid_ops[12].target_slot(), None);
        assert_eq!(
            valid_ops[12].token_definition().map(String::as_str),
            Some("soldier_1_1")
        );
        assert_eq!(
            valid_ops[12].token_creation_options(),
            Some(TokenCreationOptions {
                tapped: true,
                attacking: true,
                cleanup: Some(TokenCleanup::SacrificeAtEndStep),
            })
        );
        assert_eq!(valid_ops[13].target_slot(), Some(1));
        assert_eq!(valid_ops[13].token_definition(), None);

        for op in [
            Operation::AddCountersToTargets {
                targets: vec![0, 1, 2, 3],
                kind: CounterKind::PlusOnePlusOne,
                count: MultiTargetCounterAmount::Fixed(1),
                up_to: Some(4),
                support_source_context: None,
                announced_target_count: false,
            },
            Operation::AddCountersToTargets {
                targets: vec![0, 1, 2, 3, 4, 5],
                kind: CounterKind::PlusOnePlusOne,
                count: MultiTargetCounterAmount::Fixed(1),
                up_to: Some(6),
                support_source_context: Some(SupportSourceContext::Permanent),
                announced_target_count: false,
            },
        ] {
            assert!(op.requires_v6(), "{op:?} must require v6");
            assert!(op.validate().is_ok(), "{op:?} must validate");
        }

        let invalid_ops = vec![
            Operation::AddCountersToTargets {
                targets: vec![],
                kind: CounterKind::PlusOnePlusOne,
                count: MultiTargetCounterAmount::Fixed(1),
                up_to: None,
                support_source_context: None,
                announced_target_count: false,
            },
            Operation::AddCountersToTargets {
                targets: vec![0, 1, 2, 3, 4, 5, 6],
                kind: CounterKind::PlusOnePlusOne,
                count: MultiTargetCounterAmount::Fixed(1),
                up_to: None,
                support_source_context: None,
                announced_target_count: false,
            },
            Operation::AddCountersToTargets {
                targets: vec![0, 0],
                kind: CounterKind::PlusOnePlusOne,
                count: MultiTargetCounterAmount::Fixed(1),
                up_to: None,
                support_source_context: None,
                announced_target_count: false,
            },
            Operation::AddCountersToTargets {
                targets: vec![0],
                kind: CounterKind::PlusOnePlusOne,
                count: MultiTargetCounterAmount::Fixed(0),
                up_to: None,
                support_source_context: None,
                announced_target_count: false,
            },
            Operation::AddCountersToTargets {
                targets: vec![0, 1],
                kind: CounterKind::PlusOnePlusOne,
                count: MultiTargetCounterAmount::SplitTwo,
                up_to: Some(3),
                support_source_context: None,
                announced_target_count: false,
            },
            Operation::Endure {
                amount: AmountExpr::Fixed(0),
            },
            Operation::ReanimateWithFollowup {
                target: 0,
                tapped: false,
                entry_counter: None,
                followup: Box::new(ReanimateFollowup::default()),
            },
            Operation::ReanimateControllerGraveyardTop {
                tapped: false,
                followup: Some(Box::new(ReanimateFollowup::default())),
            },
            Operation::ReanimateAttachmentDeparture {
                graveyard_scope: AttachmentReturnGraveyardScope::Controller,
                timing: AttachmentReturnTiming::NextEndStep,
                transformed: true,
            },
            Operation::ReanimateContextCardLki {
                controller: ReanimateReturnController::Controller,
                tapped: false,
                entry_counter: Some(EntryCounterOperand {
                    kind: CounterKind::PlusOnePlusOne,
                    count: 0,
                    required_type: CardType::Creature,
                }),
                return_as_enchantment: false,
                transformed_entry: false,
            },
            Operation::ModifyTargets {
                targets: vec![0, 1, 2, 3, 4, 5],
                modifier: Modifier {
                    power: 1,
                    toughness: 1,
                    ..Modifier::default()
                },
                up_to: None,
                condition: None,
            },
            Operation::ModifyTargets {
                targets: vec![0, 1],
                modifier: Modifier::default(),
                up_to: None,
                condition: None,
            },
            Operation::ModifyTargets {
                targets: vec![0, 1],
                modifier: Modifier {
                    power: 1,
                    toughness: 1,
                    ..Modifier::default()
                },
                up_to: Some(0),
                condition: None,
            },
            Operation::ChooseAttackingTokenDestinations {
                source: AttackingTokenSource::Fixed {
                    token: String::new(),
                },
                amount: AmountExpr::Fixed(1),
                tapped: true,
                cleanup: None,
                destination_scope: AttackDestinationScope::OpponentPlayer,
                declared_defender_token: false,
                other_attacker_token_result: false,
            },
            Operation::ChooseAttackingTokenDestinations {
                source: AttackingTokenSource::Fixed {
                    token: "token".into(),
                },
                amount: AmountExpr::Fixed(0),
                tapped: true,
                cleanup: None,
                destination_scope: AttackDestinationScope::OpponentPlayer,
                declared_defender_token: false,
                other_attacker_token_result: false,
            },
        ];
        for op in &invalid_ops {
            assert!(op.validate().is_err(), "{op:?} must be rejected");
        }
    }

    #[test]
    fn zero_break_batch_operations_serde_v6_and_validation() {
        for origin in [CopySpecOrigin::EventObject, CopySpecOrigin::SourceAttachment] {
            let copy = Operation::CreateTokenCopy {
                target: 0,
                amount: AmountExpr::Fixed(1),
                recipient: Some(RecipientRef::Controller),
                tapped: false,
                attacking: false,
                cleanup: None,
                origin,
                copy_exception: None,
                temporary_keywords: Vec::new(),
                keyword_duration: None,
            };
            assert!(copy.requires_v6());
            assert_eq!(copy.target_slot(), None);
            assert!(copy.validate().is_ok());
            let json = serde_json::to_value(&copy).unwrap();
            assert_eq!(serde_json::from_value::<Operation>(json).unwrap(), copy);
        }

        let valid_ops = vec![
            Operation::ExileSourceAttachment {
                relation: SourceAttachmentRelation::EnchantedObject,
            },
            Operation::DestroySourceAttachment {
                relation: SourceAttachmentRelation::EnchantedObject,
                required_card_type: Some(CardType::Creature),
            },
            Operation::TapSourceAttachment {
                relation: SourceAttachmentRelation::EnchantedObject,
                unattach_equipment: true,
            },
            Operation::TapEventObject {
                source: EventObjectRef::DamagedPermanent,
            },
            Operation::ProhibitNextUntapEventObject {
                source: EventObjectRef::DamagedPermanent,
                steps: 1,
            },
            Operation::PhaseOutSource,
            Operation::MoveEventCardToOwnerZone {
                destination: Zone::Library,
                position: Some(LibraryPosition::Bottom),
                require_zone_change_counter: true,
            },
            Operation::ExileDeathArrivals,
            Operation::ExileDiscardedCardForPlay {
                duration: crate::game::artifacts::library::ImpulseDuration::ThisTurn,
            },
            Operation::ExileTopAndChooseForPlay {
                count: 2,
                duration: crate::game::artifacts::library::ImpulseDuration::ThisTurn,
            },
            Operation::ExileTopAndChooseForPlay {
                count: 2,
                duration: crate::game::artifacts::library::ImpulseDuration::UntilEndOfNextTurn,
            },
            Operation::GrantSetDeclarationRestriction {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..ObjectPredicate::default()
                },
                restriction: DeclarationRestriction::CantBlock,
            },
            Operation::DestroyAllWithFollowup {
                batch: DestructionBatch {
                    recipients: RecipientRef::Battlefield {
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            ..ObjectPredicate::default()
                        },
                    },
                    regeneration: crate::game::artifacts::recipient::RegenerationPolicy::Allowed,
                },
                scope: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..ObjectPredicate::default()
                },
                followup: DestroyAllFollowup::CreateTokenPerDestroyed {
                    token: "tok-1".into(),
                    tapped: true,
                },
            },
            Operation::AttachTargetToEntry { target: 2 },
        ];
        for op in &valid_ops {
            assert!(op.requires_v6(), "{op:?} must require v6");
            assert!(op.validate().is_ok(), "{op:?} must validate");
            let json = serde_json::to_value(op).unwrap();
            assert_eq!(serde_json::from_value::<Operation>(json).unwrap(), *op);
        }

        assert_eq!(valid_ops[13].target_slot(), Some(2));
        assert_eq!(
            valid_ops[12].token_definition().map(String::as_str),
            Some("tok-1")
        );

        let invalid_ops = vec![
            Operation::MoveEventCardToOwnerZone {
                destination: Zone::Battlefield,
                position: None,
                require_zone_change_counter: false,
            },
            Operation::MoveEventCardToOwnerZone {
                destination: Zone::Library,
                position: None,
                require_zone_change_counter: false,
            },
            Operation::MoveEventCardToOwnerZone {
                destination: Zone::Graveyard,
                position: Some(LibraryPosition::Bottom),
                require_zone_change_counter: false,
            },
            Operation::DestroyAllWithFollowup {
                batch: DestructionBatch {
                    recipients: RecipientRef::Battlefield {
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            ..ObjectPredicate::default()
                        },
                    },
                    regeneration: crate::game::artifacts::recipient::RegenerationPolicy::Allowed,
                },
                scope: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..ObjectPredicate::default()
                },
                followup: DestroyAllFollowup::GainLifePerDestroyed { multiplier: 0 },
            },
            Operation::DestroyAllWithFollowup {
                batch: DestructionBatch {
                    recipients: RecipientRef::Battlefield {
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            ..ObjectPredicate::default()
                        },
                    },
                    regeneration: crate::game::artifacts::recipient::RegenerationPolicy::Allowed,
                },
                scope: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..ObjectPredicate::default()
                },
                followup: DestroyAllFollowup::CreateTokenPerDestroyed {
                    token: String::new(),
                    tapped: false,
                },
            },
            Operation::DestroyAllWithFollowup {
                batch: DestructionBatch {
                    recipients: RecipientRef::Battlefield {
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            ..ObjectPredicate::default()
                        },
                    },
                    regeneration: crate::game::artifacts::recipient::RegenerationPolicy::Allowed,
                },
                scope: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..ObjectPredicate::default()
                },
                followup: DestroyAllFollowup::AddSourceCountersPerDestroyed {
                    counter: CounterKind::PlusOnePlusOne,
                    amount: 0,
                },
            },
            Operation::DestroyAllWithFollowup {
                batch: DestructionBatch {
                    recipients: RecipientRef::Battlefield {
                        predicate: ObjectPredicate {
                            zones: vec![Zone::Battlefield],
                            ..ObjectPredicate::default()
                        },
                    },
                    regeneration: crate::game::artifacts::recipient::RegenerationPolicy::Allowed,
                },
                scope: ObjectPredicate {
                    zones: vec![Zone::Battlefield],
                    ..ObjectPredicate::default()
                },
                followup: DestroyAllFollowup::DrawPerDestroyed { amount: 0 },
            },
        ];
        for op in &invalid_ops {
            assert!(op.validate().is_err(), "{op:?} must be rejected");
        }
    }

    #[test]
    fn wave4_additive_operations_serde_validate_and_v6_gating() {
        let token = TokenDefinition {
            id: "token:card:1:spell:0".into(),
            parent_card: "card:1".into(),
            parent_ability: "card:1:spell".into(),
            instruction_path: None,
            definition_sha256: String::new(),
            name: "Soldier".into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            subtypes: vec!["soldier".into()],
            colors: vec![ManaColor::White],
            power: Some(1),
            toughness: Some(1),
            keywords: Vec::new(),
            abilities: Vec::new(),
        };

        let valid_ops = vec![
            Operation::CreateEmblem(CreateEmblemSpec {
                emblem_id: "emblem:elspeth:0".into(),
                recipient: RecipientRef::AnnouncedTarget { slot: 0 },
                count: 1,
            }),
            Operation::DamageWithDeathExile {
                amount: AmountExpr::Fixed(3),
                target: 1,
                scope: DeathExileScope::TargetCreatureOrPlaneswalkerIncarnation,
            },
            Operation::CreaturePowerDamageBy {
                source: PowerDamageParticipantRef::Target { slot: 0 },
                recipient: PowerDamageParticipantRef::Target { slot: 2 },
                mode: CreatureDamageMode::Fight,
            },
            Operation::CreaturePowerDamageBy {
                source: PowerDamageParticipantRef::Source,
                recipient: PowerDamageParticipantRef::EachOtherCreature,
                mode: CreatureDamageMode::OneSided,
            },
            Operation::Station,
            Operation::Incubate {
                amount: AmountExpr::Fixed(3),
                repetitions: 2,
            },
            Operation::CreateTokenThenCounters {
                token: token.clone(),
                amount: AmountExpr::Fixed(2),
            },
            Operation::ChooseDamageSource {
                prompt: "Choose a source of damage.".into(),
                source_predicate: ChooseDamageSourcePredicate::Object {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        ..ObjectPredicate::default()
                    },
                },
                outcome: ChooseDamageSourceOutcome::Shield {
                    subject: DamagePreventionSubject::Target { slot: 0 },
                    mode: DamagePreventionMode::Amount {
                        amount: AmountExpr::Fixed(4),
                    },
                    duration: Some(Duration::UntilEndOfTurn),
                },
            },
            Operation::ChooseDamageSource {
                prompt: "Choose a source to redirect.".into(),
                source_predicate: ChooseDamageSourcePredicate::SourceEntryDesignation {
                    designation: "chosen_source".into(),
                },
                outcome: ChooseDamageSourceOutcome::Redirection {
                    subject: DamagePreventionSubject::Target { slot: 1 },
                    destination: DamagePreventionSubject::Target { slot: 3 },
                    duration: Some(Duration::UntilEndOfTurn),
                    chosen_source_redirection_version: Some(1),
                },
            },
        ];

        for op in &valid_ops {
            assert!(op.requires_v6(), "{op:?} must require v6");
            assert!(op.validate().is_ok(), "{op:?} must validate");
            let json = serde_json::to_value(op).unwrap();
            assert_eq!(serde_json::from_value::<Operation>(json).unwrap(), *op);
        }

        // Participant mirror roundtrip preserves all variants.
        for participant in [
            PowerDamageParticipant::Target(4),
            PowerDamageParticipant::Source,
            PowerDamageParticipant::EachCreature,
            PowerDamageParticipant::EachOtherCreature,
        ] {
            let wire = PowerDamageParticipantRef::from(participant);
            assert_eq!(PowerDamageParticipant::from(wire), participant);
        }

        // target_slot / target_slots / token_definition / uses_damage_source checks.
        assert_eq!(valid_ops[0].target_slots(), vec![0]);
        assert_eq!(valid_ops[1].target_slots(), vec![1]);
        assert!(valid_ops[1].uses_damage_source());
        assert_eq!(valid_ops[2].target_slots(), vec![0, 2]);
        assert_eq!(valid_ops[3].target_slots(), Vec::<usize>::new());
        assert_eq!(
            valid_ops[6].token_definition().map(String::as_str),
            Some("token:card:1:spell:0")
        );
        assert_eq!(valid_ops[7].target_slots(), vec![0]);
        assert_eq!(valid_ops[8].target_slots(), vec![1, 3]);

        let invalid_ops = vec![
            Operation::CreateEmblem(CreateEmblemSpec {
                emblem_id: "emblem:elspeth:0".into(),
                recipient: RecipientRef::Controller,
                count: 0,
            }),
            Operation::DamageWithDeathExile {
                amount: AmountExpr::Fixed(0),
                target: 0,
                scope: DeathExileScope::TargetIncarnation,
            },
            Operation::Incubate {
                amount: AmountExpr::Fixed(0),
                repetitions: 1,
            },
            Operation::Incubate {
                amount: AmountExpr::Fixed(1),
                repetitions: 0,
            },
            Operation::CreateTokenThenCounters {
                token: TokenDefinition {
                    name: "   ".into(),
                    ..token.clone()
                },
                amount: AmountExpr::Fixed(1),
            },
            Operation::CreateTokenThenCounters {
                token,
                amount: AmountExpr::Fixed(0),
            },
            Operation::ChooseDamageSource {
                prompt: "   ".into(),
                source_predicate: ChooseDamageSourcePredicate::Object {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        ..ObjectPredicate::default()
                    },
                },
                outcome: ChooseDamageSourceOutcome::Shield {
                    subject: DamagePreventionSubject::Controller,
                    mode: DamagePreventionMode::All,
                    duration: None,
                },
            },
            Operation::ChooseDamageSource {
                prompt: "Choose a source.".into(),
                source_predicate: ChooseDamageSourcePredicate::SourceEntryDesignation {
                    designation: String::new(),
                },
                outcome: ChooseDamageSourceOutcome::Shield {
                    subject: DamagePreventionSubject::Controller,
                    mode: DamagePreventionMode::All,
                    duration: None,
                },
            },
            Operation::ChooseDamageSource {
                prompt: "Choose a source.".into(),
                source_predicate: ChooseDamageSourcePredicate::Object {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        ..ObjectPredicate::default()
                    },
                },
                outcome: ChooseDamageSourceOutcome::Shield {
                    subject: DamagePreventionSubject::Any,
                    mode: DamagePreventionMode::Amount {
                        amount: AmountExpr::Fixed(2),
                    },
                    duration: None,
                },
            },
            Operation::ChooseDamageSource {
                prompt: "Choose a source.".into(),
                source_predicate: ChooseDamageSourcePredicate::Object {
                    predicate: ObjectPredicate::default(),
                },
                outcome: ChooseDamageSourceOutcome::Redirection {
                    subject: DamagePreventionSubject::Controller,
                    destination: DamagePreventionSubject::Any,
                    duration: None,
                    chosen_source_redirection_version: Some(1),
                },
            },
            Operation::ChooseDamageSource {
                prompt: "Choose a source.".into(),
                source_predicate: ChooseDamageSourcePredicate::Object {
                    predicate: ObjectPredicate::default(),
                },
                outcome: ChooseDamageSourceOutcome::Redirection {
                    subject: DamagePreventionSubject::Controller,
                    destination: DamagePreventionSubject::Source,
                    duration: None,
                    chosen_source_redirection_version: Some(3),
                },
            },
        ];
        for op in &invalid_ops {
            assert!(op.validate().is_err(), "{op:?} must be rejected");
        }

        // deny_unknown_fields enforced across new struct-variant wire shapes.
        // Note: serde ignores unknown fields on unit variants (such as `station`)
        // under `#[serde(tag = "op", deny_unknown_fields)]`.
        assert!(
            serde_json::from_str::<Operation>(
                r#"{"op":"create_emblem","emblem_id":"e1","recipient":"controller","count":1,"extra":true}"#
            )
            .is_err()
        );
        assert!(
            serde_json::from_str::<Operation>(
                r#"{"op":"damage_with_death_exile","amount":2,"target":0,"scope":"target_incarnation","extra":true}"#
            )
            .is_err()
        );
        assert!(
            serde_json::from_str::<Operation>(
                r#"{"op":"incubate","amount":{"fixed":2},"repetitions":1,"extra":true}"#
            )
            .is_err()
        );
    }

    #[test]
    fn wave5a_additive_operations_serde_validate_and_v6_gating() {
        let valid_ops = vec![
            Operation::RemoveCounters {
                target: None,
                kind: CounterKind::Depletion,
                count: 1,
            },
            Operation::RemoveCounters {
                target: Some(2),
                kind: CounterKind::Lore,
                count: 3,
            },
            Operation::DoubleCountersOnTargets {
                targets: vec![0, 1],
                kind: None,
                announced_target_count: false,
            },
            Operation::DoubleCountersOnTargets {
                targets: Vec::new(),
                kind: Some(CounterKind::PlusOnePlusOne),
                announced_target_count: true,
            },
            Operation::MoveCounters {
                from: None,
                to: Some(0),
                kind: Some(CounterKind::PlusOnePlusOne),
                count: Some(1),
                optional: false,
            },
            Operation::MoveCounters {
                from: Some(1),
                to: Some(2),
                kind: None,
                count: None,
                optional: true,
            },
            Operation::DestroyEventObject {
                ref_kind: EventObjectRef::PermanentObject,
                regeneration: RegenerationPolicy::Allowed,
            },
            Operation::DestroyEventObject {
                ref_kind: EventObjectRef::DamageDealerPermanent,
                regeneration: RegenerationPolicy::Prohibited,
            },
            Operation::CopyUntilEndOfTurn {
                scope: TemporaryCopyScope::SourceFromTarget {
                    model: 0,
                    copy_exception: None,
                },
                duration: Duration::UntilEndOfTurn,
            },
            Operation::CopyUntilEndOfTurn {
                scope: TemporaryCopyScope::TargetFromTarget {
                    receiver: 0,
                    model: 1,
                },
                duration: Duration::UntilEndOfGame,
            },
            Operation::CopyUntilEndOfTurn {
                scope: TemporaryCopyScope::AllOtherCreaturesNonlegendary { model: 2 },
                duration: Duration::UntilEndOfTurn,
            },
            Operation::ReflexiveTrigger {
                controller: RecipientRef::TargetController { slot: 1 },
                target_schema_present: true,
                targets: vec![TargetRequirement::AnyTarget],
                target_groups: Vec::new(),
                body: vec![Operation::Damage {
                    amount: 2,
                    target: 0,
                }],
                paid_x_binding: true,
                mechanic_ids: vec!["cr-115-targets".into()],
            },
            Operation::ChooseDamageSource {
                prompt: "Choose a source of damage.".into(),
                source_predicate: ChooseDamageSourcePredicate::Object {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        ..ObjectPredicate::default()
                    },
                },
                outcome: ChooseDamageSourceOutcome::Shield {
                    subject: DamagePreventionSubject::Any,
                    mode: DamagePreventionMode::NextInstance,
                    duration: Some(Duration::UntilEndOfTurn),
                },
            },
            Operation::CreateDamagePreventionShield {
                subject: DamagePreventionSubject::Controller,
                mode: DamagePreventionMode::NextInstance,
                damage_kind: DamagePreventionKind::Combat,
                application_group: None,
                scope: None,
                aftermath: None,
            },
        ];

        for op in &valid_ops {
            assert!(op.requires_v6(), "{op:?} must require v6");
            assert!(op.validate().is_ok(), "{op:?} must validate");
            let json = serde_json::to_value(op).unwrap();
            assert_eq!(serde_json::from_value::<Operation>(json).unwrap(), *op);
        }

        // target_slot / target_slots / target_controller_slot / uses_damage_source checks.
        assert_eq!(valid_ops[0].target_slot(), None);
        assert_eq!(valid_ops[1].target_slots(), vec![2]);
        assert_eq!(valid_ops[2].target_slots(), vec![0, 1]);
        assert_eq!(valid_ops[3].target_slots(), Vec::<usize>::new());
        assert_eq!(valid_ops[4].target_slots(), vec![0]);
        assert_eq!(valid_ops[5].target_slots(), vec![1, 2]);
        assert_eq!(valid_ops[6].target_slots(), Vec::<usize>::new());
        assert_eq!(valid_ops[8].target_slots(), vec![0]);
        assert_eq!(valid_ops[9].target_slots(), vec![0, 1]);
        assert_eq!(valid_ops[10].target_slots(), vec![2]);
        assert_eq!(valid_ops[11].target_slot(), Some(1));
        assert_eq!(valid_ops[11].target_controller_slot(), Some(1));
        assert!(valid_ops[11].uses_damage_source());
        assert!(!valid_ops[0].uses_damage_source());

        let invalid_ops = vec![
            Operation::RemoveCounters {
                target: None,
                kind: CounterKind::Charge,
                count: 0,
            },
            Operation::DoubleCountersOnTargets {
                targets: Vec::new(),
                kind: None,
                announced_target_count: false,
            },
            Operation::DoubleCountersOnTargets {
                targets: vec![0, 0],
                kind: None,
                announced_target_count: false,
            },
            Operation::MoveCounters {
                from: None,
                to: None,
                kind: None,
                count: None,
                optional: false,
            },
            Operation::MoveCounters {
                from: Some(1),
                to: Some(1),
                kind: None,
                count: None,
                optional: false,
            },
            Operation::MoveCounters {
                from: None,
                to: Some(0),
                kind: Some(CounterKind::PlusOnePlusOne),
                count: Some(0),
                optional: false,
            },
            Operation::CopyUntilEndOfTurn {
                scope: TemporaryCopyScope::SourceFromTarget {
                    model: 0,
                    copy_exception: Some(TokenCopyException {
                        name: Some("   ".into()),
                        ..TokenCopyException::default()
                    }),
                },
                duration: Duration::UntilEndOfTurn,
            },
            Operation::ReflexiveTrigger {
                controller: RecipientRef::Battlefield {
                    predicate: ObjectPredicate {
                        zones: vec![Zone::Battlefield],
                        ..ObjectPredicate::default()
                    },
                },
                target_schema_present: false,
                targets: Vec::new(),
                target_groups: Vec::new(),
                body: vec![Operation::Draw { amount: 1 }],
                paid_x_binding: false,
                mechanic_ids: Vec::new(),
            },
            Operation::ReflexiveTrigger {
                controller: RecipientRef::Controller,
                target_schema_present: false,
                targets: Vec::new(),
                target_groups: Vec::new(),
                body: Vec::new(),
                paid_x_binding: false,
                mechanic_ids: Vec::new(),
            },
            Operation::ReflexiveTrigger {
                controller: RecipientRef::Controller,
                target_schema_present: false,
                targets: Vec::new(),
                target_groups: Vec::new(),
                body: vec![Operation::Draw { amount: 0 }],
                paid_x_binding: false,
                mechanic_ids: Vec::new(),
            },
            Operation::ReflexiveTrigger {
                controller: RecipientRef::Controller,
                target_schema_present: false,
                targets: Vec::new(),
                target_groups: Vec::new(),
                body: vec![Operation::Draw { amount: 1 }],
                paid_x_binding: false,
                mechanic_ids: vec!["cr-115".into(), "cr-115".into()],
            },
            Operation::ReflexiveTrigger {
                controller: RecipientRef::Controller,
                target_schema_present: false,
                targets: Vec::new(),
                target_groups: Vec::new(),
                body: vec![Operation::Draw { amount: 1 }],
                paid_x_binding: false,
                mechanic_ids: vec![" cr-115".into()],
            },
            Operation::ReflexiveTrigger {
                controller: RecipientRef::Controller,
                target_schema_present: false,
                targets: vec![TargetRequirement::Player],
                target_groups: Vec::new(),
                body: vec![Operation::Draw { amount: 1 }],
                paid_x_binding: false,
                mechanic_ids: Vec::new(),
            },
            Operation::ReflexiveTrigger {
                controller: RecipientRef::Controller,
                target_schema_present: true,
                targets: vec![TargetRequirement::Player],
                target_groups: vec![TargetGroup::new(
                    super::super::action_targets::TargetGroupId(0),
                    TargetRequirement::Creature,
                    super::super::action_targets::TargetCount::UpTo(2),
                )],
                body: vec![Operation::Draw { amount: 1 }],
                paid_x_binding: false,
                mechanic_ids: Vec::new(),
            },
            Operation::ReflexiveTrigger {
                controller: RecipientRef::Controller,
                target_schema_present: true,
                targets: Vec::new(),
                target_groups: vec![TargetGroup::new(
                    super::super::action_targets::TargetGroupId(1),
                    TargetRequirement::Creature,
                    super::super::action_targets::TargetCount::UpTo(2),
                )],
                body: vec![Operation::Draw { amount: 1 }],
                paid_x_binding: false,
                mechanic_ids: Vec::new(),
            },
        ];
        for op in &invalid_ops {
            assert!(op.validate().is_err(), "{op:?} must be rejected");
        }

        // deny_unknown_fields enforced across new wire shapes.
        assert!(
            serde_json::from_str::<Operation>(
                r#"{"op":"remove_counters","kind":"charge","count":1,"extra":true}"#
            )
            .is_err()
        );
        assert!(
            serde_json::from_str::<Operation>(
                r#"{"op":"destroy_event_object","ref_kind":"permanent_object","regeneration":"allowed","extra":true}"#
            )
            .is_err()
        );
        assert!(
            serde_json::from_str::<Operation>(
                r#"{"op":"copy_until_end_of_turn","scope":{"kind":"all_other_creatures","model":0,"extra":1},"duration":"until_end_of_turn"}"#
            )
            .is_err()
        );
        assert!(
            serde_json::from_str::<Operation>(
                r#"{"op":"reflexive_trigger","controller":"controller","body":[{"op":"draw","amount":1}],"extra":true}"#
            )
            .is_err()
        );
    }

    #[test]
    fn wave5d_named_counter_kinds_roundtrip_name_for_name_and_v6() {
        let cases = [
            (CounterKind::Divinity, "divinity"),
            (CounterKind::PlusTwoPlusTwo, "+2/+2"),
            (CounterKind::Corpse, "corpse"),
            (CounterKind::PlusOnePlusZero, "+1/+0"),
            (CounterKind::Fire, "fire"),
            (CounterKind::Strife, "strife"),
            (CounterKind::Feather, "feather"),
            (CounterKind::Ki, "ki"),
            (CounterKind::Book, "book"),
            (CounterKind::PlusZeroPlusOne, "+0/+1"),
            (CounterKind::MinusZeroMinusOne, "-0/-1"),
            (CounterKind::Hoofprint, "hoofprint"),
            (CounterKind::Suspect, "suspect"),
            (CounterKind::Unity, "unity"),
            (CounterKind::Petal, "petal"),
            (CounterKind::Burden, "burden"),
            (CounterKind::Rev, "rev"),
            (CounterKind::Acorn, "acorn"),
            (CounterKind::Incubation, "incubation"),
            (CounterKind::Vitality, "vitality"),
            (CounterKind::Foreshadow, "foreshadow"),
            (CounterKind::Carrion, "carrion"),
            (CounterKind::Stash, "stash"),
            (CounterKind::Blessing, "blessing"),
            (CounterKind::Crystal, "crystal"),
            (CounterKind::Pressure, "pressure"),
            (CounterKind::Gold, "gold"),
            (CounterKind::Devotion, "devotion"),
            (CounterKind::Fuse, "fuse"),
            (CounterKind::Palliation, "palliation"),
            (CounterKind::Gem, "gem"),
            (CounterKind::Feeding, "feeding"),
            (CounterKind::Scream, "scream"),
            (CounterKind::Study, "study"),
            (CounterKind::Enlightened, "enlightened"),
            (CounterKind::MinusTwoMinusTwo, "-2/-2"),
            (CounterKind::Supply, "supply"),
            (CounterKind::Story, "story"),
            (CounterKind::Blight, "blight"),
            (CounterKind::Point, "point"),
            (CounterKind::Revival, "revival"),
            (CounterKind::Loot, "loot"),
            (CounterKind::Fellowship, "fellowship"),
            (CounterKind::Plague, "plague"),
            (CounterKind::Tower, "tower"),
            (CounterKind::Soot, "soot"),
            (CounterKind::Landmark, "landmark"),
            (CounterKind::Descent, "descent"),
            (CounterKind::Ribbon, "ribbon"),
            (CounterKind::Night, "night"),
            (CounterKind::Invitation, "invitation"),
            (CounterKind::PlusOnePlusTwo, "+1/+2"),
            (CounterKind::Chorus, "chorus"),
            (CounterKind::Muster, "muster"),
            (CounterKind::Shadow, "shadow"),
            (CounterKind::Knowledge, "knowledge"),
            (CounterKind::Rally, "rally"),
            (CounterKind::Exalted, "exalted"),
            (CounterKind::Hone, "hone"),
            (CounterKind::MinusZeroMinusTwo, "-0/-2"),
        ];
        assert_eq!(cases.len(), 60);
        for (kind, name) in cases {
            assert_eq!(kind.name(), name);
            assert_eq!(CounterKind::for_name(name), Some(kind));
            assert!(crate::game::artifacts::quantity::counter_requires_v6(kind));
            let json = serde_json::to_value(kind).unwrap();
            assert_eq!(serde_json::from_value::<CounterKind>(json).unwrap(), kind);
        }
    }

    #[test]
    fn wave5d_win_game_and_set_life_total_serde_v6_targets_and_validation() {
        let win = Operation::WinGame {
            recipient: RecipientRef::Controller,
        };
        assert!(win.requires_v6());
        assert!(win.validate().is_ok());
        assert_eq!(win.target_slot(), None);
        assert!(win.target_slots().is_empty());
        assert_eq!(win.target_controller_slot(), None);
        let win_json = serde_json::to_value(&win).unwrap();
        assert_eq!(serde_json::from_value::<Operation>(win_json).unwrap(), win);

        let win_target = Operation::WinGame {
            recipient: RecipientRef::AnnouncedTarget { slot: 0 },
        };
        assert!(win_target.validate().is_ok());
        assert_eq!(win_target.target_slot(), Some(0));
        assert_eq!(win_target.target_slots(), vec![0]);

        let win_ctrl = Operation::WinGame {
            recipient: RecipientRef::TargetController { slot: 1 },
        };
        assert!(win_ctrl.validate().is_ok());
        assert_eq!(win_ctrl.target_controller_slot(), Some(1));

        let values = [
            SetLifeTotalValue::Fixed(20),
            SetLifeTotalValue::Fixed(0),
            SetLifeTotalValue::TwiceCurrent,
            SetLifeTotalValue::LowestActiveLife,
            SetLifeTotalValue::HighestActiveLife,
            SetLifeTotalValue::StartingLife,
            SetLifeTotalValue::StartingLifeHalfRoundedUp,
            SetLifeTotalValue::ControlledCreaturesCount,
            SetLifeTotalValue::ControlledPermanentsCount,
            SetLifeTotalValue::LibraryCount,
            SetLifeTotalValue::ControlledCreatureMaxToughness,
            SetLifeTotalValue::SourceChargeCounters,
        ];
        for value in values {
            let op = Operation::SetLifeTotal {
                recipient: RecipientRef::Controller,
                value,
            };
            assert!(op.requires_v6());
            assert!(op.validate().is_ok(), "expected valid op: {op:?}");
            let json = serde_json::to_value(&op).unwrap();
            assert_eq!(serde_json::from_value::<Operation>(json).unwrap(), op);
        }

        let set_target = Operation::SetLifeTotal {
            recipient: RecipientRef::AnnouncedTarget { slot: 2 },
            value: SetLifeTotalValue::Fixed(10),
        };
        assert_eq!(set_target.target_slot(), Some(2));
        assert_eq!(set_target.target_slots(), vec![2]);

        let set_ctrl = Operation::SetLifeTotal {
            recipient: RecipientRef::TargetController { slot: 0 },
            value: SetLifeTotalValue::TwiceCurrent,
        };
        assert_eq!(set_ctrl.target_controller_slot(), Some(0));

        assert!(
            Operation::WinGame {
                recipient: RecipientRef::Battlefield {
                    predicate: ObjectPredicate::default(),
                },
            }
            .validate()
            .is_err()
        );
        assert!(
            Operation::SetLifeTotal {
                recipient: RecipientRef::Battlefield {
                    predicate: ObjectPredicate::default(),
                },
                value: SetLifeTotalValue::Fixed(1),
            }
            .validate()
            .is_err()
        );
        assert!(
            serde_json::from_str::<Operation>(
                r#"{"op":"win_game","recipient":"controller","extra":true}"#
            )
            .is_err()
        );
        assert!(
            serde_json::from_str::<Operation>(
                r#"{"op":"set_life_total","recipient":"controller","value":{"fixed":10},"extra":true}"#
            )
            .is_err()
        );
    }

    #[test]
    fn return_context_card_lki_to_owner_hand_serde_v6_and_validation() {
        let default_op = Operation::ReturnContextCardLkiToOwnerHand {
            require_graveyard: false,
            expected_zone_change_counter: false,
        };
        assert!(default_op.requires_v6());
        assert!(default_op.validate().is_ok());
        assert_eq!(default_op.target_slot(), None);
        assert!(default_op.target_slots().is_empty());
        assert_eq!(default_op.target_controller_slot(), None);
        assert!(!default_op.uses_damage_source());
        let default_json = serde_json::to_value(&default_op).unwrap();
        assert_eq!(default_json["op"], "return_context_card_lki_to_owner_hand");
        assert!(default_json.get("require_graveyard").is_none());
        assert!(default_json.get("expected_zone_change_counter").is_none());
        assert_eq!(
            serde_json::from_value::<Operation>(default_json).unwrap(),
            default_op
        );

        let strict_op = Operation::ReturnContextCardLkiToOwnerHand {
            require_graveyard: true,
            expected_zone_change_counter: true,
        };
        assert!(strict_op.requires_v6());
        assert!(strict_op.validate().is_ok());
        let strict_json = serde_json::to_value(&strict_op).unwrap();
        assert_eq!(strict_json["op"], "return_context_card_lki_to_owner_hand");
        assert_eq!(strict_json["require_graveyard"], true);
        assert_eq!(strict_json["expected_zone_change_counter"], true);
        assert_eq!(
            serde_json::from_value::<Operation>(strict_json).unwrap(),
            strict_op
        );

        assert!(
            serde_json::from_str::<Operation>(
                r#"{"op":"return_context_card_lki_to_owner_hand","extra":true}"#
            )
            .is_err()
        );
    }

    #[test]
    fn equipped_color_counter_round_trips_and_rejects_non_equipment() {
        let op = Operation::AddCountersToAttached {
            target: SourceAttachmentRelation::EquippedObject,
            kind: CounterKind::PlusOnePlusOne,
            amount: 1,
            required_color: Some(ManaColor::Red),
        };
        assert!(op.validate().is_ok());
        let json = serde_json::to_value(&op).unwrap();
        assert_eq!(serde_json::from_value::<Operation>(json).unwrap(), op);
        for (relation, color) in [
            (SourceAttachmentRelation::EnchantedObject, ManaColor::Red),
            (SourceAttachmentRelation::EquippedObject, ManaColor::Colorless),
        ] {
            assert!(Operation::AddCountersToAttached {
                target: relation,
                kind: CounterKind::PlusOnePlusOne,
                amount: 1,
                required_color: Some(color),
            }.validate().is_err());
        }
    }

    #[test]
    fn wave6_attachment_and_announced_target_counters_serde_v6_and_validation() {
        let add_attached = Operation::AddCountersToAttached {
            target: SourceAttachmentRelation::EnchantedObject,
            kind: CounterKind::PlusOnePlusOne,
            amount: 2,
            required_color: None,
        };
        let attach_src_to_entry = Operation::AttachSourceToEntry;
        let attach_entry_to_target = Operation::AttachEntryToTarget { target: 1 };
        let announced_targets = Operation::AddCountersToTargets {
            targets: Vec::new(),
            kind: CounterKind::MinusOneMinusOne,
            count: MultiTargetCounterAmount::Fixed(1),
            up_to: None,
            support_source_context: None,
            announced_target_count: true,
        };

        for op in [
            &add_attached,
            &attach_src_to_entry,
            &attach_entry_to_target,
            &announced_targets,
        ] {
            assert!(op.requires_v6(), "{op:?} must require v6");
            assert!(op.validate().is_ok(), "{op:?} must validate");
            let json = serde_json::to_value(op).unwrap();
            assert_eq!(serde_json::from_value::<Operation>(json).unwrap(), *op);
        }

        assert_eq!(add_attached.target_slot(), None);
        assert!(add_attached.target_slots().is_empty());
        assert_eq!(attach_src_to_entry.target_slot(), None);
        assert!(attach_src_to_entry.target_slots().is_empty());
        assert!(attach_src_to_entry.is_attachment_op());
        assert_eq!(attach_entry_to_target.target_slot(), Some(1));
        assert_eq!(attach_entry_to_target.target_slots(), vec![1]);
        assert!(attach_entry_to_target.is_attachment_op());
        assert_eq!(announced_targets.target_slot(), None);
        assert!(announced_targets.target_slots().is_empty());

        let invalid_attached = Operation::AddCountersToAttached {
            target: SourceAttachmentRelation::EquippedObject,
            kind: CounterKind::PlusOnePlusOne,
            amount: 0,
            required_color: None,
        };
        assert!(invalid_attached.validate().is_err());

        let legacy_json = serde_json::json!({
            "op": "add_counters_to_targets",
            "targets": [0],
            "kind": "plus_one_plus_one",
            "count": {"fixed": 1}
        });
        let legacy_op = serde_json::from_value::<Operation>(legacy_json).unwrap();
        assert!(legacy_op.validate().is_ok());
        assert!(
            serde_json::to_value(&legacy_op)
                .unwrap()
                .get("announced_target_count")
                .is_none()
        );
    }

    #[test]
    fn wave6_switch_power_toughness_and_require_blocking_serde_v6_and_validation() {
        let switch_source = Operation::SwitchPowerToughness {
            target: None,
            predicate: None,
        };
        let switch_target = Operation::SwitchPowerToughness {
            target: Some(1),
            predicate: None,
        };
        let battlefield_creatures = ObjectPredicate {
            zones: vec![Zone::Battlefield],
            ..ObjectPredicate::default()
        };
        let switch_pred = Operation::SwitchPowerToughness {
            target: None,
            predicate: Some(battlefield_creatures.clone()),
        };
        let provoke_default = Operation::RequireBlockingThisCombat {
            blocker: 0,
            untap_blocker: false,
        };
        let provoke_untap = Operation::RequireBlockingThisCombat {
            blocker: 2,
            untap_blocker: true,
        };

        for op in [
            &switch_source,
            &switch_target,
            &switch_pred,
            &provoke_default,
            &provoke_untap,
        ] {
            assert!(op.requires_v6(), "{op:?} must require v6");
            assert!(op.validate().is_ok(), "{op:?} must validate");
            let json = serde_json::to_value(op).unwrap();
            assert_eq!(serde_json::from_value::<Operation>(json).unwrap(), *op);
        }

        assert_eq!(switch_source.target_slot(), None);
        assert!(switch_source.target_slots().is_empty());
        assert_eq!(switch_target.target_slot(), Some(1));
        assert_eq!(switch_target.target_slots(), vec![1]);
        assert_eq!(switch_pred.target_slot(), None);
        assert!(switch_pred.target_slots().is_empty());
        assert_eq!(provoke_default.target_slot(), Some(0));
        assert_eq!(provoke_default.target_slots(), vec![0]);
        assert_eq!(provoke_untap.target_slot(), Some(2));
        assert_eq!(provoke_untap.target_slots(), vec![2]);

        let switch_source_json = serde_json::to_value(&switch_source).unwrap();
        assert!(switch_source_json.get("target").is_none());
        assert!(switch_source_json.get("predicate").is_none());
        assert_eq!(
            serde_json::from_str::<Operation>(r#"{"op":"switch_power_toughness"}"#).unwrap(),
            switch_source
        );

        let provoke_default_json = serde_json::to_value(&provoke_default).unwrap();
        assert!(provoke_default_json.get("untap_blocker").is_none());
        assert_eq!(
            serde_json::from_str::<Operation>(
                r#"{"op":"require_blocking_this_combat","blocker":0}"#
            )
            .unwrap(),
            provoke_default
        );

        let both_set = Operation::SwitchPowerToughness {
            target: Some(0),
            predicate: Some(battlefield_creatures),
        };
        assert!(both_set.validate().is_err());

        let non_battlefield = Operation::SwitchPowerToughness {
            target: None,
            predicate: Some(ObjectPredicate {
                zones: vec![Zone::Graveyard],
                ..ObjectPredicate::default()
            }),
        };
        assert!(non_battlefield.validate().is_err());

        assert!(
            serde_json::from_str::<Operation>(
                r#"{"op":"require_blocking_this_combat","blocker":0,"extra":true}"#
            )
            .is_err()
        );
    }

    #[test]
    fn choose_graveyard_card_to_zone_serde_and_validation() {
        let lively = Operation::ChooseGraveyardCardToZone {
            spec: Box::new(ChooseGraveyardReturnSpec {
                actor: GraveyardReturnActor::Controller,
                destination: GraveyardReturnDestination::Battlefield,
                types_any: vec![CardType::Creature],
                types_all: Vec::new(),
                alternate_subtype: None,
                excluded_creature_subtype: None,
                mana_value_max: None,
                total_mana_value_max: Some(4),
                max_count: Some(2),
                tapped: false,
                optional: true,
                greatest_power_only: false,
                different_names: false,
                draw_if_none_returned: false,
            }),
        };
        assert!(lively.requires_v6());
        assert!(lively.validate().is_ok());
        assert_eq!(lively.target_slot(), None);
        let json = serde_json::to_value(&lively).unwrap();
        let decoded: Operation = serde_json::from_value(json).unwrap();
        assert_eq!(decoded, lively);

        let bound = Operation::ChooseGraveyardCardToZone {
            spec: Box::new(ChooseGraveyardReturnSpec {
                actor: GraveyardReturnActor::BoundTarget { slot: 0 },
                destination: GraveyardReturnDestination::Hand,
                types_any: vec![CardType::Creature],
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
            }),
        };
        assert!(bound.validate().is_ok());
        assert_eq!(bound.target_slot(), Some(0));
        assert_eq!(bound.target_slots(), vec![0]);

        let tapped_hand = Operation::ChooseGraveyardCardToZone {
            spec: Box::new(ChooseGraveyardReturnSpec {
                actor: GraveyardReturnActor::Controller,
                destination: GraveyardReturnDestination::Hand,
                types_any: vec![CardType::Land],
                types_all: Vec::new(),
                alternate_subtype: None,
                excluded_creature_subtype: None,
                mana_value_max: None,
                total_mana_value_max: None,
                max_count: Some(1),
                tapped: true,
                optional: false,
                greatest_power_only: false,
                different_names: false,
                draw_if_none_returned: false,
            }),
        };
        assert!(tapped_hand.validate().is_err());

        let zero_count = Operation::ChooseGraveyardCardToZone {
            spec: Box::new(ChooseGraveyardReturnSpec {
                actor: GraveyardReturnActor::Controller,
                destination: GraveyardReturnDestination::Hand,
                types_any: vec![],
                types_all: Vec::new(),
                alternate_subtype: None,
                excluded_creature_subtype: None,
                mana_value_max: None,
                total_mana_value_max: None,
                max_count: Some(0),
                tapped: false,
                optional: false,
                greatest_power_only: false,
                different_names: false,
                draw_if_none_returned: false,
            }),
        };
        assert!(zero_count.validate().is_err());

        let single_total_mv = Operation::ChooseGraveyardCardToZone {
            spec: Box::new(ChooseGraveyardReturnSpec {
                actor: GraveyardReturnActor::Controller,
                destination: GraveyardReturnDestination::Battlefield,
                types_any: vec![CardType::Creature],
                types_all: Vec::new(),
                alternate_subtype: None,
                excluded_creature_subtype: None,
                mana_value_max: None,
                total_mana_value_max: Some(4),
                max_count: Some(1),
                tapped: false,
                optional: false,
                greatest_power_only: false,
                different_names: false,
                draw_if_none_returned: false,
            }),
        };
        assert!(single_total_mv.validate().is_err());
    }

    #[test]
    fn wave7c_exchange_life_serde_validation_and_target_slots() {
        let two_targets = Operation::ExchangeLifeTotals {
            first: RecipientRef::AnnouncedTarget { slot: 0 },
            second: RecipientRef::AnnouncedTarget { slot: 1 },
        };
        two_targets.validate().unwrap();
        assert!(two_targets.requires_v6());
        assert_eq!(two_targets.target_slots(), vec![0, 1]);
        let roundtrip: Operation =
            serde_json::from_str(&serde_json::to_string(&two_targets).unwrap()).unwrap();
        assert_eq!(roundtrip, two_targets);

        let ctrl_opp = Operation::ExchangeLifeTotals {
            first: RecipientRef::Controller,
            second: RecipientRef::AnnouncedTarget { slot: 0 },
        };
        ctrl_opp.validate().unwrap();
        assert_eq!(ctrl_opp.target_slots(), vec![0]);

        let tree = Operation::ExchangeLifeAndSourceCharacteristic {
            recipient: RecipientRef::AnnouncedTarget { slot: 0 },
            characteristic: SourceLifeExchangeCharacteristic::Toughness,
        };
        tree.validate().unwrap();
        assert!(tree.requires_v6());
        assert_eq!(tree.target_slots(), vec![0]);
        let tree_rt: Operation =
            serde_json::from_str(&serde_json::to_string(&tree).unwrap()).unwrap();
        assert_eq!(tree_rt, tree);

        let evra = Operation::ExchangeLifeAndSourceCharacteristic {
            recipient: RecipientRef::Controller,
            characteristic: SourceLifeExchangeCharacteristic::Power,
        };
        evra.validate().unwrap();
        assert!(evra.target_slots().is_empty());

        // Reject identical participants and non-single-player recipients.
        assert!(
            Operation::ExchangeLifeTotals {
                first: RecipientRef::Controller,
                second: RecipientRef::Controller,
            }
            .validate()
            .is_err()
        );
        assert!(
            Operation::ExchangeLifeTotals {
                first: RecipientRef::Controller,
                second: RecipientRef::Opponents,
            }
            .validate()
            .is_err()
        );
        assert!(
            Operation::ExchangeLifeAndSourceCharacteristic {
                recipient: RecipientRef::AllPlayers,
                characteristic: SourceLifeExchangeCharacteristic::Toughness,
            }
            .validate()
            .is_err()
        );
        assert!(
            serde_json::from_str::<Operation>(
                r#"{"op":"exchange_life_totals","first":"controller","second":"controller","extra":true}"#
            )
            .is_err()
        );
    }

    #[test]
    fn multiply_stats_validates_target_factor_keywords_and_target_slot() {
        let double_source = Operation::MultiplyStats {
            target: MultiplyStatsTarget::Source,
            stat: MultipliedStat::PowerAndToughness,
            factor: 2,
            keywords: Vec::new(),
        };
        assert!(double_source.validate().is_ok());
        assert!(double_source.requires_v6());
        assert_eq!(double_source.target_slot(), None);

        let triple_target = Operation::MultiplyStats {
            target: MultiplyStatsTarget::Target { slot: 0 },
            stat: MultipliedStat::PowerAndToughness,
            factor: 3,
            keywords: vec![Keyword::Trample],
        };
        assert!(triple_target.validate().is_ok());
        assert_eq!(triple_target.target_slot(), Some(0));

        let equipped = Operation::MultiplyStats {
            target: MultiplyStatsTarget::SourceAttachment {
                relation: SourceAttachmentRelation::EquippedObject,
                required_types: vec![CardType::Creature],
                required_color: None,
            },
            stat: MultipliedStat::Power,
            factor: 2,
            keywords: Vec::new(),
        };
        assert!(equipped.validate().is_ok());
        assert_eq!(equipped.target_slot(), None);

        let event_perm = Operation::MultiplyStats {
            target: MultiplyStatsTarget::EventPermanent,
            stat: MultipliedStat::Power,
            factor: 2,
            keywords: Vec::new(),
        };
        assert!(event_perm.validate().is_ok());
        assert_eq!(event_perm.target_slot(), None);

        let bad_factor = Operation::MultiplyStats {
            target: MultiplyStatsTarget::Source,
            stat: MultipliedStat::Power,
            factor: 1,
            keywords: Vec::new(),
        };
        assert!(bad_factor.validate().is_err());

        let dup_kw = Operation::MultiplyStats {
            target: MultiplyStatsTarget::Target { slot: 0 },
            stat: MultipliedStat::Power,
            factor: 2,
            keywords: vec![Keyword::FirstStrike, Keyword::FirstStrike],
        };
        assert!(dup_kw.validate().is_err());

        let non_bf_pred = Operation::MultiplyStats {
            target: MultiplyStatsTarget::Predicate {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Graveyard],
                    ..ObjectPredicate::default()
                },
                exclude_source: false,
            },
            stat: MultipliedStat::Power,
            factor: 2,
            keywords: Vec::new(),
        };
        assert!(non_bf_pred.validate().is_err());

        let dup_req_type = Operation::MultiplyStats {
            target: MultiplyStatsTarget::SourceAttachment {
                relation: SourceAttachmentRelation::EquippedObject,
                required_types: vec![CardType::Creature, CardType::Creature],
                required_color: None,
            },
            stat: MultipliedStat::Power,
            factor: 2,
            keywords: Vec::new(),
        };
        assert!(dup_req_type.validate().is_err());

        let roundtrip: Operation =
            serde_json::from_str(&serde_json::to_string(&triple_target).unwrap()).unwrap();
        assert_eq!(roundtrip, triple_target);
    }

    #[test]
    fn remove_from_combat_serde_v6_and_targets() {
        let target_only = Operation::RemoveFromCombat {
            subject: RemoveFromCombatSubject::Target { slot: 0 },
            untap_before: false,
            untap_after: false,
        };
        let target_untap = Operation::RemoveFromCombat {
            subject: RemoveFromCombatSubject::Target { slot: 1 },
            untap_before: true,
            untap_after: false,
        };
        let event_untap = Operation::RemoveFromCombat {
            subject: RemoveFromCombatSubject::EventBlockedAttacker,
            untap_before: true,
            untap_after: false,
        };

        for op in [&target_only, &target_untap, &event_untap] {
            assert!(op.requires_v6(), "{op:?} must require v6");
            assert!(op.validate().is_ok(), "{op:?} must validate");
            let json = serde_json::to_value(op).unwrap();
            assert_eq!(serde_json::from_value::<Operation>(json).unwrap(), *op);
        }

        let default_json = serde_json::to_value(&target_only).unwrap();
        assert!(default_json.get("untap_before").is_none());
        assert_eq!(
            serde_json::from_str::<Operation>(
                r#"{"op":"remove_from_combat","subject":{"kind":"target","slot":0}}"#
            )
            .unwrap(),
            target_only
        );

        assert_eq!(target_only.target_slot(), Some(0));
        assert_eq!(target_only.target_slots(), vec![0]);
        assert_eq!(target_untap.target_slot(), Some(1));
        assert_eq!(target_untap.target_slots(), vec![1]);
        assert_eq!(event_untap.target_slot(), None);
        assert!(event_untap.target_slots().is_empty());

        assert!(
            serde_json::from_str::<Operation>(
                r#"{"op":"remove_from_combat","subject":{"kind":"event_blocked_attacker"},"extra":true}"#
            )
            .is_err()
        );
    }
}
