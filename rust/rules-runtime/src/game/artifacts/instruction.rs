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
use super::{CardId, CardType, Keyword, ManaCost, ObjectPredicate};
use crate::game::combat::creature_damage::CreatureDamageMode;
use crate::game::layers::Modifier;
use crate::game::state::ExileLinkLifetime;
use crate::game::wire::{Error, ErrorCode};
use serde::{Deserialize, Serialize};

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
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum PublicZoneSelection {
    BattlefieldCreaturesToHand,
    OpponentsGraveyardsToExile,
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
                destination,
                tapped,
                ..
            } => {
                if *tapped && *destination == LinkedReturnDestination::Hand {
                    return Err(invalid_artifact(
                        "linked exile returned to hand cannot enter tapped",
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
                ..
            } => {
                validate_positive_amount_expr(amount, "token copy amount must be positive")?;
                validate_token_recipient_and_flags(recipient.as_ref(), *attacking)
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
                if then_body.is_empty() {
                    return Err(invalid_artifact(
                        "optional mana payment requires a non-empty then body",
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
            Self::Library { instruction } => instruction.validate(),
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
            Self::SoulbondChoice
            | Self::UntapTarget { .. }
            | Self::UntapSource
            | Self::AdditionalLandPlay
            | Self::AddOneMana
            | Self::MovePublicZoneSet { .. }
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
            | Self::ModifySource { .. } => Ok(()),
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
            | Self::DrawEachPlayer { .. }
            | Self::ModifySelectionDynamic { .. } => true,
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
                    RecipientRef::Controller | RecipientRef::AnnouncedTarget { .. }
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
            Self::Library { instruction } => instruction.requires_v6(),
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
            | Self::CounterStackTarget { target }
            | Self::AttachSource { target }
            | Self::ControlledAttachmentSet { target }
            | Self::CreateTokenCopy { target, .. }
            | Self::ModifyTarget { target, .. } => Some(usize::from(*target)),
            Self::ReanimateTargets { targets, .. } => targets.first().copied().map(usize::from),
            Self::Transform { target, .. } => target.map(usize::from),
            Self::Library {
                instruction: super::library::LibraryInstruction::Explore { target },
            } => target.map(usize::from),
            Self::ChooseCardsApnap { selection } => selection.players.announced_slot(),
            Self::OfferOptionalManaPayment { payer, .. } => payer.announced_slot(),
            Self::CreateToken { recipient, .. } | Self::CreateTokenAmount { recipient, .. } => {
                recipient.as_ref().and_then(RecipientRef::announced_slot)
            }
            Self::DestructionBatch { batch } => batch.recipients.announced_slot(),
            Self::LifeBatch { batch } => match batch.losers {
                RecipientRef::AnnouncedTarget { slot } => Some(usize::from(slot)),
                _ => None,
            },
            Self::GainLifeAmount { recipient, .. }
            | Self::DrawFor { recipient, .. }
            | Self::RevealLibraryTopFor { recipient }
            | Self::ExtraTurn { recipient }
            | Self::SkipNextTurn { recipient } => recipient.announced_slot(),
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
            } => then_body
                .iter()
                .chain(else_body)
                .any(Self::uses_damage_source),
            Self::Sequence { body } => body.iter().any(Self::uses_damage_source),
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
            | Self::CreateTokenAmount { amount, .. }
            | Self::CreateTokenCopy { amount, .. }
            | Self::GainLifeAmount { amount, .. }
            | Self::ModifySelectionDynamic { amount, .. } => (Some(amount), None),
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
            } => Some(usize::from(*slot)),
            _ => None,
        }
    }

    pub fn target_slots(&self) -> Vec<usize> {
        match self {
            Self::ReanimateTargets { targets, .. } => {
                targets.iter().copied().map(usize::from).collect()
            }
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
        };
        assert!(copy.requires_v6());
        assert_eq!(copy.target_slot(), Some(0));
        assert_eq!(copy.target_controller_slot(), Some(0));
        assert!(copy.validate().is_ok());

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
        };
        assert!(linked_return.requires_v6());
        assert!(linked_return.validate().is_ok());
        assert!(Operation::ReturnLinkedExiled {
            lifetime: ExileLinkLifetime::LinkedSourceEffect,
            destination: LinkedReturnDestination::Hand,
            tapped: true,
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

        // Optional mana payment requires a non-zero cost and non-empty then_body.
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
                generic: 0,
                colored: [0; 6],
            },
            then_body: vec![Operation::Draw { amount: 1 }],
            else_body: Vec::new(),
        }
        .validate()
        .is_err());
        assert!(Operation::OfferOptionalManaPayment {
            payer: RecipientRef::Controller,
            price: ManaCost {
                generic: 1,
                colored: [0; 6],
            },
            then_body: Vec::new(),
            else_body: Vec::new(),
        }
        .validate()
        .is_err());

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
}
