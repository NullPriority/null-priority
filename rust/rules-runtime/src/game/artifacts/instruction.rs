//! Closed operands for the one native instruction executor.

use super::allocated_damage::AllocatedDamage;
use super::instruction_path::EffectCondition;
use super::library::LibraryInstruction;
use super::private_selection::HandSelection;
use super::quantity::{AmountExpr, BoundAmountRef};
pub use super::recipient::RecipientRef;
use super::recipient::{
    CompanionGain, DamageBatch, DestructionBatch, LifeBatch, OptionalControlled,
};
use super::{CardId, CardType, Keyword, ObjectPredicate};
use crate::game::combat::creature_damage::CreatureDamageMode;
use crate::game::layers::Modifier;
use serde::{Deserialize, Serialize};

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CounterKind {
    PlusOnePlusOne,
    Page,
    Shield,
    Keyword(CounterKeyword),
}

impl CounterKind {
    pub fn name(self) -> &'static str {
        match self {
            Self::PlusOnePlusOne => "+1/+1",
            Self::Page => "page",
            Self::Shield => "shield",
            Self::Keyword(keyword) => keyword.name(),
        }
    }

    pub fn for_name(name: &str) -> Option<Self> {
        match name {
            "+1/+1" => Some(Self::PlusOnePlusOne),
            "page" => Some(Self::Page),
            "shield" => Some(Self::Shield),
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
    ReanimateSourceTapped,
    TapTarget {
        target: u8,
    },
    Regenerate {
        target: u8,
    },
    GrantDeclarationRestriction {
        target: u8,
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
    },
    CreateTokenAttackThisCombat {
        token: CardId,
    },
    CreateTokenThenAttachSource {
        token: CardId,
    },
    CreateTokenAmount {
        token: CardId,
        amount: AmountExpr,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        recipient: Option<RecipientRef>,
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
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum PublicZoneSelection {
    BattlefieldCreaturesToHand,
    OpponentsGraveyardsToExile,
}

impl Operation {
    pub(crate) fn requires_v6(&self) -> bool {
        match self {
            Self::SoulbondChoice
            | Self::AddCounters {
                kind: CounterKind::Shield | CounterKind::Keyword(_),
                ..
            }
            | Self::AddSourceCounters {
                kind: CounterKind::Shield | CounterKind::Keyword(_),
                ..
            }
            | Self::AllocatedDamage { .. }
            | Self::CounterUnlessPaid { .. }
            | Self::UntapTarget { .. }
            | Self::AdditionalLandPlay
            | Self::AddOneMana
            | Self::MovePublicZoneSet { .. }
            | Self::CreateTokenThenAttachSource { .. } => true,
            Self::SelectFromHand {
                instruction: HandSelection::PutLandTapped,
            } => true,
            Self::Library {
                instruction:
                    LibraryInstruction::Selection {
                        selection: super::private_selection::LibrarySelection::TopToHand { look: 3 },
                    },
            } => true,
            Self::Library {
                instruction:
                    LibraryInstruction::SearchTargetControllerBasic { .. }
                    | LibraryInstruction::RevealLandOrHand,
            } => true,
            Self::OptionalControlled { optional } => {
                matches!(optional.actor, RecipientRef::TargetController { .. })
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
            | Self::ModifyTarget { target, .. } => Some(usize::from(*target)),
            Self::CreateToken { recipient, .. } | Self::CreateTokenAmount { recipient, .. } => {
                recipient.as_ref().and_then(RecipientRef::announced_slot)
            }
            Self::DestructionBatch { batch } => batch.recipients.announced_slot(),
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
            | Self::CreateTokenThenAttachSource { token } => Some(token),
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
            | Self::GainLifeAmount { amount, .. } => (Some(amount), None),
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
            } => Some(usize::from(*slot)),
            _ => None,
        }
    }
}

fn requires_v4_recipient(recipient: &RecipientRef) -> bool {
    matches!(recipient, RecipientRef::Battlefield { predicate } if predicate.requires_v4())
}
