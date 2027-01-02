//! Ingress proof that every stock-checked source ability has an admitted representation.

mod token_abilities;
pub mod entry_payments;
pub mod cast_payments;
mod station;
mod miracle;
pub mod static_sources;
pub use miracle::members as miracle_source_members;

use self::token_abilities::{accepts_exact_creature_target, attack_life_token_creator, exact_attack_gain_life_child, exact_opponent_graveyard_choice, exact_sacrifice_mana_child, exact_self_death_damage_child, room_token_creator_on_own_face};
use self::entry_payments::{has_bargained_role_entry, has_kicked_destruction_entry, verifies_paid_entry_copy};
use self::station::is_station_activation;
pub use self::station::station_keyword_members;

use crate::operation::OperationValidateExt;
use crate::token::TokenValidateExt;
use np_program_mechanics::artifacts::cast_watch::SagaCastRiderExt;
use np_program_mechanics::artifacts::derivative_address::DerivativeFace;
use crate::validation::canonical_hex;
use np_program_mechanics::artifacts::{
    AbilityDefinition, ArtifactError, CapabilityProfile, CardDefinition, CardType, Keyword,
    fingerprint,
};
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::collections::{BTreeMap, BTreeSet};

#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SourceSlotReceipt {
    schema_version: u16,
    stock_preflight_schema_version: u16,
    profile: CapabilityProfile,
    cards: Vec<CardSlots>,
    receipt_sha256: String,
}

#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct CardSlots {
    oracle_id: String,
    card_program_fingerprint: String,
    stock_preflight_program_fingerprint: String,
    implicit_permanent_spell: bool,
    slots: Vec<SourceSlot>,
}

#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct SourceSlot {
    pub key: String,
    pub face_id: String,
    pub source_line: Option<u32>,
    pub representation: SlotRepresentation,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum KeywordCastPrice {
    Replicate,
    Offspring,
    Squad,
}

#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum SlotRepresentation {
    /// Physical face price proof independent of its executable source slots.
    PrintedSpecialMana {
        spell: String,
        ordinary: np_program_mechanics::artifacts::ManaCost,
        x_units: u16,
        extended: np_program_mechanics::artifacts::cost::ExtendedManaCost,
        spell_wire_sha256: String,
    },
    /// One authored cast-X entry rule and its unprinted front spell shell.
    PrintedXEntry {
        printed_mana: np_program_mechanics::artifacts::ManaCost,
        x_units: u16,
        wire_sha256: String,
        spell_wire_sha256: String,
    },
    Ability {
        keywords: Vec<Keyword>,
        equip: bool,
        scry: bool,
        cycling: bool,
        wire_sha256: String,
    },
    PrintedKeywords {
        keywords: Vec<Keyword>,
        equip: bool,
    },
    AuraEnchant,
    /// Printed keyword text enclosed by one executable level band.
    LevelerBandKeywords {
        owner: String,
        band: u8,
        keywords: Vec<Keyword>,
        wire_sha256: String,
    },
    /// Printed keywords that execute only inside one Station threshold.
    StationSymbolKeywords {
        owner: String,
        minimum: u32,
        keywords: Vec<Keyword>,
        wire_sha256: String,
    },
    /// A printed trigger that executes on the sole token created by the parent.
    TokenGrantedTrigger {
        parent: String,
        token: String,
        amount: i32,
        wire_sha256: String,
    },
    DerivativeAbility {
        parent: String,
        token: String,
        child: DerivativeAbilityKind,
        wire_sha256: String,
    },
    SpellGrantedTrigger {
        parent: String,
        wire_sha256: String,
    },
    /// The checked quoted static enters the native rules as its Aura's
    /// enchanted-Equipment modifier, without a second printed ability.
    EnchantedEquipmentStatic {
        parent: String,
        wire_sha256: String,
    },
    SpellGrantedLandMana {
        parent: String,
        wire_sha256: String,
    },
    SpellGrantedBounceActivation {
        parent: String,
        wire_sha256: String,
    },
    PrintedCombatTrigger {
        keyword: PrintedCombatKeyword,
        wire_sha256: String,
    },
    CastCost {
        ability: String,
        price: np_program_mechanics::artifacts::ManaCost,
    },
    BargainPriceReduction {
        spell_wire_sha256: String,
    },
    AuthoredSpellPrice {
        ability: String,
        price: np_program_mechanics::artifacts::CostSpec,
        spell_wire_sha256: String,
    },
    RepeatableCastPrice {
        ability: String,
        price: np_program_mechanics::artifacts::ManaCost,
        spell_wire_sha256: String,
    },
    KeywordCastPrice {
        keyword: KeywordCastPrice,
        price: np_program_mechanics::artifacts::ManaCost,
        spell_wire_sha256: String,
        entry_wire_sha256: Option<String>,
    },
    DiscardSquadPrice {
        wire_sha256: String,
        spell_wire_sha256: String,
    },
    ConspireCost {
        spell_wire_sha256: String,
    },
    PermanentGiftPrice {
        wire_sha256: String,
        spell_wire_sha256: String,
    },
    OpponentDerivedStat {
        metric: np_program_mechanics::artifacts::quantity::OpponentCharacteristicMetric,
        power_sha256: String,
        toughness_sha256: String,
    },
    TappedTimeEntry {
        tapped_sha256: String,
        counters_sha256: String,
    },
    NonlegendaryPartnerWith {
        companion: String,
        partner: String,
        wire_sha256: String,
    },
    DerivedStat {
        power_sha256: Option<String>,
        toughness_sha256: Option<String>,
    },
    TappedColorEntry {
        tapped_sha256: String,
        color_sha256: String,
        excluded: Option<np_program_mechanics::artifacts::ManaColor>,
    },
    TappedDepletionEntry {
        tapped_sha256: String,
        counters_sha256: String,
    },
    /// A checked source line whose static components have distinct native owners.
    StaticComposition {
        composition: StaticComposition,
        wire_sha256: Vec<String>,
    },
    CyclingCatalog {
        ability: String,
    },
    MiracleAsDrawnReveal {
        trigger: String,
        trigger_wire_sha256: String,
        spell_wire_sha256: String,
    },
    SharedRoomDoors {
        spell_wire_sha256: [String; 2],
    },
    SecondaryPermanentSpell {
        wire_sha256: String,
    },
    IntrinsicSiegeDefeat {
        defense_entry: String,
        printed_defense: u32,
        reverse_spell: String,
        trigger_wire_sha256: String,
        spell_wire_sha256: String,
    },
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum StaticComposition {
    AttachedActivationAndUntap,
    AttachedStatsAndUntap,
    AttachedAbilityRemovalAndUntap,
    AttachedStatsAndSpellProhibition,
    AttachedCombatAndActivation,
    AttachedToughnessAssignment,
    DefenderToughnessAssignment,
    PlayerAndHumanHexproof,
    ControllerTurnPlayerAndSourceHexproof,
    PlayerAndPlaneswalkerCreatureHexproof,
    ReadAheadLore,
    EvokeManaEntry,
    EvokeHandExileEntry,
}

impl StaticComposition {
    fn suffixes(self) -> &'static [&'static str] {
        match self {
            Self::AttachedActivationAndUntap
            | Self::AttachedStatsAndUntap
            | Self::AttachedAbilityRemovalAndUntap => &["attached-untap-restraint"],
            Self::AttachedStatsAndSpellProhibition => &["attached-target-prohibition"],
            Self::AttachedCombatAndActivation => &["attached-activation-rule"],
            Self::AttachedToughnessAssignment | Self::DefenderToughnessAssignment =>
                &["toughness-assignment"],
            Self::PlayerAndHumanHexproof | Self::ControllerTurnPlayerAndSourceHexproof => &["hexproof-grant:0"],
            Self::PlayerAndPlaneswalkerCreatureHexproof => &["hexproof-grant:0", "hexproof-grant:1"],
            Self::ReadAheadLore => &["intrinsic-lore"],
            Self::EvokeManaEntry | Self::EvokeHandExileEntry => &["evoke-entry"],
        }
    }
}

fn is_static_composition_child(key: &str, card_id: &str) -> bool {
    let prefix = format!("{card_id}:static:front:n");
    let Some((line, suffix)) = key.strip_prefix(&prefix).and_then(|key| key.split_once(':')) else {
        return false;
    };
    line.parse::<u32>().is_ok_and(|line| line > 0) && matches!(suffix,
        "attached-untap-restraint" | "attached-target-prohibition" | "attached-activation-rule"
        | "toughness-assignment" | "hexproof-grant:0" | "hexproof-grant:1" | "intrinsic-lore" | "evoke-entry")
}

pub fn static_composition_members<'a>(
    card: &'a CardDefinition,
    key: &str,
    face: &str,
    line: u32,
    composition: StaticComposition,
    version: u16,
) -> Option<Vec<&'a AbilityDefinition>> {
    if version != 6 || line == 0 || face != "front" || card.token
        || primary_slot_face(card, version).ok()? != face
        || key != format!("{}:static:front:n{line}", card.id)
    {
        return None;
    }
    let parent = card.abilities.iter().position(|ability| ability.id == key)?;
    let mut members = vec![&card.abilities[parent]];
    for (index, suffix) in composition.suffixes().iter().enumerate() {
        let expected = format!("{key}:{suffix}");
        let child = if composition == StaticComposition::ReadAheadLore {
            // The intrinsic entry baseline is appended after printed chapters.
            card.abilities[parent + 1..].iter().find(|a| a.id == expected)?
        } else {
            card.abilities.get(parent + index + 1).filter(|a| a.id == expected)?
        };
        members.push(child);
    }
    let executable_child = matches!(
        composition,
        StaticComposition::EvokeManaEntry | StaticComposition::EvokeHandExileEntry
    );
    if members.iter().enumerate().any(|(index, ability)| {
        ability.costs.is_some()
            || !ability.targets.is_empty()
            || !ability.target_groups.is_empty()
            || ability.has_mode_shape()
            || !ability.instructions.is_empty() && !(executable_child && index == 1)
    })
        || !valid_static_composition(card, composition, &members)
    {
        return None;
    }
    Some(members)
}

fn valid_static_composition(
    card: &CardDefinition,
    composition: StaticComposition,
    members: &[&AbilityDefinition],
) -> bool {
    use np_program_mechanics::artifacts::continuous::AttachedFormChange;
    use np_program_mechanics::artifacts::entry::IntrinsicCounterType;
    use np_program_mechanics::artifacts::target_prohibition::{
        TargetProhibitionAffected, TargetProhibitionControllerRelation, TargetProhibitionSourceKind,
    };
    use np_program_mechanics::artifacts::{
        AbilityKind, AttachedActivationScope, ControllerRelation, CounterKind, EntryRule,
        ObjectPredicate, PlayerTargetProtection, RecipientBinding, ToughnessAssignmentScope,
        UntapStepRule, UntapStepRuleKind,
    };
    use np_program_mechanics::combat_spec::declaration::DeclarationRestriction;
    use np_program_mechanics::layer_spec::Modifier;
    use np_game_types::object::Zone;

    let aura = card.has_type(CardType::Enchantment) && card.aura_enchant.is_some()
        && card.subtypes.iter().any(|ty| ty == "aura");
    let equipment = card.has_type(CardType::Artifact)
        && card.subtypes.iter().any(|ty| ty == "equipment");
    let any = ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() };
    let creature = ObjectPredicate { types_all: vec![CardType::Creature], ..any.clone() };
    let attached = |predicate: &ObjectPredicate| RecipientBinding::AttachedObject {
        predicate: predicate.clone(),
    };
    let untap = |filter: Option<ObjectPredicate>| UntapStepRule::new(
        UntapStepRuleKind::ProhibitAttached { filter, source_must_be_untapped: false },
    );
    let stats = |modifier: &np_program_mechanics::artifacts::ContinuousModifier| {
        modifier.recipients == attached(&creature)
            && modifier.modifier == (Modifier {
                power: modifier.modifier.power,
                toughness: modifier.modifier.toughness,
                ..Default::default()
            })
    };
    let parent = &members[0].kind;
    let child = &members[1].kind;
    match (composition, parent, child) {
        (StaticComposition::AttachedActivationAndUntap,
            AbilityKind::AttachedActivationRule { scope: AttachedActivationScope::All },
            AbilityKind::UntapStepRule { rule }) => aura && *rule == untap(None),
        (StaticComposition::AttachedStatsAndUntap,
            AbilityKind::Continuous { modifier }, AbilityKind::UntapStepRule { rule }) =>
            (aura || equipment) && stats(modifier) && *rule == untap(Some(creature.clone())),
        (StaticComposition::AttachedAbilityRemovalAndUntap,
            AbilityKind::QualifiedContinuous { modifier }, AbilityKind::UntapStepRule { rule }) => {
            aura && modifier.form_changes == [AttachedFormChange::RemoveAllAbilities]
                && ((modifier.base.recipients == attached(&any) && *rule == untap(None))
                    || (modifier.base.recipients == attached(&creature)
                        && *rule == UntapStepRule::new(UntapStepRuleKind::ProhibitAttachedCreatureAlways)))
        }
        (StaticComposition::AttachedStatsAndSpellProhibition,
            AbilityKind::Continuous { modifier }, AbilityKind::TargetProhibition { rule }) => {
            aura && stats(modifier) && matches!(rule.restrictions.as_slice(), [r]
                if r.schema_version == 1 && r.affected == TargetProhibitionAffected::AttachedCreature
                    && r.controller_relation == TargetProhibitionControllerRelation::Any
                    && r.kinds == [TargetProhibitionSourceKind::Spell] && r.colors_any.is_empty()
                    && r.colors_none.is_empty() && r.types_all.is_empty() && r.subtypes_all.is_empty()
                    && !r.excludes_other_auras)
        }
        (StaticComposition::AttachedCombatAndActivation,
            AbilityKind::QualifiedContinuous { modifier },
            AbilityKind::AttachedActivationRule { scope: AttachedActivationScope::All }) =>
            aura && modifier.base.recipients == attached(&creature)
                && modifier.condition.is_none() && modifier.declaration_rules == [DeclarationRestriction::CantAttack, DeclarationRestriction::CantBlock],
        (StaticComposition::AttachedToughnessAssignment,
            AbilityKind::Continuous { modifier }, AbilityKind::ToughnessAssignment { rule }) =>
            aura && stats(modifier) && modifier.modifier.power == 0 && modifier.modifier.toughness == 2
                && rule.scope == ToughnessAssignmentScope::Attached && rule.predicate == creature
                && !rule.during_controller_turn && !rule.toughness_greater_than_power,
        (StaticComposition::DefenderToughnessAssignment,
            AbilityKind::QualifiedContinuous { modifier }, AbilityKind::ToughnessAssignment { rule }) => {
            let defender = ObjectPredicate { keywords_all: vec![Keyword::Defender], ..creature };
            let controlled = ObjectPredicate { controller: ControllerRelation::ContextController, ..defender.clone() };
            card.has_type(CardType::Creature) && rule.scope == ToughnessAssignmentScope::Controller
                && rule.predicate == defender && !rule.during_controller_turn
                && !rule.toughness_greater_than_power
                && modifier.base.recipients == (RecipientBinding::Battlefield { predicate: controlled })
                && modifier.declaration_rules == [DeclarationRestriction::CanAttackWithDefender]
        }
        (StaticComposition::ControllerTurnPlayerAndSourceHexproof,
            AbilityKind::ControllerPlayerTargetProtection {
                protection: PlayerTargetProtection::HexproofDuringControllerTurn,
            }, AbilityKind::QualifiedContinuous { modifier }) => {
            let expected = np_program_mechanics::artifacts::continuous::QualifiedContinuousModifier {
                base: np_program_mechanics::artifacts::continuous::ContinuousModifier {
                    recipients: RecipientBinding::SourceObject { predicate: any },
                    modifier: Modifier { keywords: vec![Keyword::Hexproof], ..Default::default() },
                },
                condition: Some(np_program_mechanics::artifacts::quantity::PublicCondition::ControllerTurn),
                ..modifier.clone()
            };
            let mut remaining = modifier.clone();
            remaining.condition = None;
            modifier == &expected && !remaining.has_qualifier()
        }
        (StaticComposition::PlayerAndHumanHexproof | StaticComposition::PlayerAndPlaneswalkerCreatureHexproof,
            AbilityKind::ControllerPlayerTargetProtection { protection: PlayerTargetProtection::Hexproof }, _) => {
            let base = ObjectPredicate { controller: ControllerRelation::ContextController, ..any };
            let expected = if composition == StaticComposition::PlayerAndHumanHexproof {
                vec![ObjectPredicate { subtypes_any: vec!["human".into()], ..base }]
            } else {
                vec![
                    ObjectPredicate { types_all: vec![CardType::Planeswalker], ..base.clone() },
                    ObjectPredicate { types_all: vec![CardType::Creature], exclude_source: true, ..base },
                ]
            };
            members[1..].iter().zip(expected).all(|(grant, predicate)| matches!(&grant.kind,
                AbilityKind::Continuous { modifier } if
                    modifier.recipients == (RecipientBinding::Battlefield { predicate })
                        && modifier.modifier == (Modifier { keywords: vec![Keyword::Hexproof],
                            ..Default::default() })))
        }
        (StaticComposition::EvokeManaEntry,
            AbilityKind::CastPermission { permission: permission @ np_program_mechanics::artifacts::CastPermission::Evoke {
                extended_mana: None, ..
            } }, _)
        | (StaticComposition::EvokeHandExileEntry,
            AbilityKind::CastPermission { permission: permission @ np_program_mechanics::artifacts::CastPermission::EvokeHandExile { .. } }, _) =>
            card.layout == np_program_mechanics::artifacts::CardLayout::Single
                && np_program_mechanics::artifacts::cast_permissions::bound_evoke_permission(card)
                    .is_some_and(|bound| std::ptr::eq(bound, permission)),
        (StaticComposition::ReadAheadLore, AbilityKind::Entry { rule: EntryRule::ReadAhead { .. } },
            AbilityKind::Entry { rule: EntryRule::IntrinsicCounter {
                counter: CounterKind::Lore, amount: 1, required_type: Some(IntrinsicCounterType::Saga),
            } }) => card.has_type(CardType::Enchantment) && card.subtypes.iter().any(|ty| ty == "saga"),
        _ => false,
    }
}

/// A single printed combat keyword compiled into an executable trigger.
#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum PrintedCombatKeyword {
    Bushido,
    DynamicBushido,
    Dethrone,
    Melee,
    Mentor,
    Training,
}

impl PrintedCombatKeyword {
    pub fn suffix(self) -> &'static str {
        match self {
            Self::Bushido | Self::DynamicBushido => "bushido",
            Self::Dethrone => "dethrone",
            Self::Melee => "melee",
            Self::Mentor => "mentor",
            Self::Training => "training",
        }
    }

    fn matches(self, ability: &AbilityDefinition) -> bool {
        use np_program_mechanics::artifacts::{AbilityKind, CounterKind, Operation, TargetRequirement, TriggerEvent};
        use np_program_mechanics::event_spec::{AttackSubject, BlockSubject, Cardinality, SourceRoster, Subscription, Timing};
        if ability.costs.is_some() || ability.has_mode_shape() || !ability.target_groups.is_empty() {
            return false;
        }
        let AbilityKind::Triggered { event } = &ability.kind else {
            return false;
        };
        if self == Self::Mentor {
            return matches!(event, TriggerEvent::SelfAttacked)
                && matches!(ability.targets.as_slice(), [TargetRequirement::MentorAttackingCreature])
                && matches!(ability.instructions.as_slice(), [Operation::AddCounters {
                    target: 0, kind: CounterKind::PlusOnePlusOne, count: 1,
                }]);
        }
        if !ability.targets.is_empty() {
            return false;
        }
        let TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield,
            timing,
            cardinality: Cardinality::EachMember,
            limit: None,
            intervening: None,
        }) = event else {
            return false;
        };
        let body = ability.instructions.as_slice();
        match (self, timing, body) {
            (Self::Bushido, Timing::Block { subject: BlockSubject::SourceBlocksOrBecomesBlocked },
                [Operation::ModifySource { modifier }]) => {
                    modifier.power > 0 && *modifier == np_program_mechanics::layer_spec::Modifier {
                        power: modifier.power,
                        toughness: modifier.power,
                        ..Default::default()
                    }
                }
            (Self::DynamicBushido, Timing::Block { subject: BlockSubject::SourceBlocksOrBecomesBlocked },
                [Operation::ModifySourceDynamic { power, toughness, keywords }]) => {
                    use np_program_mechanics::artifacts::quantity::{AmountExpr, ObjectRead, QueryDomain, QueryQuantity, QueryReduction};
                    use np_program_mechanics::artifacts::object_predicate::CombatStateFilter;
                    *power == (AmountExpr::PublicQuery {
                        quantity: QueryQuantity {
                            domain: QueryDomain::Battlefield, reduction: QueryReduction::Count,
                            predicate: np_program_mechanics::artifacts::ObjectPredicate {
                                zones: vec![np_game_types::object::Zone::Battlefield],
                                types_all: vec![np_program_mechanics::artifacts::CardType::Creature],
                                combat_state: Some(CombatStateFilter::Attacking), ..Default::default()
                            },
                        },
                        read: ObjectRead::Current,
                    }) && power == toughness && keywords.is_empty()
                }
            (Self::Melee, Timing::Attack { subject: AttackSubject::Source },
                [Operation::ModifySourcePerDistinctDefendingPlayer]) => true,
            (Self::Training, Timing::Attack { subject: AttackSubject::SourceWithStrongerCoAttacker },
                [Operation::AddSourceCounters { kind: CounterKind::PlusOnePlusOne, count: 1 }])
            | (Self::Dethrone, Timing::Attack { subject: AttackSubject::SourceAttackingMostLife },
                [Operation::AddSourceCounters { kind: CounterKind::PlusOnePlusOne, count: 1 }]) => true,
            _ => false,
        }
    }
}

/// Executable child of one source-authenticated token creation.
#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum DerivativeAbilityKind {
    Triggered,
    SacrificeMana,
    EquipmentStatic,
    EquipmentEquip,
    EquipmentAttack,
    EquipmentEquipAfterAttack,
    RoleModifier,
    RoleDeparture,
}

/// Authored modal choice shapes that can own an untargeted sacrifice-mana token.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ModalSacrificeManaChoice {
    ChooseOne,
    RepeatableThree,
}

impl DerivativeAbilityKind {
    pub fn source_ability_id(self, face: &str, line: u32) -> String {
        match self {
            Self::Triggered => format!("trigger:{face}:n{line}:granted:token:1"),
            Self::SacrificeMana => format!("ability:granted:{face}:n{line}:token:1"),
            Self::EquipmentStatic => format!("static:{face}:n{line}:token:1"),
            Self::EquipmentEquip => format!("ability:granted:{face}:n{line}:token:2"),
            Self::EquipmentAttack => format!("trigger:{face}:n{line}:granted:token:2"),
            Self::EquipmentEquipAfterAttack => format!("ability:granted:{face}:n{line}:token:3"),
            Self::RoleModifier => format!("static:{face}:n{line}:role:1"),
            Self::RoleDeparture => format!("trigger:{face}:n{line}:granted:token:2"),
        }
    }

    pub fn is_role(self) -> bool {
        matches!(self, Self::RoleModifier | Self::RoleDeparture)
    }

    /// Locate the Role operation by its derivative identity and exact native mode/root.
    pub fn role_creator_address(
        creator: &AbilityDefinition, token: &str,
    ) -> Option<(Option<usize>, usize)> {
        use np_program_mechanics::artifacts::{AbilityKind, Operation};
        use np_program_mechanics::artifacts::instruction_path::InstructionPath;

        if !matches!(creator.kind, AbilityKind::Spell | AbilityKind::Triggered { .. }) {
            return None;
        }
        let bodies = std::iter::once((None, creator.instructions.as_slice()))
            .chain(creator.modes.iter().enumerate().map(|(index, mode)| {
                (Some(index), mode.instructions.as_slice())
            }));
        let mut found = None;
        for (mode, instructions) in bodies {
            for (root, instruction) in instructions.iter().enumerate() {
                let (id, target) = match instruction {
                    Operation::CreateAttachedRoleToken { token: id, target } => (id, *target),
                    Operation::CreateRoleOnSource { token: id } if mode.is_none()
                        && matches!(creator.kind, AbilityKind::Triggered {
                            event: np_program_mechanics::artifacts::TriggerEvent::SelfEnteredBattlefield,
                        })
                        && creator.targets.is_empty() && creator.target_groups.is_empty()
                        && !creator.has_mode_shape() && creator.costs.is_none()
                        && instructions == std::slice::from_ref(instruction) => (id, 0),
                    _ => continue,
                };
                if id != token { continue; }
                if target == 0 && !creator.target_groups.is_empty()
                    && (mode.is_some() || !creator.has_optional_wicked_role_host())
                {
                    return None;
                }
                if target != 0 && (target != 1 || mode.is_some()
                    || !matches!(creator.kind, AbilityKind::Spell)
                    || !matches!(instructions, [first, role]
                        if role == instruction
                            && np_program_mechanics::artifacts::target_plan::wicked_role_leading_effect(&creator.target_groups)
                                .as_ref() == Some(first)))
                {
                    return None;
                }
                let path = InstructionPath::flat(root)?;
                let address = if let Some(mode) = mode {
                    np_program_mechanics::artifacts::derivative_address::require_derivative_path_for_mode(
                        token, &creator.id, mode, 6, Some(&path),
                    ).ok()?
                } else {
                    np_program_mechanics::artifacts::derivative_address::require_derivative_path(token, &creator.id, 6, None).ok()?
                };
                if address != path || found.replace((mode, root)).is_some() {
                    return None;
                }
            }
        }
        found
    }

    /// Return the sole ability index of this role in the declared derivative.
    pub fn child_index(self, token: &np_program_mechanics::artifacts::TokenDefinition, key: &str) -> Option<usize> {
        use np_program_mechanics::artifacts::{AbilityKind, Operation};
        match (self, token.abilities.as_slice()) {
            (Self::RoleModifier, [modifier] | [modifier, _])
                if token.subtypes == ["aura", "role"]
                    && modifier.id == format!("{}:role:modifier", token.id)
                    && token.validate_for_pack(6) => Some(0),
            (Self::RoleDeparture, [_, trigger])
                if token.subtypes == ["aura", "role"] && token.name == "Wicked"
                    && trigger.id == format!("{}:role:departure", token.id)
                    && token.validate_for_pack(6) => Some(1),
            (Self::SacrificeMana, [child]) if exact_sacrifice_mana_child(token, child) => Some(0),
            (Self::Triggered, [child]) if exact_self_death_damage_child(token, child) => Some(0),
            (Self::Triggered, [child]) if child.kind == (AbilityKind::Triggered {
                event: np_program_mechanics::artifacts::TriggerEvent::SelfAttacked,
            }) && child.id == format!("{}:triggered:0", token.id) => {
                exact_attack_gain_life_child(token, child).then_some(0)
            }
            (Self::Triggered, [child])
                if matches!(child.kind, AbilityKind::Triggered { .. })
                    && (child.id == format!("{}:granted:{key}", token.id)
                        || (child.id == format!("{}:departure", token.id)
                            && child.instructions == [Operation::Damage { amount: 2, target: 0 }])
                        || (child.id == format!("{}:triggered:0", token.id)
                            && child.instructions == [Operation::GainLife { amount: 1 }])) => Some(0),
            (Self::EquipmentStatic | Self::EquipmentAttack | Self::EquipmentEquipAfterAttack, [_, _, attack])
                if token.subtypes == ["equipment"] && token.validate_for_pack(6)
                    && crate::token::exact_equipment_attack_child(&token.id, attack) =>
            {
                Some(match self {
                    Self::EquipmentStatic => 0,
                    Self::EquipmentEquipAfterAttack => 1,
                    Self::EquipmentAttack => 2,
                    _ => return None,
                })
            }
            (Self::EquipmentStatic | Self::EquipmentEquip, [attached, equip])
                if token.subtypes == ["equipment"]
                    && matches!(attached.kind, AbilityKind::Continuous { .. }
                        | AbilityKind::QualifiedContinuous { .. })
                    && attached.id == format!("{}:static:0", token.id)
                    && equip.id == format!("{}:activated:1", token.id)
                    && ordinary_equip_flag(equip) =>
            {
                Some(usize::from(self == Self::EquipmentEquip))
            }
            _ => None,
        }
    }

    pub fn graveyard_exile_creator_path(
        self, creator: &AbilityDefinition, token: &str,
    ) -> Option<np_program_mechanics::artifacts::instruction_path::InstructionPath> {
        use np_program_mechanics::artifacts::instruction_path::{EffectCondition, InstructionBranch, InstructionPath};
        use np_program_mechanics::artifacts::{AbilityKind, ActivationAccess, ActivationResult, Operation};
        use np_game_types::object::Zone;
        if self != Self::Triggered || creator.has_mode_shape()
            || !matches!(&creator.kind, AbilityKind::Activated { activation }
                if activation.access == ActivationAccess::BattlefieldController
                    && activation.result == ActivationResult::Stack)
        {
            return None;
        }
        let [Operation::Sequence { body }] = creator.instructions.as_slice() else { return None };
        let [Operation::Exile { target: 0 }, Operation::Conditional {
            condition: EffectCondition::PriorZoneCardType {
                slot: 0, origin: Zone::Graveyard, card_type: CardType::Creature,
            },
            then_body, else_body,
        }] = body.as_slice() else { return None };
        if !else_body.is_empty() || !matches!(then_body.as_slice(), [Operation::CreateToken {
            token: id, count: 1, recipient: None, tapped: false, attacking: false, cleanup: None,
        }] if id == token) {
            return None;
        }
        let path = InstructionPath::flat(0)?.child(InstructionBranch::Sequence, 1)?
            .child(InstructionBranch::Then, 0)?;
        (np_program_mechanics::artifacts::derivative_address::require_derivative_path(
            token, &creator.id, 6, Some(&path),
        ).ok()? == path).then_some(path)
    }

    pub fn creator_root(self, creator: &AbilityDefinition, token: &str) -> Option<usize> {
        use np_program_mechanics::artifacts::{AbilityKind, Operation};
        use np_program_mechanics::artifacts::quantity::{AmountArithmetic, AmountExpr, BoundAmountRef};
        use np_program_mechanics::artifacts::recipient::RegenerationPolicy;

        if self.is_role() {
            return Self::role_creator_address(creator, token).map(|(_, root)| root);
        }
        if creator.has_mode_shape() {
            return (self == Self::SacrificeMana)
                .then(|| Self::modal_sacrifice_mana_address(creator, token).map(|(_, root)| root))
                .flatten();
        }
        if let Some(path) = self.graveyard_exile_creator_path(creator, token) {
            return Some(path.root());
        }
        let root = match (self, &creator.kind, creator.instructions.as_slice()) {
            (Self::SacrificeMana, AbilityKind::Spell, [
                Operation::ChooseCardsApnap { selection },
                Operation::CreateToken { token: id, count: 1, recipient: None,
                    tapped: false, attacking: false, cleanup: None },
                Operation::Draw { amount: 1 },
            ]) if id == token && creator.targets == [np_program_mechanics::artifacts::TargetRequirement::OpponentPlayer]
                && creator.target_groups.is_empty() && creator.costs.is_none()
                && exact_opponent_graveyard_choice(selection) => 1,
            (Self::Triggered, AbilityKind::Spell | AbilityKind::Activated { .. }
                | AbilityKind::Triggered { .. }, [Operation::CreateToken { token: id, .. }])
                if id == token => 0,
            (Self::Triggered, AbilityKind::Spell, [Operation::CreateTokenAmount { token: id, .. }])
                if id == token => 0,
            (Self::Triggered, AbilityKind::Spell, [
                Operation::DestroyTargets {
                    targets, regeneration: RegenerationPolicy::Allowed, announced_target_count: true,
                },
                Operation::CreateTokenAmount {
                    token: id, amount: AmountExpr::Adjusted {
                        expr, arithmetic: AmountArithmetic {
                            multiplier: 2, offset: 0, divisor: None, rounding: None,
                        },
                    },
                    recipient: None, tapped: false, attacking: false, cleanup: None,
                },
            ]) if id == token && targets.is_empty()
                && **expr == AmountExpr::Captured(BoundAmountRef::AnnouncedX)
                && creator.costs.as_ref().is_some_and(|cost| cost.x_units == 2) => 1,
            (Self::EquipmentStatic | Self::EquipmentEquip, AbilityKind::Triggered { .. },
                [Operation::CreateToken { token: id, count: 1, .. }]) if id == token => 0,
            (Self::EquipmentAttack | Self::EquipmentEquipAfterAttack,
                AbilityKind::Triggered { event: np_program_mechanics::artifacts::TriggerEvent::Subscription(subscription) },
                [Operation::CreateToken { token: id, count: 1, recipient: None,
                    tapped: false, attacking: false, cleanup: None }])
                if id == token && matches!(subscription.timing, np_program_mechanics::event_spec::Timing::Zone {
                    transition: np_program_mechanics::event_spec::ZoneTiming::Dies,
                    subject: np_program_mechanics::event_spec::SubjectRelation::Source, .. }) => 0,
            _ => return None,
        };
        // The flat address encodes the parent and root in the token ID.
        let path = np_program_mechanics::artifacts::derivative_address::require_derivative_path(token, &creator.id, 6, None).ok()?;
        (path.root() == root).then_some(root)
    }

    pub fn modal_sacrifice_mana_choice(creator: &AbilityDefinition) -> Option<ModalSacrificeManaChoice> {
        use np_program_mechanics::artifacts::cost::{CostSpec, ModeId, RepeatableModeSpec};
        if creator.kind != np_program_mechanics::artifacts::AbilityKind::Spell
            || !creator.instructions.is_empty() || !creator.targets.is_empty()
            || !creator.target_groups.is_empty() || creator.modes.is_empty()
        {
            return None;
        }
        match (creator.mode_count, creator.min_modes, creator.max_modes, creator.allow_repeat_modes) {
            (None | Some(1), None | Some(1), None | Some(1), false)
                if creator.costs.is_none() => Some(ModalSacrificeManaChoice::ChooseOne),
            // The repeat permission is itself an authored cost field. No
            // other payment or mode modifier belongs to this source proof.
            (Some(3), None, None, true) if creator.modes.len() == 3
                && creator.costs.as_ref() == Some(&CostSpec {
                    repeatable_modes: Some(RepeatableModeSpec {
                        count: 3,
                        mode_ids: vec![ModeId(0), ModeId(1), ModeId(2)],
                    }),
                    ..Default::default()
                })
                && creator.modes.iter().enumerate().all(|(index, mode)|
                    mode.has_valid_id(index) && !mode.distinct_this_turn) =>
                Some(ModalSacrificeManaChoice::RepeatableThree),
            _ => None,
        }
    }

    /// Locate the authored token instruction. Repeated choices reuse that one address.
    pub fn modal_sacrifice_mana_address(
        creator: &AbilityDefinition, token: &str,
    ) -> Option<(usize, usize)> {
        use np_program_mechanics::artifacts::Operation;
        use np_program_mechanics::artifacts::instruction_path::InstructionPath;
        Self::modal_sacrifice_mana_choice(creator)?;
        let path = InstructionPath::flat(0)?;
        let mut found = None;
        for (index, mode) in creator.modes.iter().enumerate() {
            let [Operation::CreateToken { token: id, count: 1, recipient: None,
                tapped: false, attacking: false, cleanup: None }] = mode.instructions.as_slice()
                else { continue; };
            if id != token { continue; }
            if !mode.has_valid_id(index) || mode.distinct_this_turn
                || !mode.targets.is_empty() || !mode.target_groups.is_empty()
                || np_program_mechanics::artifacts::derivative_address::require_derivative_path_for_mode(
                    token, &creator.id, index, 6, Some(&path),
                ).ok()? != path
                || found.replace((index, path.root())).is_some()
            {
                return None;
            }
        }
        found
    }

    fn parent_line_matches_derivative(self, creator: &AbilityDefinition, token: &str, parent_line: u32, line: u32) -> bool {
        if self == Self::SacrificeMana && creator.has_mode_shape() {
            return Self::modal_sacrifice_mana_address(creator, token)
                .and_then(|(mode, _)| u32::try_from(mode).ok())
                .and_then(|mode| parent_line.checked_add(mode))
                .and_then(|line| line.checked_add(1)) == Some(line);
        }
        self.parent_line_matches(creator, parent_line, line)
    }

    pub fn parent_line_matches(self, creator: &AbilityDefinition, parent_line: u32, line: u32) -> bool {
        parent_line > 0 && (parent_line == line
            || (self == Self::Triggered && paid_power_token_creator(creator)
                && parent_line.checked_add(1) == Some(line)))
    }
}

fn paid_power_token_creator(creator: &AbilityDefinition) -> bool {
    use np_program_mechanics::artifacts::quantity::{AmountExpr, BoundAmountRef, PaidObjectCharacteristic};
    matches!(creator.kind, np_program_mechanics::artifacts::AbilityKind::Spell)
        && matches!(creator.instructions.as_slice(), [np_program_mechanics::artifacts::Operation::CreateTokenAmount {
            amount: AmountExpr::Captured(BoundAmountRef::PaidObject {
                characteristic: PaidObjectCharacteristic::Power, ..
            }), recipient: None, tapped: false, attacking: false, cleanup: None, ..
        }])
}

fn is_admitted_slot_face(face_id: &str, version: u16) -> bool {
    match DerivativeFace::parse(face_id) {
        Some(DerivativeFace::Front) => true,
        Some(_) => version >= 6,
        None => {
            version >= 6
                && crate::registration::is_trimmed_no_control(face_id)
                && !face_id.contains(':')
        }
    }
}

/// Mirror the validated printed order, never the order of findings or native keys.
/// Named faces retain their exact source IDs. Legacy positional IDs form a
/// separate pair and cannot be mixed with a named secondary identity.
pub fn primary_slot_face(
    card: &CardDefinition,
    schema_version: u16,
) -> Result<&str, ArtifactError> {
    let invalid = || ArtifactError::new(format!("{}: inconsistent source-slot faces", card.id));
    let Some(secondary) = card.secondary_face.as_ref() else {
        return if card.layout == np_program_mechanics::artifacts::CardLayout::Single {
            Ok("front")
        } else {
            Err(invalid())
        };
    };
    if schema_version < 6 || card.layout == np_program_mechanics::artifacts::CardLayout::Single {
        return Err(invalid());
    }
    if secondary.face_id == "back" {
        // Legacy definitions may store the primary name alone.
        if !crate::registration::is_trimmed_no_control(&secondary.name)
            || card.name.split_once(" // ").is_some_and(|(front, back)| {
                front.is_empty() || front == back || back != secondary.name || back.contains(" // ")
            })
        {
            return Err(invalid());
        }
        return Ok("front");
    }
    let (front, back) = card.name.split_once(" // ").ok_or_else(invalid)?;
    // An exact printed face name may contain a colon. It is already bounded by
    // the full card name and the secondary declaration, never parsed as a slot.
    if front == back
        || back.contains(" // ")
        || secondary.face_id != back
        || secondary.name != back
        || !crate::registration::is_trimmed_no_control(front)
        || !crate::registration::is_trimmed_no_control(back)
        || DerivativeFace::parse(front).is_some()
        || DerivativeFace::parse(back).is_some()
    {
        return Err(invalid());
    }
    // Named spell faces use the face ID as the whole spell suffix. The
    // projected finding and its wire could otherwise agree on a swapped ID.
    if matches!(card.layout, np_program_mechanics::artifacts::CardLayout::Adventure | np_program_mechanics::artifacts::CardLayout::Split) {
        for (face, types, abilities) in [
            (front, &card.card_types, &card.abilities),
            (back, &secondary.card_types, &secondary.abilities),
        ] {
            let spell_form = types.contains(&CardType::Instant) || types.contains(&CardType::Sorcery);
            let room = card.printed_room_faces().is_some();
            if spell_form != (!room && (face == back || card.layout == np_program_mechanics::artifacts::CardLayout::Split)) {
                return Err(invalid());
            }
            let mut spells = abilities.iter().filter(|ability| {
                matches!(ability.kind, np_program_mechanics::artifacts::AbilityKind::Spell)
            });
            let spell = spells.next().ok_or_else(invalid)?;
            if spells.next().is_some()
                || spell.id != format!("{}:spell:{face}", card.id)
                || spell.has_empty_body() == spell_form
            {
                return Err(invalid());
            }
        }
    }
    Ok(front)
}

/// Only the primary permanent's ordinary empty spell may be implicit.
/// CardSlots::verify checks its body, kind, costs and exact coverage.
pub fn implicit_spell_id(
    card: &CardDefinition,
    schema_version: u16,
) -> Result<String, ArtifactError> {
    let face = primary_slot_face(card, schema_version)?;
    Ok(format!("{}:spell:{face}", card.id))
}

/// Flat spell schedules share the same source-slot ownership checks. The
/// companion must keep the timing, binding and result of the native schedule.
fn verify_scheduled_spell(
    spell: &AbilityDefinition,
    companion: &AbilityDefinition,
) -> bool {
    use np_program_mechanics::artifacts::instruction::{
        CastPermissionGrant, DelayedScheduleTiming, NextCastSpellScope, StackCopySource,
        StackCopyTargetMode, TemporaryCastTimingScope,
    };
    use np_program_mechanics::artifacts::{AbilityKind, Operation, TriggerEvent};
    let [prelude, Operation::ScheduleDelayedTrigger {
        timing, ability_id, bind_source: false, object_binding: None,
    }] = spell.instructions.as_slice() else { return false };
    if !matches!(spell.kind, AbilityKind::Spell) || spell.has_mode_shape()
        || ability_id != &companion.id || *ability_id != format!("{}:delayed:1", spell.id)
        || !matches!(companion.kind, AbilityKind::Triggered { event: TriggerEvent::DelayedBoundary })
        || companion.costs.is_some() || companion.has_mode_shape()
        || !companion.targets.is_empty() || !companion.target_groups.is_empty()
    {
        return false;
    }
    match (prelude, timing) {
        (Operation::ModifyTargetDynamic { target: 0, .. } | Operation::BecomeBlocked { target: 0 },
            DelayedScheduleTiming::NextAnyUpkeep) =>
            matches!(companion.instructions.as_slice(), [Operation::Draw { amount: 1 }]),
        (Operation::DestructionBatch { .. }
            | Operation::Library { instruction: np_program_mechanics::artifacts::LibraryInstruction::Selection {
                selection: np_program_mechanics::artifacts::private_selection::LibrarySelection::SearchLibrary { .. },
            } }
            | Operation::CreateToken { count: 1, .. }
            | Operation::CounterStackTarget { target: 0, destination: np_program_mechanics::artifacts::instruction::CounterTargetDestination::Graveyard },
            DelayedScheduleTiming::NextOwnUpkeep) => {
            use np_program_mechanics::artifacts::ManaColor;
            let [payment @ Operation::OfferOptionalManaPayment { price, .. }] = companion.instructions.as_slice() else {
                return false;
            };
            let (generic, color, count) = match prelude {
                Operation::DestructionBatch { .. } => (2, ManaColor::Black, 1),
                Operation::Library { .. } => (2, ManaColor::Green, 2),
                Operation::CreateToken { .. } => (4, ManaColor::Red, 1),
                Operation::CounterStackTarget { .. } => (3, ManaColor::Blue, 2),
                _ => return false,
            };
            let mut colored = [0; 6];
            colored[color.index()] = count;
            *price == np_program_mechanics::artifacts::ManaCost { generic, colored } && payment.is_upkeep_loss_payment()
        }
        (Operation::GrantCastPermission { grant: CastPermissionGrant::TemporaryTiming {
            scope: TemporaryCastTimingScope::SorcerySpells, until_controller_next_turn: false,
        } }, DelayedScheduleTiming::SameTurnNextSpellCast {
            scope: NextCastSpellScope::InstantOrSorcery, maximum_mana_value: None,
        }) => companion.instructions.len() == 2 && companion.instructions.iter().all(|op| matches!(
            op, Operation::CopyStackItem {
                source: StackCopySource::EventSpellCopySource, target_mode: StackCopyTargetMode::Retarget,
            }
        )),
        _ => false,
    }
}

pub use np_program_admission_ops::cycle_breakers::verify_scheduled_linked_return;

fn verify_scheduled_companion(parent: &AbilityDefinition, child: &AbilityDefinition, index: u32) -> bool {
    if verify_scheduled_linked_return(parent, child, index) {
        return true;
    }
    use np_program_mechanics::artifacts::instruction::{
        DelayedFixedObjectAction as Action, DelayedObjectBinding as Binding, DelayedScheduleTiming as Timing,
        ExtraCombatPhaseMode, ExtraCombatPlan, ExtraCombatRider, ExtraCombatUntapScope,
    };
    use np_program_mechanics::artifacts::{AbilityKind, ActivationResult, Operation, TriggerEvent};
    use np_program_mechanics::event_spec::{Cardinality, InterveningCondition, SourceRoster, SubjectRelation, Subscription, Timing as EventTiming, ZoneTiming};
    use np_game_types::object::Zone;

    if index == 0 && (np_program_mechanics::artifacts::cast_watch::saga_next_cast_copy_pair(parent, child).is_some()
        || np_program_mechanics::artifacts::cast_watch::charge_next_cast_copy_pair(parent, child))
    {
        return true;
    }
    if let [Operation::ScheduleDelayedTrigger { timing: Timing::SagaCastRider { rider }, .. }] =
        parent.instructions.as_slice()
    {
        return index == 0 && rider.matches_pair(parent, child);
    }
    if child.id != format!("{}:delayed:{index}", parent.id)
        || !matches!(child.kind, AbilityKind::Triggered { event: TriggerEvent::DelayedBoundary })
        || child.has_mode_shape() || child.costs.is_some()
        || !child.targets.is_empty() || !child.target_groups.is_empty()
        || parent.has_mode_shape() || !parent.target_groups.is_empty()
    {
        return false;
    }
    if matches!(parent.kind, AbilityKind::Spell) {
        if index == 0 {
            if matches!(parent.instructions.as_slice(), [Operation::ExtraTurnWithEndStepLoss { ability_id }]
                if ability_id == &child.id)
            {
                return parent.targets.is_empty() && child.instructions == [Operation::LoseControllerAtGrantedEndStep];
            }
            return parent.targets.is_empty()
                && matches!(parent.instructions.as_slice(), [Operation::ScheduleDelayedTrigger {
                    timing: Timing::SameTurnCreatureCasts | Timing::SameTurnCreatureOrEnchantmentEntries,
                    ability_id, bind_source: false, object_binding: None,
                }] if ability_id == &child.id)
                && matches!(child.instructions.as_slice(), [Operation::Draw { amount: 1 }]);
        }
        return index == 1 && verify_scheduled_spell(parent, child);
    }
    if child.is_created_group_sacrifice() {
        return index == 0 && parent.created_group_sacrifice_companion().as_deref() == Some(child.id.as_str());
    }
    if !parent.targets.is_empty() {
        return false;
    }
    let source_zone = |transition, intervening| matches!(&parent.kind,
        AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember, limit: None,
            intervening: guard,
            timing: EventTiming::Zone { transition: step, subject: SubjectRelation::Source, .. },
        }) } if *step == transition && *guard == intervening);
    match (index, parent.instructions.as_slice(), child.instructions.as_slice()) {
        (0, [Operation::ScheduleDelayedTrigger {
            timing: Timing::SameTurnNextSpellCast {
                scope: np_program_mechanics::artifacts::instruction::NextCastSpellScope::InstantOrSorcery, maximum_mana_value: None,
            },
            ability_id, bind_source: false, object_binding: None,
        }], [Operation::CopyStackItem {
            source: np_program_mechanics::artifacts::instruction::StackCopySource::EventSpellCopySource,
            target_mode: np_program_mechanics::artifacts::instruction::StackCopyTargetMode::Retarget,
        }]) => ability_id == &child.id && parent.costs.is_none()
            && matches!(&parent.kind, AbilityKind::Triggered {
                event: TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember,
                    limit: None, intervening: None,
                    timing: EventTiming::SelfCombatDamage {
                        recipient: np_program_mechanics::event_spec::SelfCombatDamageRecipient::Player,
                        opponents_only: false,
                    },
                }),
            }),
        (0, [Operation::ScheduleDelayedTrigger {
            timing: Timing::NextEndStep, ability_id, bind_source: true,
            object_binding: Some(Binding::SmallOwnedDeathArrival),
        }], [Operation::OptionalControlled { optional }]) => {
            ability_id == &child.id && parent.costs.is_none()
                && matches!(&parent.kind, AbilityKind::Triggered { event } if event.is_small_owned_death())
                && optional.actor == np_program_mechanics::artifacts::RecipientRef::Controller
                && matches!(optional.body.as_slice(), [Operation::ApplyDelayedReferredObject {
                    action: Action::ReturnWhileSourcePresent,
                }])
        }
        (0, [Operation::ScheduleDelayedTrigger {
            timing: Timing::NextEndStep, ability_id, bind_source: false,
            object_binding: Some(Binding::SourceDeathArrival),
        }], [Operation::ApplyDelayedReferredObject { action: Action::ReturnDeathArrivalToOwnerHand }]) =>
            ability_id == &child.id && source_zone(ZoneTiming::PutIntoGraveyard, None),
        (0, [Operation::ScheduleDelayedTrigger {
            timing: Timing::NextEndStep, ability_id, bind_source: false,
            object_binding: Some(Binding::ObservedCreatureDeathArrival),
        }], [Operation::ApplyDelayedReferredObject { action }]) => {
            ability_id == &child.id && parent.costs.is_none()
                && *action == Action::ReturnDeathArrivalToOwnerHand
                && matches!(&parent.kind, AbilityKind::Triggered { event } if event.is_observed_death_owner_hand())
        }
        (0, [Operation::ScheduleDelayedTrigger {
            timing: Timing::NextEndStep, ability_id, bind_source: false,
            object_binding: Some(Binding::EquippedCreatureDeathArrival),
        }], [Operation::ApplyDelayedReferredObject { action: Action::ReturnDeathArrivalToOwnerBattlefield }]) => {
            use np_program_mechanics::event_spec::death_observers::{DiesObserverFilter, DiesSubjectFilter};
            ability_id == &child.id && parent.costs.is_none()
                && matches!(&parent.kind, AbilityKind::Triggered {
                    event: TriggerEvent::DiesObserverFiltered {
                        source: SourceRoster::Battlefield, filter, intervening: None,
                    },
                } if *filter == (DiesObserverFilter {
                    subject: DiesSubjectFilter::AttachedToSource,
                    ..DiesObserverFilter::default()
                }))
        }
        (0, [Operation::ScheduleDelayedTrigger {
            timing: Timing::NextEndStep, ability_id, bind_source: false,
            object_binding: Some(Binding::PaidSacrificeArrival),
        }], [Operation::ApplyDelayedReferredObject { action: Action::ReturnSacrificeArrivalToOwnerBattlefield }]) =>
            ability_id == &child.id && matches!(&parent.kind, AbilityKind::Activated { activation }
                if activation.result == ActivationResult::Stack),
        (1, [Operation::GainLife { amount: 2 }, Operation::ScheduleDelayedTrigger {
            timing: Timing::NextEndStep, ability_id, bind_source: true, object_binding: None,
        }], [Operation::MoveSourceToOwnerZone { destination: Zone::Hand, position: None }]) =>
            ability_id == &child.id && matches!(parent.kind,
                AbilityKind::Triggered { event: TriggerEvent::SelfDiscardedByOpponentEffect }),
        (0, [Operation::Sequence { body }], [Operation::UntapControlledCreaturesOnAttack]) =>
            source_zone(ZoneTiming::Enter, Some(InterveningCondition::ControllerOwnMainPhase))
                && matches!(body.as_slice(), [Operation::ScheduleExtraCombat { plan: ExtraCombatPlan {
                    untap: ExtraCombatUntapScope::None, phase_mode: ExtraCombatPhaseMode::CombatAndMainAfterOwnMain,
                    rider: ExtraCombatRider::None,
                }}, Operation::ScheduleDelayedTrigger {
                    timing: Timing::SameTurnNextAttack, ability_id, bind_source: false, object_binding: None,
                }] if ability_id == &child.id),
        _ => false,
    }
}

pub fn granted_spell_trigger(spell: &AbilityDefinition) -> Option<(usize, &np_program_mechanics::artifacts::GrantedAbility)> {
    use np_program_mechanics::artifacts::quantity::AmountExpr;
    use np_program_mechanics::artifacts::recipient::{CompanionGain, LifeBatch};
    use np_program_mechanics::artifacts::{AbilityKind, GrantedAbility, LibraryInstruction, Operation, RecipientRef, TriggerEvent};
    use np_program_mechanics::event_spec::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming};
    use np_game_types::object::Zone;

    if !matches!(spell.kind, AbilityKind::Spell) || spell.has_mode_shape()
        || spell.targets.len() != 1 || !spell.target_groups.is_empty()
    {
        return None;
    }
    let (index, modifier) = match spell.instructions.as_slice() {
        [Operation::ModifyTarget { target: 0, modifier, condition: None }] => (0, modifier),
        [
            Operation::LifeBatch { batch: LifeBatch {
                amount: AmountExpr::Fixed(2), losers: RecipientRef::Controller, gain: CompanionGain::None,
            }},
            Operation::ModifyTarget { target: 0, modifier, condition: None },
        ] if accepts_exact_creature_target(&spell.targets[0])
            && modifier.power == 0 && modifier.toughness == 0 && modifier.keywords.is_empty()
            && modifier.remove_keywords.is_empty() && modifier.protection.is_empty() => (1, modifier),
        _ => return None,
    };
    let [grant @ GrantedAbility::Triggered { ability_id, event, body: Some(body), .. }] =
        modifier.granted_abilities.as_slice() else { return None };
    if body.id != *ability_id || !body.targets.is_empty() || !body.target_groups.is_empty()
        || body.has_mode_shape() || body.costs.is_some()
    {
        return None;
    }
    let AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
        source: SourceRoster::Battlefield,
        cardinality: Cardinality::EachMember, limit: None, intervening: None,
        timing: Timing::Zone {
            transition, subject: SubjectRelation::Source, predicate, token, mana_value_at_most, equipped,
        },
    }) } = &body.kind else { return None };
    let valid = match index {
        0 => event == "creature.dies.self" && *transition == ZoneTiming::Dies
            && matches!(body.instructions.as_slice(), [Operation::Library {
                instruction: LibraryInstruction::RevealUntil {
                    selection: np_program_mechanics::artifacts::RevealUntilSelection::Matching, stop_count: 1, stop_count_expr: None,
                    selected_destination: np_program_mechanics::artifacts::RevealUntilSelectedDestination::Battlefield,
                    entry_tapped: false, remainder_destination: np_program_mechanics::artifacts::LibraryRestDestination::Bottom,
                    remainder_order: np_program_mechanics::artifacts::RemainderOrder::Random, ..
                }
            }]),
        1 => event == "permanent.graveyard.self" && *transition == ZoneTiming::PutIntoGraveyard
            && predicate == &(np_program_mechanics::artifacts::ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() })
            && token.is_none() && mana_value_at_most.is_none() && equipped.is_none()
            && matches!(body.instructions.as_slice(), [Operation::ReturnDeathArrivalTappedToOwner]),
        _ => false,
    };
    valid.then_some((index, grant))
}

pub mod siege;

pub fn secondary_permanent_spell(card: &CardDefinition) -> Option<&AbilityDefinition> {
    let face = card.secondary_face.as_ref()?;
    if card.token || face.card_types.is_empty()
        || face.card_types.iter().any(|ty| matches!(ty, CardType::Instant | CardType::Sorcery | CardType::Land))
    {
        return None;
    }
    let mut spells = face.abilities.iter().filter(|ability| matches!(ability.kind, np_program_mechanics::artifacts::AbilityKind::Spell));
    let spell = spells.next()?;
    let exact_body = match card.layout {
        np_program_mechanics::artifacts::CardLayout::ModalDfc => face.mana_cost.is_some() && face.aura_enchant.is_none() && empty_x_body(spell),
        np_program_mechanics::artifacts::CardLayout::Transform => crate::validation::proved_disturb_aura_spell(card, face),
        _ => false,
    };
    let supported_cost = spell.costs.as_ref().is_none_or(|price| {
        price.extended_mana.as_ref().is_some_and(|extended| !extended.symbols.is_empty())
            && *price == (np_program_mechanics::artifacts::CostSpec {
                x_units: price.x_units,
                extended_mana: price.extended_mana.clone(),
                ..Default::default()
            })
    });
    (spells.next().is_none()
        && spell.id == format!("{}:spell:{}", card.id, face.face_id)
        && exact_body && supported_cost).then_some(spell)
}

fn is_cycling_activation(definition: &AbilityDefinition) -> bool {
    matches!(
        &definition.kind,
        np_program_mechanics::artifacts::AbilityKind::Activated { activation }
            if activation.access == np_program_mechanics::artifacts::ActivationAccess::CyclingHand
    )
}

fn ability_has_scry(
    definition: &AbilityDefinition,
    invalid: &impl Fn(&str) -> ArtifactError,
) -> Result<bool, ArtifactError> {
    let mut matched = false;
    let bodies = std::iter::once(&definition.instructions)
        .chain(definition.modes.iter().map(|mode| &mode.instructions));
    for body in bodies {
        np_program_mechanics::artifacts::instruction_path::visit_instruction_paths(body, |_, operation| {
            matched |= matches!(
                operation,
                np_program_mechanics::artifacts::Operation::Library {
                    instruction: np_program_mechanics::artifacts::library::LibraryInstruction::Scry { count }
                } if *count > 0
            ) || matches!(operation, np_program_mechanics::artifacts::Operation::Library {
                instruction: np_program_mechanics::artifacts::library::LibraryInstruction::ScryAmount { .. }
            });
        })
        .map_err(invalid)?;
    }
    Ok(matched)
}

/// Bind the printed Equip marker to the same face as its sole native owner.
/// Catalog activations carry their one-based line in the canonical key, while
/// older explicit activated slots may use a separate source line.
fn equip_slot_matches(
    card: &CardDefinition,
    slots: &[SourceSlot],
    printed: &SourceSlot,
    secondary: Option<&np_program_mechanics::artifacts::CardFaceDefinition>,
    version: u16,
) -> bool {
    let (abilities, types, subtypes) = secondary.map_or(
        (&card.abilities, &card.card_types, &card.subtypes),
        |face| (&face.abilities, &face.card_types, &face.subtypes),
    );
    let mut owners = abilities.iter().filter(|ab| crate::validation::ordinary_equip(ab));
    let Some(owner) = owners.next() else { return false };
    if owners.next().is_some() || !types.contains(&CardType::Artifact) {
        return false;
    }
    let Some(native) = slots.iter().find(|slot| slot.key == owner.id) else { return false };
    if native.face_id != printed.face_id
        || !matches!(native.representation, SlotRepresentation::Ability { equip: false, .. })
    {
        return false;
    }
    if owner.id.starts_with(&format!("{}:catalog:", card.id)) {
        let Some(line) = printed.source_line else { return false };
        let face = &printed.face_id;
        return (face == "front" || (version >= 6 && DerivativeFace::parse(face).is_none()))
            && printed.key == format!("{}:static:{face}:n{line}", card.id)
            && owner.id == format!("{}:catalog:{face}:ability:ab{line}", card.id)
            && native.source_line.is_none()
            && subtypes.iter().any(|ty| ty.eq_ignore_ascii_case("equipment"))
            && owner.costs.is_none() && owner.target_groups.is_empty() && !owner.has_mode_shape();
    }
    secondary.is_none()
}

fn validate_slot_header<'a>(
    prefix: &str,
    slot: &'a SourceSlot,
    source_keys: &mut BTreeSet<&'a str>,
    version: u16,
    printed_face_verified: bool,
) -> bool {
    slot.key
        .strip_prefix(prefix)
        .is_some_and(|key| {
            if let Some(activation) = key.strip_prefix("ability:")
                && let Some((local, owner)) = activation.split_once(":face:")
            {
                // Only a colliding catalog suffix is qualified. A bare abN
                // may belong to either face, so its owner comes from the
                // face-local native inventory, never from slot order.
                return version == 6 && owner == slot.face_id
                    && local.strip_prefix("ab").is_some_and(|digits| {
                        !digits.is_empty() && digits.bytes().all(|b| b.is_ascii_digit())
                    })
                    && matches!(&slot.representation, SlotRepresentation::Ability { .. });
            }
            !key.is_empty()
        })
        && (is_admitted_slot_face(&slot.face_id, version)
            || (version >= 6 && printed_face_verified))
        && slot.source_line != Some(0)
        && source_keys.insert(slot.key.as_str())
}

fn empty_x_body(ability: &AbilityDefinition) -> bool {
    ability.targets.is_empty() && empty_spell_body_without_targets(ability)
}

fn empty_spell_body_without_targets(ability: &AbilityDefinition) -> bool {
    ability.target_groups.is_empty()
        && ability.instructions.is_empty()
        && ability.modes.is_empty()
        && ability.mode_count.is_none()
        && ability.min_modes.is_none()
        && ability.max_modes.is_none()
        && !ability.allow_repeat_modes
}

fn printed_x_source_kind(card: &CardDefinition, ability: &AbilityDefinition) -> Option<&'static str> {
    use np_program_mechanics::artifacts::library::LibraryInstruction;
    use np_program_mechanics::artifacts::quantity::{AmountArithmetic, AmountExpr, BoundAmountRef};
    use np_program_mechanics::artifacts::{AbilityKind, CounterKind, EntryRule, ObjectPredicate, Operation, TargetRequirement, TriggerEvent};
    use np_game_types::object::Zone;
    if ability.costs.is_some() || ability.has_mode_shape() || !ability.target_groups.is_empty() {
        return None;
    }
    match (&ability.kind, ability.instructions.as_slice(), ability.targets.as_slice()) {
        (AbilityKind::Entry { rule }, [], [])
            if card.aura_enchant.is_none() && matches!(rule,
                EntryRule::DynamicCounters { amount: AmountExpr::Captured(BoundAmountRef::AnnouncedX),
                    coefficient: 1, offset: 0, .. }
                | EntryRule::Sunburst { counter: CounterKind::Charge }
                | EntryRule::MeasuredCounters { measure: np_program_mechanics::artifacts::entry::EntryCounterMeasure::ManaSpent }
            ) => Some("static"),
        (AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield },
            [Operation::DamageAmount { amount: AmountExpr::Captured(BoundAmountRef::SourceEntryX), target: 0 }],
            [TargetRequirement::AnyTarget | TargetRequirement::OpponentPlayer])
            if card.aura_enchant.is_none() => Some("trigger"),
        (AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield },
            [Operation::CounterEnchantedPermanentByEntryX], [])
            if card.aura_enchant.is_some() => Some("trigger"),
        (AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield },
            [Operation::DrawAmount { amount: AmountExpr::Captured(BoundAmountRef::SourceEntryX) }
                | Operation::Library { instruction: LibraryInstruction::ExileAmountAndPermit {
                    amount: AmountExpr::Captured(BoundAmountRef::SourceEntryX),
                }}
                | Operation::CreateTokenAmount {
                    amount: AmountExpr::Captured(BoundAmountRef::SourceEntryX),
                    recipient: None, tapped: false, attacking: false, cleanup: None, ..
                }
                | Operation::CreateTokenDynamicPT {
                    amount: AmountExpr::Fixed(1),
                    power_expr: Some(AmountExpr::Captured(BoundAmountRef::SourceEntryX)),
                    toughness_expr: Some(AmountExpr::Captured(BoundAmountRef::SourceEntryX)),
                    recipient: None, tapped: false, attacking: false, cleanup: None, ..
                }
            ], [])
            if card.aura_enchant.is_none() => Some("trigger"),
        (AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield },
            [cohort @ Operation::EntryXTokenCohort { body }], [])
            if card.aura_enchant.is_none() && cohort.validate().is_ok()
                && body.iter().enumerate().all(|(index, child)| {
                    use np_program_mechanics::artifacts::instruction_path::{InstructionBranch, InstructionPath};
                    InstructionPath::flat(0)
                        .and_then(|path| path.child(InstructionBranch::Sequence, index))
                        .and_then(|path| np_program_mechanics::artifacts::derivative_address::derivative_id(&ability.id, &path).ok())
                        .is_some_and(|expected| child.token_definition() == Some(&expected))
                }) => Some("trigger"),
        (AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield },
            [Operation::ModifySelectionDynamic {
                amount: AmountExpr::Adjusted { expr, arithmetic }, predicate, keywords,
            }], [])
            if card.aura_enchant.is_none()
                && keywords.is_empty()
                && expr.as_ref() == &AmountExpr::Captured(BoundAmountRef::SourceEntryX)
                && *arithmetic == (AmountArithmetic { multiplier: -1, ..AmountArithmetic::default() })
                && *predicate == (ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature],
                    ..ObjectPredicate::default()
                }) => Some("trigger"),
        _ => None,
    }
}

fn verifies_discard_squad(ability: &AbilityDefinition, spell: &AbilityDefinition) -> bool {
    use np_program_mechanics::event_spec::{Cardinality, SourceRoster, Timing};
    use np_program_mechanics::artifacts::cost::{CostSlotId, PaidEntryCopyCostSpec, PaidEntryCopyKeyword, RepeatableAddon};
    use np_program_mechanics::artifacts::instruction::CopySpecOrigin;
    use np_program_mechanics::artifacts::quantity::{AmountExpr, BoundAmountRef};
    use np_program_mechanics::artifacts::{AbilityKind, CostSpec, ManaCost, Operation, TriggerEvent};
    let slot = CostSlotId(0);
    matches!(&ability.kind, AbilityKind::Triggered { event: TriggerEvent::Subscription(sub) }
        if sub.source == SourceRoster::Battlefield && sub.cardinality == Cardinality::EachMember
            && sub.limit.is_none() && sub.intervening.is_none()
            && matches!(&sub.timing, Timing::PaidEntryCopyEntry { instance_id } if *instance_id == ability.id))
        && !ability.has_mode_shape() && ability.costs.is_none()
        && ability.targets.is_empty() && ability.target_groups.is_empty()
        && matches!(ability.instructions.as_slice(), [Operation::CreateTokenCopy {
            target: 0, amount: AmountExpr::Captured(BoundAmountRef::PaidEntryCopyCount),
            recipient: None, tapped: false, attacking: false, cleanup: None,
            origin: CopySpecOrigin::Source, copy_exception: None, temporary_keywords, keyword_duration: None,
        }] if temporary_keywords.is_empty())
        && matches!(spell.kind, AbilityKind::Spell) && empty_x_body(spell)
        && spell.costs.as_ref() == Some(&CostSpec {
            addons: vec![RepeatableAddon { slot, mana: ManaCost { generic: 1, colored: [0; 6] } }],
            paid_entry_copy: Some(PaidEntryCopyCostSpec {
                instance_id: ability.id.clone(), keyword: PaidEntryCopyKeyword::SquadWithDiscard, slot,
            }),
            ..CostSpec::default()
        })
}

pub fn is_life_total_stat_definition(
    ability: &AbilityDefinition,
    characteristic: np_program_mechanics::artifacts::EffectiveStat,
) -> bool {
    use np_program_mechanics::artifacts::quantity::{QueryDomain, QueryQuantity, QueryReduction};
    matches!(&ability.kind, np_program_mechanics::artifacts::AbilityKind::StatDefinition { definition }
        if definition.characteristic == characteristic && definition.offset == 0
            && definition.quantity == (QueryQuantity {
                domain: QueryDomain::ControllerLifeTotal,
                predicate: np_program_mechanics::artifacts::ObjectPredicate::default(),
                reduction: QueryReduction::Count,
            }))
}

fn is_depletion_mana_ability(ability: &AbilityDefinition, version: u16) -> bool {
    use np_program_mechanics::artifacts::activation::ActivationResult;
    use np_program_mechanics::artifacts::activation_requirements::ManaAftermath;
    use np_program_mechanics::artifacts::{AbilityKind, CounterKind};
    matches!(&ability.kind, AbilityKind::Activated { activation }
        if activation.requirements.mana_aftermath
            == Some(ManaAftermath::SacrificeWhenCounterEmpty(CounterKind::Depletion))
            && matches!(activation.result, ActivationResult::Mana(_))
            && activation.validate_for_version(None, version).is_ok())
        && ability.costs.is_none()
        && !ability.has_mode_shape()
        && ability.targets.is_empty() && ability.target_groups.is_empty()
        && ability.instructions.is_empty()
}

fn is_enchanted_equipment_scope(ability: &AbilityDefinition) -> bool {
    use np_program_mechanics::artifacts::AbilityKind;
    use np_program_mechanics::artifacts::continuous::RecipientBinding;
    let is_equipment_binding = |modifier: &np_program_mechanics::artifacts::ContinuousModifier| {
        matches!(modifier.recipients, RecipientBinding::EnchantedEquipmentBearer { .. })
    };
    match &ability.kind {
        AbilityKind::Continuous { modifier } => is_equipment_binding(modifier),
        AbilityKind::QualifiedContinuous { modifier }
        | AbilityKind::GraveyardContinuous { modifier } => is_equipment_binding(&modifier.base),
        AbilityKind::QualifiedContinuousGroup { modifiers } =>
            modifiers.iter().any(|modifier| is_equipment_binding(&modifier.base)),
        _ => false,
    }
}

pub fn enchanted_equipment_static_modifier<'a>(
    card: &CardDefinition,
    parent: &'a AbilityDefinition,
    face: &str,
    line: u32,
    version: u16,
) -> Option<&'a np_program_mechanics::artifacts::ContinuousModifier> {
    use np_program_mechanics::artifacts::continuous::RecipientBinding;
    let np_program_mechanics::artifacts::AbilityKind::Continuous { modifier } = &parent.kind else { return None };
    if version != 6 || line == 0 || face != "front"
        || card.layout != np_program_mechanics::artifacts::CardLayout::Single || card.secondary_face.is_some() || card.token
        || !card.has_type(CardType::Enchantment)
        || !card.subtypes.iter().any(|kind| kind.eq_ignore_ascii_case("aura"))
        || card.aura_enchant.as_ref().is_none_or(|enchant| enchant.predicate.is_none() || enchant.player.is_some())
        || parent.id != format!("{}:static:{face}:n{line}", card.id)
        || !parent.has_empty_body() || !parent.targets.is_empty() || !parent.target_groups.is_empty()
        || parent.costs.is_some() || parent.has_mode_shape()
        || !matches!(modifier.recipients, RecipientBinding::EnchantedEquipmentBearer { .. })
        || modifier.validate().is_err()
    {
        return None;
    }
    Some(modifier)
}

impl CardSlots {
    fn verify(&self, card: &CardDefinition, wire: &Value, version: u16) -> Result<(), ArtifactError> {
        let invalid = |reason: &str| ArtifactError::new(format!("{}: {reason}", card.id));
        if self.oracle_id != card.id
            || self.card_program_fingerprint != card.source.card_program_fingerprint
            || !canonical_hex(&self.stock_preflight_program_fingerprint, 64)
        {
            return Err(invalid("source-slot card or checked program differs"));
        }
        let mut represented = BTreeSet::new();
        let mut room_marker = false;
        let mut source_keys = BTreeSet::new();
        let mut printed_x = None;
        let mut printed_special_spells = BTreeSet::new();
        let mut repeatable_spell = None;
        let mut replicate_price_spell = None;
        let mut paid_entry_price_spell = None;
        let mut discard_squad = false;
        let mut permanent_gift = false;
        let mut conspire_sources = BTreeSet::new();
        let mut keywords = BTreeSet::new();
        let mut enchant = None;
        let mut secondary_enchant = None;
        let mut equip = [false; 2];
        let mut kicker = None;
        let mut bargain = None;
        let mut bargain_reduction = None;
        let mut per_target_price = None;
        let mut cycling_catalog = BTreeSet::new();
        let raw_abilities = wire["abilities"]
            .as_array()
            .ok_or_else(|| invalid("missing original native ability wire"))?;
        if wire["id"].as_str() != Some(card.id.as_str())
            || raw_abilities.len() != card.abilities.len()
            || raw_abilities
                .iter()
                .zip(&card.abilities)
                .any(|(raw, ability)| raw["id"].as_str() != Some(ability.id.as_str()))
        {
            return Err(invalid("original wire and typed ability positions differ"));
        }
        let by_id: BTreeMap<_, _> = card
            .abilities
            .iter()
            .zip(raw_abilities)
            .map(|(ability, raw)| (ability.id.as_str(), (ability, raw)))
            .collect();
        let primary_face = primary_slot_face(card, version)?;
        let secondary = card.secondary_face.as_ref();
        let mut secondary_keywords = BTreeSet::new();
        let mut secondary_by_id = BTreeMap::new();
        if by_id.len() != card.abilities.len() {
            return Err(invalid("duplicate native primary ability id"));
        }
        if let Some(face) = secondary {
            let raw_face = &wire["secondary_face"];
            let raw = raw_face["abilities"].as_array()
                .ok_or_else(|| invalid("missing original secondary ability wire"))?;
            if version < 6 || raw_face["face_id"].as_str() != Some(face.face_id.as_str())
                || raw_face["name"].as_str() != Some(face.name.as_str())
                || raw.len() != face.abilities.len()
            {
                return Err(invalid("original secondary face differs from its typed definition"));
            }
            for (ability, wire_ability) in face.abilities.iter().zip(raw) {
                let id = ability.id.as_str();
                if wire_ability["id"].as_str() != Some(id) || by_id.contains_key(id)
                    || secondary_by_id.insert(id, (ability, wire_ability)).is_some()
                {
                    return Err(invalid("secondary ability id is misplaced or duplicated"));
                }
            }
        } else if !wire["secondary_face"].is_null() {
            return Err(invalid("unexpected secondary face wire"));
        }
        let prefix = format!("{}:", card.id);
        let declared_price = |ability: &AbilityDefinition| {
            let mut cost = ability.costs.clone();
            if self.slots.iter().any(|slot| matches!(&slot.representation,
                SlotRepresentation::PrintedSpecialMana { spell, .. } if spell == &ability.id))
                && let Some(price) = &mut cost
            {
                // The marker is separately authenticated in this verifier.
                price.extended_mana = None;
                if *price == np_program_mechanics::artifacts::CostSpec::default() {
                    return None;
                }
            }
            cost
        };
        for slot in self.slots.iter().filter(|slot| slot.key.ends_with(":attached-goad")) {
            if !valid_attached_goad_pair(card, &self.slots, slot, version) {
                return Err(invalid("attached goad differs from its source modifier"));
            }
        }
        for slot in &self.slots {
            let secondary_owner = secondary.filter(|face| slot.face_id == face.face_id);
            let on_secondary = secondary_owner.is_some();
            if !on_secondary && slot.face_id != primary_face {
                return Err(invalid("source slot names a foreign face"));
            }
            if !validate_slot_header(&prefix, slot, &mut source_keys, version, secondary.is_some()) {
                return Err(invalid("invalid or duplicate stock source slot"));
            }
            if on_secondary && !matches!(&slot.representation,
                SlotRepresentation::Ability { .. }
                    | SlotRepresentation::TokenGrantedTrigger { .. }
                    | SlotRepresentation::DerivativeAbility { .. }
                    | SlotRepresentation::DerivedStat { .. }
                    | SlotRepresentation::SecondaryPermanentSpell { .. }
                    | SlotRepresentation::PrintedSpecialMana { .. }
                    | SlotRepresentation::AuraEnchant
                    | SlotRepresentation::PrintedKeywords { .. })
            {
                return Err(invalid("unsupported secondary source representation"));
            }
            let keywords = if on_secondary { &mut secondary_keywords } else { &mut keywords };
            match &slot.representation {
                SlotRepresentation::PrintedSpecialMana { spell, ordinary, x_units, extended, spell_wire_sha256 } => {
                    let face_abilities = if on_secondary { &secondary_by_id } else { &by_id };
                    let (native, raw) = face_abilities.get(spell.as_str())
                        .ok_or_else(|| invalid("printed mana lost its same-face ordinary spell"))?;
                    let mana = secondary_owner.map_or(card.mana_cost, |face| face.mana_cost);
                    if version != 6 || card.token || slot.source_line.is_some()
                        || slot.key != format!("{prefix}printed-mana:{}", slot.face_id)
                        || !printed_special_spells.insert(spell.as_str())
                        || native.kind != np_program_mechanics::artifacts::AbilityKind::Spell
                        || mana != Some(*ordinary) || extended.symbols.is_empty() || extended.x_count != 0
                        || extended.validate().is_err()
                        || !native.costs.as_ref().is_some_and(|price| price.x_units == *x_units
                            && price.extended_mana.as_ref() == Some(extended))
                        || fingerprint(raw, "")? != *spell_wire_sha256
                    {
                        return Err(invalid("printed mana differs from its face, symbols, or executable price"));
                    }
                }
                SlotRepresentation::PrintedXEntry {
                    printed_mana, x_units, wire_sha256, spell_wire_sha256,
                } => {
                    let line = slot.source_line.ok_or_else(|| invalid("printed X entry lacks a source line"))?;
                    let spell_id = format!("{}:spell:front", card.id);
                    let (entry, raw_entry) = by_id.get(slot.key.as_str())
                        .ok_or_else(|| invalid("printed X entry lacks its exact ability"))?;
                    let (spell, raw_spell) = by_id.get(spell_id.as_str())
                        .ok_or_else(|| invalid("printed X entry lacks its synthesized spell"))?;
                    let exact_spell_targets = match &card.aura_enchant {
                        Some(enchant) => spell.targets == [enchant.target_requirement()],
                        None => spell.targets.is_empty(),
                    };
                    if version < 6 || !self.implicit_permanent_spell || printed_x.is_some()
                        || card.token || card.layout != np_program_mechanics::artifacts::CardLayout::Single
                        || card.secondary_face.is_some() || slot.face_id != "front"
                        || !printed_x_source_kind(card, entry).is_some_and(|kind|
                            slot.key == format!("{prefix}{kind}:front:n{line}"))
                        || card.mana_cost != Some(*printed_mana) || *x_units == 0
                        || !matches!(&spell.kind, np_program_mechanics::artifacts::AbilityKind::Spell)
                        || !empty_spell_body_without_targets(spell) || !exact_spell_targets
                        || declared_price(spell).as_ref() != Some(&np_program_mechanics::artifacts::CostSpec {
                            x_units: *x_units,
                            ..np_program_mechanics::artifacts::CostSpec::default()
                        })
                        || fingerprint(raw_entry, "")? != *wire_sha256
                        || fingerprint(raw_spell, "")? != *spell_wire_sha256
                    {
                        return Err(invalid("printed X entry or synthesized spell differs from source"));
                    }
                    printed_x = Some(*x_units);
                    represented.insert(slot.key.as_str());
                }
                SlotRepresentation::StaticComposition { composition, wire_sha256 } => {
                    let line = slot.source_line.ok_or_else(|| invalid("static composition lacks a source line"))?;
                    let members = static_composition_members(
                        card, &slot.key, &slot.face_id, line, *composition, version,
                    ).ok_or_else(|| invalid("static composition differs from its exact typed source"))?;
                    if members.len() != wire_sha256.len() {
                        return Err(invalid("static composition digest inventory differs"));
                    }
                    for (member, digest) in members.into_iter().zip(wire_sha256) {
                        let (_, raw) = by_id.get(member.id.as_str())
                            .ok_or_else(|| invalid("static composition lacks original member wire"))?;
                        if fingerprint(raw, "")? != *digest || !represented.insert(member.id.as_str()) {
                            return Err(invalid("static composition member is duplicated or its wire differs"));
                        }
                    }
                }
                SlotRepresentation::Ability {
                    keywords: values,
                    equip: slot_equip,
                    scry,
                    cycling,
                    wire_sha256,
                } => {
                    let owned = if on_secondary { &secondary_by_id } else { &by_id };
                    let (definition, raw) = owned
                        .get(slot.key.as_str())
                        .ok_or_else(|| invalid("source slot lacks its exact native ability"))?;
                    if matches!(definition.kind, np_program_mechanics::artifacts::AbilityKind::Triggered {
                        event: np_program_mechanics::artifacts::TriggerEvent::EncodedCombatDamage,
                    }) && (on_secondary || !slot.source_line.is_some_and(|line|
                        slot.key == format!("{}:static:{}:n{line}", card.id, primary_face)))
                    {
                        return Err(invalid("Cipher trigger must bind its exact exile static source slot"));
                    }
                    let evoke_entry = matches!(&definition.kind, np_program_mechanics::artifacts::AbilityKind::Triggered { event }
                        if event.subscriptions().iter().any(|subscription|
                            subscription.intervening == Some(np_program_mechanics::event_spec::InterveningCondition::SourceEvoked)))
                        || definition.instructions.contains(&np_program_mechanics::artifacts::Operation::SacrificeSourceByCurrentController);
                    if is_static_composition_child(&slot.key, &card.id) || evoke_entry {
                        return Err(invalid("derived static component requires its composition source slot"));
                    }
                    use np_game_types::object::ExileLinkLifetime;
                    match definition.instructions.as_slice() {
                        [np_program_mechanics::artifacts::Operation::ChooseChampionExile { pair, .. }]
                        | [np_program_mechanics::artifacts::Operation::ReturnLinkedExiled {
                            lifetime: ExileLinkLifetime::Champion { pair }, ..
                        }] if slot.face_id != "front" || slot.source_line != Some(pair.line()) => {
                            return Err(invalid("Champion trigger source differs from its paired printed line"));
                        }
                        _ => {}
                    }
                    // The issuer hashes this exact JSON. Typed serde may expand omitted defaults.
                    if fingerprint(raw, "")? != *wire_sha256 || *slot_equip {
                        return Err(invalid(
                            "native ability wire differs from its audited source slot",
                        ));
                    }
                    if *cycling != is_cycling_activation(definition) {
                        return Err(invalid(
                            "printed Cycling source slot differs from its admitted activation",
                        ));
                    }
                    if *scry && !ability_has_scry(definition, &invalid)? {
                        return Err(invalid(
                            "printed Scry source slot lacks its admitted instruction",
                        ));
                    }
                    represented.insert(slot.key.as_str());
                    keywords.extend(values);
                }
                SlotRepresentation::LevelerBandKeywords { owner, band, keywords, wire_sha256 } => {
                    let fail = || invalid("leveler keyword lacks its exact band source");
                    let line = slot.source_line.ok_or_else(fail)?;
                    let (native, raw) = *by_id.get(owner.as_str()).ok_or_else(fail)?;
                    let np_program_mechanics::artifacts::AbilityKind::QualifiedContinuous { modifier } = &native.kind
                        else { return Err(fail()) };
                    let scoped = modifier.leveler_bands.as_ref().and_then(|leveler| {
                        leveler.bands.get(usize::from(*band))
                    }).ok_or_else(fail)?;
                    if version != 6 || on_secondary || slot.face_id != "front" || card.token
                        || slot.key != format!("{prefix}static:front:n{line}")
                        || keywords.is_empty() || keywords != &scoped.keywords
                        || !scoped.semantic_keys.contains(&slot.key)
                        || by_id.contains_key(slot.key.as_str())
                        || fingerprint(raw, "")? != *wire_sha256
                        || !self.slots.iter().any(|source| source.key == *owner
                            && source.face_id == slot.face_id
                            && source.source_line.is_some_and(|source_line| source_line < line)
                            && matches!(source.representation, SlotRepresentation::Ability { .. }))
                    {
                        return Err(fail());
                    }
                }
                SlotRepresentation::StationSymbolKeywords { owner, minimum, keywords, wire_sha256 } => {
                    let fail = || invalid("Station keywords differ from their exact threshold or activation");
                    let line = slot.source_line.ok_or_else(fail)?;
                    let (native, owner_line, activation, activation_line, symbol) =
                        station_keyword_members(card, &slot.key, &slot.face_id, line, version)
                            .ok_or_else(fail)?;
                    let (_, raw) = *by_id.get(native.id.as_str()).ok_or_else(fail)?;
                    let has_native_slot = |ability: &AbilityDefinition, line: u32| {
                        self.slots.iter().any(|source| source.key == ability.id
                            && source.face_id == slot.face_id && source.source_line == Some(line)
                            && matches!(&source.representation, SlotRepresentation::Ability { .. }))
                    };
                    if owner != &native.id || *minimum != symbol.minimum || keywords != &symbol.keywords
                        || fingerprint(raw, "")? != *wire_sha256
                        || !has_native_slot(native, owner_line)
                        || !has_native_slot(activation, activation_line)
                    {
                        return Err(fail());
                    }
                }
                SlotRepresentation::PrintedKeywords {
                    keywords: values,
                    equip: slot_equip,
                } => {
                    if secondary.is_some() && !slot.key.starts_with(
                        &format!("{}:static:{}:", card.id, slot.face_id))
                    {
                        return Err(invalid("printed keywords lost their owning face"));
                    }
                    if values.is_empty() && !slot_equip {
                        return Err(invalid("empty printed keyword source slot"));
                    }
                    if *slot_equip && (!equip_slot_matches(card, &self.slots, slot, secondary_owner, version)
                        || (slot.face_id != "front" && !values.is_empty()))
                    {
                        return Err(invalid("printed Equip slot differs from its native activation"));
                    }
                    if *slot_equip && std::mem::replace(&mut equip[usize::from(on_secondary)], true) {
                        return Err(invalid("duplicate printed Equip source slot"));
                    }
                    keywords.extend(values);
                }
                SlotRepresentation::AuraEnchant => {
                    let owner = if let Some(face) = secondary_owner {
                        let line = slot.source_line.ok_or_else(|| invalid("secondary Enchant lacks its source line"))?;
                        if version != 6 || !crate::validation::proved_disturb_aura_spell(card, face)
                            || slot.key != format!("{prefix}static:{}:n{line}", face.face_id)
                            || !face.aura_enchant.as_ref().is_some_and(|enchant| enchant.ability == slot.key
                                && enchant.validate_for_pack(&card.id, version).is_ok())
                        {
                            return Err(invalid("secondary Enchant lacks its exact Disturb Aura source"));
                        }
                        &mut secondary_enchant
                    } else {
                        &mut enchant
                    };
                    if owner.replace(slot.key.as_str()).is_some() {
                        return Err(invalid("duplicate Enchant source slot"));
                    }
                }
                SlotRepresentation::TokenGrantedTrigger { parent, token, amount, wire_sha256 } => {
                    let Some(line) = slot.source_line else {
                        return Err(invalid("token trigger lacks its creator's source line"));
                    };
                    let Some((creator, _)) = secondary_by_id.get(parent.as_str()) else {
                        return Err(invalid("token trigger lacks its face-local creator"));
                    };
                    if version != 6 || !on_secondary || card.token
                        || slot.key != format!("{}:trigger:{}:n{line}:granted:token:1", card.id, slot.face_id)
                        || by_id.contains_key(slot.key.as_str()) || secondary_by_id.contains_key(slot.key.as_str())
                        || !matches!(amount, 1 | 2 | 4) || !canonical_hex(wire_sha256, 64)
                        || !matches!(creator.kind, np_program_mechanics::artifacts::AbilityKind::Activated { .. })
                        || !matches!(creator.instructions.as_slice(),
                            [np_program_mechanics::artifacts::Operation::CreateToken { token: id, count: 1, .. }] if id == token)
                        || !self.slots.iter().any(|other| other.key == *parent
                            && other.face_id == slot.face_id && other.source_line == slot.source_line
                            && matches!(other.representation, SlotRepresentation::Ability { .. }))
                    {
                        return Err(invalid("token trigger differs from its exact activation source"));
                    }
                }
                SlotRepresentation::DerivativeAbility { parent, token, child, wire_sha256 } => {
                    let Some(line) = slot.source_line else {
                        return Err(invalid("derivative ability lacks its printed source line"));
                    };
                    let abilities = if on_secondary { &secondary_by_id } else { &by_id };
                    let Some((creator, _)) = abilities.get(parent.as_str()) else {
                        return Err(invalid("derivative ability lacks its face-local creator"));
                    };
                    let creation = self.slots.iter().find(|other| other.key == *parent
                        && other.face_id == slot.face_id
                        && matches!(other.representation, SlotRepresentation::Ability { .. }));
                    if version != 6 || card.token
                        || slot.key != format!("{}:{}", card.id, child.source_ability_id(&slot.face_id, line))
                        || by_id.contains_key(slot.key.as_str()) || secondary_by_id.contains_key(slot.key.as_str())
                        || !canonical_hex(wire_sha256, 64) || child.creator_root(creator, token).is_none()
                        || (matches!(creator.kind, np_program_mechanics::artifacts::AbilityKind::Triggered {
                                event: np_program_mechanics::artifacts::TriggerEvent::SelfRoomUnlocked { .. },
                            }) && !room_token_creator_on_own_face(card, creator, &slot.face_id))
                        || !creation.and_then(|other| other.source_line)
                            .is_some_and(|parent_line| if child.is_role() {
                                match DerivativeAbilityKind::role_creator_address(creator, token) {
                                    Some((Some(mode), _)) => u32::try_from(mode).ok()
                                        .and_then(|mode| parent_line.checked_add(mode))
                                        .and_then(|line| line.checked_add(1)) == Some(line),
                                    Some((None, 1)) if creator.has_optional_wicked_role_host()
                                        || matches!(creator.instructions.first(), Some(np_program_mechanics::artifacts::Operation::GainControlAnnouncedCreatures)) =>
                                        parent_line.checked_add(1) == Some(line),
                                    Some((None, _)) => line == parent_line,
                                    None => false,
                                }
                            } else {
                                child.parent_line_matches_derivative(creator, token, parent_line, line)
                            })
                    {
                        return Err(invalid("derivative ability differs from its exact creator source"));
                    }
                }
                SlotRepresentation::IntrinsicSiegeDefeat {
                    defense_entry, printed_defense, reverse_spell, trigger_wire_sha256, spell_wire_sha256,
                } => {
                    let fail = || invalid("Siege defeat differs from its defense entry or exact reverse spell");
                    let (defense, trigger, spell, amount) =
                        siege::source_members(card, primary_face, version).ok_or_else(fail)?;
                    let (_, raw_trigger) = by_id.get(trigger.id.as_str()).ok_or_else(fail)?;
                    let (_, raw_spell) = secondary_by_id.get(spell.id.as_str()).ok_or_else(fail)?;
                    if on_secondary || slot.source_line.is_some() || slot.key != trigger.id
                        || *defense_entry != defense.id || *printed_defense != amount || *reverse_spell != spell.id
                        || !self.slots.iter().any(|source| source.key == defense.id
                            && source.face_id == primary_face && source.source_line.is_some()
                            && matches!(source.representation, SlotRepresentation::Ability { .. }))
                        || !represented.insert(trigger.id.as_str()) || !represented.insert(spell.id.as_str())
                        || fingerprint(raw_trigger, "")? != *trigger_wire_sha256
                        || fingerprint(raw_spell, "")? != *spell_wire_sha256
                    {
                        return Err(fail());
                    }
                }
                SlotRepresentation::SecondaryPermanentSpell { wire_sha256 } => {
                    let (typed, raw) = secondary_by_id.get(slot.key.as_str())
                        .ok_or_else(|| invalid("missing secondary permanent spell wire"))?;
                    let exact = secondary_permanent_spell(card)
                        .is_some_and(|expected| std::ptr::eq(expected, *typed));
                    if version != 6 || !on_secondary || slot.source_line.is_some() || !exact
                        || declared_price(typed).is_some_and(|price| price != (np_program_mechanics::artifacts::CostSpec {
                            x_units: price.x_units, ..Default::default()
                        }))
                        || !represented.insert(slot.key.as_str())
                        || fingerprint(raw, "")? != *wire_sha256
                    {
                        return Err(invalid("secondary permanent spell differs from its selected face"));
                    }
                }
                SlotRepresentation::EnchantedEquipmentStatic { parent, wire_sha256 } => {
                    let line = slot.source_line.ok_or_else(|| invalid("Equipment static lacks its source line"))?;
                    let (ability, raw) = by_id.get(parent.as_str())
                        .ok_or_else(|| invalid("Equipment static lacks its checked Aura grant"))?;
                    let native = raw.pointer("/kind/modifier")
                        .filter(|value| !value.is_null())
                        .ok_or_else(|| invalid("Equipment static lacks its original native modifier"))?;
                    if enchanted_equipment_static_modifier(card, ability, &slot.face_id, line, version).is_none()
                        || slot.key != format!("{prefix}static:granted:{}:n{line}", slot.face_id)
                        || by_id.contains_key(slot.key.as_str()) || secondary_by_id.contains_key(slot.key.as_str())
                        || !self.slots.iter().any(|owner| owner.key == *parent
                            && owner.face_id == slot.face_id && owner.source_line == slot.source_line
                            && matches!(owner.representation, SlotRepresentation::Ability { .. }))
                        || fingerprint(native, "")? != *wire_sha256
                    {
                        return Err(invalid("Equipment static differs from its exact Aura grant"));
                    }
                }
                SlotRepresentation::SpellGrantedBounceActivation { parent, wire_sha256 } => {
                    let fail = || invalid("temporary bounce differs from its exact resolving spell grant");
                    let (spell, raw) = by_id.get(parent.as_str()).ok_or_else(fail)?;
                    let child = np_program_mechanics::artifacts::temporary_activation::bound_bounce(spell).ok_or_else(fail)?;
                    let line = slot.source_line.ok_or_else(fail)?;
                    let wire = raw.pointer("/instructions/0").ok_or_else(fail)?;
                    if version != 6 || slot.face_id != "front" || primary_face != "front"
                        || card.layout != np_program_mechanics::artifacts::CardLayout::Single
                        || *parent != format!("{prefix}spell:front")
                        || slot.key != child.id || slot.key != format!("{prefix}ability:granted:front:n{line}")
                        || by_id.contains_key(slot.key.as_str())
                        || !self.slots.iter().any(|source| source.key == *parent
                            && source.face_id == slot.face_id && source.source_line == Some(line)
                            && matches!(source.representation, SlotRepresentation::Ability { .. }))
                        || fingerprint(wire, "")? != *wire_sha256
                    { return Err(fail()); }
                }
                SlotRepresentation::SpellGrantedLandMana { parent, wire_sha256 } => {
                    let (spell, raw) = by_id.get(parent.as_str())
                        .ok_or_else(|| invalid("temporary land mana lacks its parent spell"))?;
                    let line = slot.source_line.ok_or_else(|| invalid("temporary land mana lacks a source line"))?;
                    if version != 6 || slot.face_id != "front" || primary_face != "front"
                        || card.layout != np_program_mechanics::artifacts::CardLayout::Single
                        || *parent != format!("{prefix}spell:front")
                        || slot.key != format!("{prefix}ability:granted:front:n{line}")
                        || by_id.contains_key(slot.key.as_str())
                        || !matches!(spell.kind, np_program_mechanics::artifacts::AbilityKind::Spell)
                        || !matches!(spell.instructions.as_slice(), [np_program_mechanics::artifacts::Operation::GrantTemporaryLandMana { .. }])
                        || !spell.targets.is_empty() || !spell.target_groups.is_empty() || spell.has_mode_shape()
                        || !self.slots.iter().any(|source| source.key == *parent
                            && source.face_id == slot.face_id && source.source_line == Some(line)
                            && matches!(source.representation, SlotRepresentation::Ability { .. }))
                        || raw.pointer("/instructions/0").is_none_or(Value::is_null)
                        || fingerprint(&raw["instructions"][0], "")? != *wire_sha256
                    {
                        return Err(invalid("temporary land mana differs from its exact resolving spell grant"));
                    }
                }
                SlotRepresentation::SpellGrantedTrigger { parent, wire_sha256 } => {
                    let (spell, raw) = by_id.get(parent.as_str())
                        .ok_or_else(|| invalid("granted trigger lacks its parent spell"))?;
                    let Some((index, np_program_mechanics::artifacts::GrantedAbility::Triggered { ability_id, .. })) =
                        granted_spell_trigger(spell) else {
                        return Err(invalid("granted trigger lacks its embedded executable body"));
                    };
                    let line = slot.source_line.ok_or_else(|| invalid("granted trigger lacks a source line"))?;
                    let fragment = raw.pointer(&format!("/instructions/{index}/modifier/granted_abilities/0"))
                        .ok_or_else(|| invalid("missing original granted trigger wire"))?;
                    if version != 6 || slot.face_id != primary_face
                        || (index == 0 && slot.face_id != "front")
                        || *parent != format!("{}:spell:{}", card.id, slot.face_id)
                        || *ability_id != format!("trigger:{}:n{line}:granted", slot.face_id)
                        || slot.key != format!("{}:{ability_id}", card.id)
                        || by_id.contains_key(slot.key.as_str())
                        || !self.slots.iter().any(|s| s.key == *parent && s.face_id == slot.face_id
                            && s.source_line == slot.source_line
                            && matches!(s.representation, SlotRepresentation::Ability { .. }))
                        || fingerprint(fragment, "")? != *wire_sha256
                    {
                        return Err(invalid("granted source differs from its exact spell fragment"));
                    }
                }
                SlotRepresentation::CastCost { ability, price } => {
                    if kicker.replace(ability.as_str()).is_some()
                        || !by_id.get(ability.as_str()).is_some_and(|(definition, _)| {
                            matches!(definition.kind, np_program_mechanics::artifacts::AbilityKind::Spell)
                                && definition.costs.as_ref().and_then(|cost| cost.kicker)
                                    == Some(*price)
                        })
                    {
                        return Err(invalid("cast cost source lacks its linked resolving spell"));
                    }
                }
                SlotRepresentation::ConspireCost { spell_wire_sha256 } => {
                    let line = slot.source_line.ok_or_else(|| invalid("Conspire lacks its source line"))?;
                    let spell_id = format!("{prefix}spell:front");
                    let (spell, raw) = by_id.get(spell_id.as_str())
                        .ok_or_else(|| invalid("Conspire lacks its original spell"))?;
                    if version != 6 || card.token || card.layout != np_program_mechanics::artifacts::CardLayout::Single
                        || slot.face_id != "front" || slot.key != format!("{prefix}static:front:n{line}")
                        || by_id.contains_key(slot.key.as_str())
                        || !static_sources::conspire_instance_matches(spell, line)
                        || !conspire_sources.insert(format!("front:conspire:line:{line}"))
                        || !self.slots.iter().any(|source| source.key == spell_id
                            && source.face_id == slot.face_id && source.source_line.is_some()
                            && matches!(source.representation, SlotRepresentation::Ability { .. }))
                        || fingerprint(raw, "")? != *spell_wire_sha256
                    {
                        return Err(invalid("Conspire price differs from its exact printed instance"));
                    }
                }
                SlotRepresentation::PermanentGiftPrice { wire_sha256, spell_wire_sha256 } => {
                    let line = slot.source_line.ok_or_else(|| invalid("Gift lacks its source line"))?;
                    let (entry, raw_entry) = by_id.get(slot.key.as_str())
                        .ok_or_else(|| invalid("Gift lacks its arrival trigger"))?;
                    let spell_id = format!("{prefix}spell:front");
                    let (spell, raw_spell) = by_id.get(spell_id.as_str())
                        .ok_or_else(|| invalid("Gift lacks its cast price"))?;
                    if version != 6 || card.token || card.layout != np_program_mechanics::artifacts::CardLayout::Single
                        || !self.implicit_permanent_spell || slot.face_id != "front"
                        || slot.key != format!("{prefix}trigger:front:n{line}")
                        || !static_sources::permanent_gift_pair(entry, spell)
                        || std::mem::replace(&mut permanent_gift, true)
                        || !represented.insert(entry.id.as_str())
                        || fingerprint(raw_entry, "")? != *wire_sha256
                        || fingerprint(raw_spell, "")? != *spell_wire_sha256
                    {
                        return Err(invalid("Gift price differs from its exact paid arrival"));
                    }
                }
                SlotRepresentation::BargainPriceReduction { spell_wire_sha256 } => {
                    let line = slot.source_line.filter(|line| *line > 1)
                        .ok_or_else(|| invalid("Bargain reduction lacks its adjacent declaration"))?;
                    let spell_id = format!("{prefix}spell:front");
                    let (spell, raw) = by_id.get(spell_id.as_str())
                        .ok_or_else(|| invalid("Bargain reduction lacks its exact spell"))?;
                    let declaration_key = format!("{prefix}static:front:n{}", line - 1);
                    if version != 6 || card.token || card.layout != np_program_mechanics::artifacts::CardLayout::Single
                        || slot.face_id != "front" || slot.key != format!("{prefix}static:front:n{line}")
                        || by_id.contains_key(slot.key.as_str())
                        || !matches!(spell.kind, np_program_mechanics::artifacts::AbilityKind::Spell)
                        || !spell.costs.as_ref().and_then(|cost| cost.bargain.as_ref()).is_some_and(|cost|
                            cost.generic_reduction > 0 && cost.instance_id == format!("front:bargain:{}", line - 1))
                        || !self.slots.iter().any(|source| source.key == declaration_key
                            && source.face_id == slot.face_id && source.source_line == Some(line - 1)
                            && matches!(&source.representation, SlotRepresentation::AuthoredSpellPrice {
                                ability, price, ..
                            } if ability == &spell_id && Some(price) == declared_price(spell).as_ref()))
                        || fingerprint(raw, "")? != *spell_wire_sha256
                        || bargain_reduction.replace(spell.id.as_str()).is_some()
                    {
                        return Err(invalid("Bargain reduction differs from its exact owner and declaration"));
                    }
                }
                SlotRepresentation::AuthoredSpellPrice { ability, price, spell_wire_sha256 } => {
                    let line = slot.source_line.ok_or_else(|| invalid("authored price lacks source line"))?;
                    let (spell, raw) = by_id.get(ability.as_str())
                        .ok_or_else(|| invalid("authored price lacks its spell"))?;
                    let unique = if price.kicker_object.is_some() {
                        kicker.replace(ability.as_str()).is_none()
                    } else if let Some(mana) = price.kicker {
                        let has_result = if self.implicit_permanent_spell {
                            has_kicked_destruction_entry(card)
                                || cast_payments::has_kicked_cast_land_exile(card)
                                || (card.has_type(CardType::Creature)
                                    && {
                                        let mut results = card.abilities.iter()
                                            .filter(|entry| entry_payments::is_kicked_targeted_entry_result(entry));
                                        results.next().is_some_and(|entry| {
                                            results.next().is_none() && self.slots.iter().any(|source| {
                                                source.key == entry.id && source.face_id == slot.face_id
                                                    && source.source_line.is_some_and(|entry_line| entry_line > line
                                                        && entry.id == format!("{prefix}trigger:front:n{entry_line}"))
                                                    && matches!(&source.representation, SlotRepresentation::Ability { .. })
                                            })
                                        })
                                    })
                        } else {
                            cast_payments::has_mana_kicked_bounce_draw(card, spell)
                                && self.slots.iter().any(|source| source.key == *ability
                                    && source.face_id == slot.face_id
                                    && source.source_line.is_some_and(|spell_line| spell_line != line)
                                    && matches!(source.representation, SlotRepresentation::Ability { .. }))
                        };
                        has_result
                            && *price == (np_program_mechanics::artifacts::CostSpec { kicker: Some(mana), ..Default::default() })
                            && kicker.replace(ability.as_str()).is_none()
                    } else if let Some(spec) = &price.bargain {
                        (if spec.generic_reduction > 0 {
                            spec.instance_id == format!("front:bargain:{line}")
                        } else {
                            self.implicit_permanent_spell && spec.instance_id == "front:bargain:1"
                                && has_bargained_role_entry(card, &spec.instance_id)
                        })
                            && *price == (np_program_mechanics::artifacts::CostSpec { bargain: Some(spec.clone()), ..Default::default() })
                            && bargain.replace(ability.as_str()).is_none()
                    } else if price.kicker_life.is_some() {
                        kicker.replace(ability.as_str()).is_none()
                    } else if price.per_target_mana.is_some() {
                        per_target_price.replace(ability.as_str()).is_none()
                    } else {
                        false
                    };
                    if version != 6 || slot.face_id != "front" || card.token
                        || secondary.is_some() || card.layout != np_program_mechanics::artifacts::CardLayout::Single
                        || slot.key != format!("{prefix}static:front:n{line}")
                        || *ability != format!("{prefix}spell:front")
                        || by_id.contains_key(slot.key.as_str()) || !unique || price.validate().is_err()
                        || !matches!(spell.kind, np_program_mechanics::artifacts::AbilityKind::Spell)
                        || declared_price(spell).as_ref() != Some(price)
                        || fingerprint(raw, "")? != *spell_wire_sha256
                    {
                        return Err(invalid("authored spell price differs from its capture or spell"));
                    }
                }
                SlotRepresentation::RepeatableCastPrice { ability, price, spell_wire_sha256 } => {
                    let line = slot.source_line.ok_or_else(|| invalid("repeatable price lacks a source line"))?;
                    let (spell, raw) = by_id.get(ability.as_str())
                        .ok_or_else(|| invalid("repeatable price lacks its spell"))?;
                    if version != 6 || card.token || card.layout != np_program_mechanics::artifacts::CardLayout::Single
                        || secondary.is_some() || slot.face_id != "front"
                        || slot.key != format!("{prefix}static:front:n{line}")
                        || *ability != format!("{prefix}spell:front") || by_id.contains_key(slot.key.as_str())
                        || repeatable_spell.replace(ability.as_str()).is_some()
                        || !matches!(spell.kind, np_program_mechanics::artifacts::AbilityKind::Spell)
                        || declared_price(spell).as_ref() != Some(&np_program_mechanics::artifacts::CostSpec {
                            addons: vec![np_program_mechanics::artifacts::cost::RepeatableAddon { slot: np_program_mechanics::artifacts::cost::CostSlotId(0), mana: *price }],
                            ..np_program_mechanics::artifacts::CostSpec::default()
                        })
                        || fingerprint(raw, "")? != *spell_wire_sha256
                    {
                        return Err(invalid("repeatable cast price differs from its source"));
                    }
                }
                SlotRepresentation::KeywordCastPrice { keyword, price, spell_wire_sha256, entry_wire_sha256 } => {
                    use np_program_mechanics::artifacts::cost::{CostSlotId, PaidEntryCopyCostSpec, PaidEntryCopyKeyword,
                        RepeatableAddon, ReplicateCostSpec};
                    let line = slot.source_line.ok_or_else(|| invalid("keyword cast price lacks a source line"))?;
                    let spell_id = format!("{prefix}spell:front");
                    let (spell, raw_spell) = by_id.get(spell_id.as_str())
                        .ok_or_else(|| invalid("keyword cast price lacks the resolving spell"))?;
                    let invalid_price = || invalid("keyword cast price differs from its exact spell and source");
                    if version != 6 || card.token || secondary.is_some() || card.layout != np_program_mechanics::artifacts::CardLayout::Single
                        || slot.face_id != "front" || slot.key != format!("{prefix}static:front:n{line}")
                        || by_id.contains_key(slot.key.as_str()) || !matches!(spell.kind, np_program_mechanics::artifacts::AbilityKind::Spell)
                        || (price.generic == 0 && price.colored.iter().all(|&value| value == 0))
                        || fingerprint(raw_spell, "")? != *spell_wire_sha256
                    {
                        return Err(invalid_price());
                    }
                    let cost_slot = CostSlotId(0);
                    let mut expected = np_program_mechanics::artifacts::CostSpec {
                        addons: vec![RepeatableAddon { slot: cost_slot, mana: *price }],
                        ..Default::default()
                    };
                    match keyword {
                        KeywordCastPrice::Replicate => {
                            if self.implicit_permanent_spell || entry_wire_sha256.is_some()
                                || ![CardType::Instant, CardType::Sorcery].iter().any(|&ty| card.has_type(ty))
                                || replicate_price_spell.replace(spell.id.as_str()).is_some()
                            {
                                return Err(invalid_price());
                            }
                            expected.replicate = Some(ReplicateCostSpec {
                                instance_id: format!("front:replicate:line:{line}"), slot: cost_slot,
                            });
                        }
                        KeywordCastPrice::Offspring | KeywordCastPrice::Squad => {
                            let entry_key = format!("{prefix}trigger:front:n{line}");
                            let (entry, raw_entry) = by_id.get(entry_key.as_str()).ok_or_else(invalid_price)?;
                            let instance = format!("front:n{line}");
                            if !self.implicit_permanent_spell || !empty_x_body(spell)
                                || !card.has_type(CardType::Creature)
                                || paid_entry_price_spell.replace(spell.id.as_str()).is_some()
                                || !verifies_paid_entry_copy(entry, *keyword, &instance)
                                || entry_wire_sha256.as_deref() != Some(fingerprint(raw_entry, "")?.as_str())
                                || !self.slots.iter().any(|companion| companion.key == entry_key
                                    && companion.face_id == slot.face_id && companion.source_line == Some(line)
                                    && matches!(companion.representation, SlotRepresentation::Ability { .. }))
                            {
                                return Err(invalid_price());
                            }
                            expected.paid_entry_copy = Some(PaidEntryCopyCostSpec {
                                instance_id: instance,
                                keyword: if *keyword == KeywordCastPrice::Squad { PaidEntryCopyKeyword::Squad }
                                    else { PaidEntryCopyKeyword::Offspring },
                                slot: cost_slot,
                            });
                        }
                    }
                    if expected.validate().is_err() || declared_price(spell).as_ref() != Some(&expected) {
                        return Err(invalid_price());
                    }
                }
                SlotRepresentation::DiscardSquadPrice { wire_sha256, spell_wire_sha256 } => {
                    let line = slot.source_line.ok_or_else(|| invalid("discard squad lacks a source line"))?;
                    let (entry, raw_entry) = by_id.get(slot.key.as_str())
                        .ok_or_else(|| invalid("discard squad lacks its entry trigger"))?;
                    let spell_id = format!("{prefix}spell:front");
                    let (spell, raw_spell) = by_id.get(spell_id.as_str())
                        .ok_or_else(|| invalid("discard squad lacks its synthesized spell"))?;
                    if version != 6 || !self.implicit_permanent_spell || card.token
                        || card.layout != np_program_mechanics::artifacts::CardLayout::Single || secondary.is_some()
                        || slot.face_id != "front" || slot.key != format!("{prefix}trigger:front:n{line}")
                        || discard_squad || !verifies_discard_squad(entry, spell)
                        || fingerprint(raw_entry, "")? != *wire_sha256
                        || fingerprint(raw_spell, "")? != *spell_wire_sha256
                    {
                        return Err(invalid("discard squad differs from its exact paid entry trigger"));
                    }
                    discard_squad = true;
                    represented.insert(slot.key.as_str());
                }
                SlotRepresentation::NonlegendaryPartnerWith { companion, partner, wire_sha256 } => {
                    let line = slot.source_line.ok_or_else(|| invalid("partner-with lacks a source line"))?;
                    let (trigger, raw) = by_id.get(companion.as_str())
                        .ok_or_else(|| invalid("partner-with lacks its entry search"))?;
                    if version != 6 || card.token || card.legendary || !card.has_type(CardType::Creature)
                        || card.layout != np_program_mechanics::artifacts::CardLayout::Single || secondary.is_some()
                        || slot.face_id != "front" || slot.key != format!("{prefix}static:front:n{line}")
                        || *companion != format!("{prefix}trigger:front:n{line}")
                        || by_id.contains_key(slot.key.as_str())
                        || !matches!(&trigger.kind, np_program_mechanics::artifacts::AbilityKind::Triggered { event: np_program_mechanics::artifacts::TriggerEvent::SelfEnteredBattlefield })
                        || trigger.costs.is_some() || trigger.has_mode_shape() || !trigger.target_groups.is_empty()
                        || trigger.targets != [np_program_mechanics::artifacts::TargetRequirement::Player]
                        || !matches!(trigger.instructions.as_slice(), [np_program_mechanics::artifacts::Operation::SearchTargetNamedLibrary {
                            slot: 0, name, optional: true,
                        }] if name == partner)
                        || !self.slots.iter().any(|source| source.key == *companion && source.face_id == slot.face_id
                            && source.source_line == Some(line) && matches!(source.representation, SlotRepresentation::Ability { .. }))
                        || fingerprint(raw, "")? != *wire_sha256
                    {
                        return Err(invalid("nonlegendary partner-with differs from its exact entry search"));
                    }
                }
                SlotRepresentation::PrintedCombatTrigger { keyword, wire_sha256 } => {
                    let line = slot.source_line.ok_or_else(|| invalid("missing combat keyword source line"))?;
                    let id = format!("{}:{}", slot.key, keyword.suffix());
                    let (ability, raw) = by_id.get(id.as_str())
                        .ok_or_else(|| invalid("missing printed combat keyword trigger"))?;
                    if version != 6 || card.token || slot.face_id != "front"
                        || slot.key != format!("{prefix}static:front:n{line}")
                        || by_id.contains_key(slot.key.as_str())
                        || self.slots.iter().any(|other| other.key == id)
                        || !represented.insert(ability.id.as_str())
                        || !keyword.matches(ability)
                        || fingerprint(raw, "")? != *wire_sha256
                    {
                        return Err(invalid("printed combat keyword differs from its source or trigger"));
                    }
                }
                SlotRepresentation::DerivedStat { .. }
                | SlotRepresentation::TappedColorEntry { .. }
                | SlotRepresentation::TappedDepletionEntry { .. }
                | SlotRepresentation::TappedTimeEntry { .. }
                | SlotRepresentation::OpponentDerivedStat { .. } => {
                    use np_program_mechanics::artifacts::{AbilityKind, EffectiveStat};
                    use np_program_mechanics::artifacts::entry::EntryRule;
                    let line = slot.source_line.ok_or_else(|| invalid("missing derived source line"))?;
                    let definitions = if on_secondary { &secondary_by_id } else { &by_id };
                    if version != 6 || card.token
                        || (slot.face_id != "front" && !matches!(&slot.representation, SlotRepresentation::DerivedStat { .. }))
                        || slot.key != format!("{prefix}static:{}:n{line}", slot.face_id)
                        || definitions.contains_key(slot.key.as_str())
                    {
                        return Err(invalid("invalid derived static source identity"));
                    }
                    // The parent is one stock source. Each suffixed child must be present
                    // exactly once and carry the digest of its original, unexpanded wire.
                    let mut claim = |suffix: &str, hash: &str| -> Result<&AbilityDefinition, ArtifactError> {
                        let key = format!("{}:{suffix}", slot.key);
                        let (ab, raw) = *definitions.get(key.as_str())
                            .ok_or_else(|| invalid("missing derived ability"))?;
                        if self.slots.iter().any(|other| other.key == key)
                            || !represented.insert(ab.id.as_str())
                            || fingerprint(raw, "")? != hash
                            || ab.costs.is_some() || ab.has_mode_shape()
                            || !ab.instructions.is_empty() || !ab.targets.is_empty()
                            || !ab.target_groups.is_empty()
                        {
                            return Err(invalid("derived ability changed, duplicated or independently claimed"));
                        }
                        Ok(ab)
                    };
                    match &slot.representation {
                        SlotRepresentation::DerivedStat { power_sha256, toughness_sha256 } => {
                            if power_sha256.is_none() && toughness_sha256.is_none() {
                                return Err(invalid("empty defined stat source"));
                            }
                            let mut linked_metric = None;
                            let mut life_axes = 0;
                            for (suffix, axis, digest) in [
                                ("power", EffectiveStat::Power, power_sha256),
                                ("toughness", EffectiveStat::Toughness, toughness_sha256),
                            ] {
                                if let Some(hash) = digest {
                                    let ability = claim(suffix, hash)?;
                                    let AbilityKind::StatDefinition { definition } = &ability.kind else {
                                        return Err(invalid("stat source lacks its stat definition"));
                                    };
                                    if definition.characteristic != axis || definition.validate().is_err() {
                                        return Err(invalid("stat source axis differs from its definition"));
                                    }
                                    if matches!(definition.quantity.domain, np_program_mechanics::artifacts::quantity::QueryDomain::OpponentCharacteristicValue(
                                        np_program_mechanics::artifacts::quantity::OpponentCharacteristicMetric::HalfHighestLifeRoundedUp
                                        | np_program_mechanics::artifacts::quantity::OpponentCharacteristicMetric::PermanentsOfSourceChosenColor))
                                    {
                                        return Err(invalid("opponent statistic requires its exact paired source representation"));
                                    }
                                    if definition.quantity.domain == np_program_mechanics::artifacts::quantity::QueryDomain::ControllerLifeTotal {
                                        if !is_life_total_stat_definition(ability, axis) {
                                            return Err(invalid("life statistic differs from its exact defining formula"));
                                        }
                                        life_axes += 1;
                                    }
                                    if let np_program_mechanics::artifacts::quantity::QueryDomain::LinkedOpponentDefinition(metric) =
                                        definition.quantity.domain
                                    {
                                        use np_program_mechanics::artifacts::quantity::LinkedOpponentMetric;
                                        let (both, offset) = match metric {
                                            LinkedOpponentMetric::HandSize | LinkedOpponentMetric::NonbasicLands => (true, 0),
                                            LinkedOpponentMetric::Creatures => (true, 1),
                                            LinkedOpponentMetric::TappedLands => (false, 0),
                                            LinkedOpponentMetric::GreenCreatureCards => (false, 1),
                                        };
                                        if on_secondary || definition.offset != offset || power_sha256.is_none()
                                            || toughness_sha256.is_some() != both
                                            || (axis == EffectiveStat::Toughness && linked_metric != Some(metric))
                                        {
                                            return Err(invalid("linked opponent statistic differs from its exact formula"));
                                        }
                                        linked_metric = Some(metric);
                                    } else if linked_metric.is_some() {
                                        return Err(invalid("linked opponent statistic lost its paired definition"));
                                    }
                                } else if definitions.contains_key(format!("{}:{suffix}", slot.key).as_str()) {
                                    return Err(invalid("omitted derived stat axis"));
                                }
                            }
                            if life_axes == 1 {
                                return Err(invalid("life statistic requires both matching characteristic axes"));
                            }
                            if linked_metric.is_some() {
                                let entry_line = line - 1;
                                let entry_id = format!("{prefix}static:front:n{entry_line}");
                                if entry_line == 0 || !by_id.get(entry_id.as_str()).is_some_and(|(ability, _)| {
                                    matches!(ability.kind, AbilityKind::Entry { rule: EntryRule::ChooseOpponent {
                                        changes_entry_controller: false, counter_per_controlled_creature: None,
                                    }})
                                }) || !self.slots.iter().any(|source| source.key == entry_id
                                    && source.face_id == slot.face_id && source.source_line == Some(entry_line)
                                    && matches!(source.representation, SlotRepresentation::Ability { .. }))
                                {
                                    return Err(invalid("linked opponent statistic lacks its chosen-opponent entry source"));
                                }
                            }
                        }
                        SlotRepresentation::OpponentDerivedStat { metric, power_sha256, toughness_sha256 } => {
                            use np_program_mechanics::artifacts::quantity::OpponentCharacteristicMetric::{
                                HalfHighestLifeRoundedUp, PermanentsOfSourceChosenColor,
                            };
                            if !matches!(metric, HalfHighestLifeRoundedUp | PermanentsOfSourceChosenColor)
                                || !static_sources::is_opponent_stat_definition(
                                    claim("power", power_sha256)?, EffectiveStat::Power, *metric)
                                || !static_sources::is_opponent_stat_definition(
                                    claim("toughness", toughness_sha256)?, EffectiveStat::Toughness, *metric)
                            {
                                return Err(invalid("opponent statistic lost its exact paired formula"));
                            }
                            if *metric == PermanentsOfSourceChosenColor {
                                let entry_line = line.checked_sub(1).filter(|line| *line > 0)
                                    .ok_or_else(|| invalid("opponent statistic lacks its color designation"))?;
                                let id = format!("{prefix}static:front:n{entry_line}");
                                if !by_id.get(id.as_str()).is_some_and(|(ability, _)| {
                                    matches!(ability.kind, AbilityKind::Entry { rule: EntryRule::ChooseColor })
                                }) || !self.slots.iter().any(|source| source.key == id
                                    && source.face_id == slot.face_id && source.source_line == Some(entry_line)
                                    && matches!(source.representation, SlotRepresentation::Ability { .. }))
                                {
                                    return Err(invalid("opponent statistic lacks its original chosen color"));
                                }
                            }
                        }
                        SlotRepresentation::TappedTimeEntry { tapped_sha256, counters_sha256 } => {
                            let mana_line = line.checked_add(1).ok_or_else(|| invalid("invalid time mana source line"))?;
                            let id = format!("{prefix}ability:ab{mana_line}");
                            if on_secondary || card.layout != np_program_mechanics::artifacts::CardLayout::Single
                                || card.card_types != [CardType::Artifact]
                                || !matches!(&claim("tapped", tapped_sha256)?.kind,
                                    AbilityKind::Entry { rule: EntryRule::Tapped })
                                || !matches!(&claim("counters", counters_sha256)?.kind,
                                    AbilityKind::Entry { rule: EntryRule::Counters {
                                        counter: np_program_mechanics::artifacts::CounterKind::Time, amount: 1,
                                    }})
                                || !definitions.get(id.as_str()).is_some_and(|(ability, _)|
                                    static_sources::time_counter_mana(ability, version))
                                || !self.slots.iter().any(|source| source.key == id
                                    && source.face_id == slot.face_id && source.source_line == Some(mana_line)
                                    && matches!(source.representation, SlotRepresentation::Ability { .. }))
                            {
                                return Err(invalid("tapped time entry lacks its exact counters or mana companion"));
                            }
                        }
                        SlotRepresentation::TappedColorEntry { tapped_sha256, color_sha256, excluded } => {
                            let expected = match excluded {
                                None => EntryRule::ChooseColor,
                                Some(excluded) => EntryRule::ChooseColorExcluding { excluded: *excluded },
                            };
                            if !matches!(&claim("tapped", tapped_sha256)?.kind,
                                AbilityKind::Entry { rule: EntryRule::Tapped })
                                || !matches!(&claim("entry", color_sha256)?.kind,
                                    AbilityKind::Entry { rule } if *rule == expected)
                            {
                                return Err(invalid("tapped entry lost its exact color designation"));
                            }
                        }
                        SlotRepresentation::TappedDepletionEntry { tapped_sha256, counters_sha256 } => {
                            let mana_line = line.checked_add(1).ok_or_else(|| invalid("invalid depletion mana source line"))?;
                            let mana_id = format!("{prefix}ability:ab{mana_line}");
                            if on_secondary || card.layout != np_program_mechanics::artifacts::CardLayout::Single
                                || card.card_types != [CardType::Land]
                                || !matches!(&claim("tapped", tapped_sha256)?.kind,
                                    AbilityKind::Entry { rule: EntryRule::Tapped })
                                || !matches!(&claim("counters", counters_sha256)?.kind,
                                    AbilityKind::Entry { rule: EntryRule::Counters {
                                        counter: np_program_mechanics::artifacts::CounterKind::Depletion, amount: 2,
                                    }})
                                || !definitions.get(mana_id.as_str()).is_some_and(|(ability, _)|
                                    is_depletion_mana_ability(ability, version))
                                || !self.slots.iter().any(|source| source.key == mana_id
                                    && source.face_id == slot.face_id && source.source_line == Some(mana_line)
                                    && matches!(source.representation, SlotRepresentation::Ability { .. }))
                            {
                                return Err(invalid("tapped depletion entry lacks its exact counters or mana companion"));
                            }
                        }
                        _ => unreachable!(),
                    }
                }
                SlotRepresentation::SharedRoomDoors { spell_wire_sha256 } => {
                    let faces = card.printed_room_faces().ok_or_else(|| invalid("Room slot requires a printed Room"))?;
                    if version != 6 || std::mem::replace(&mut room_marker, true)
                        || self.implicit_permanent_spell || slot.face_id != faces[0] || slot.source_line != Some(1)
                        || slot.key != format!("{prefix}static:{}:shared-type-doors", faces[0])
                        || by_id.contains_key(slot.key.as_str())
                    {
                        return Err(invalid("Room slot differs from its exact checked marker"));
                    }
                    for ((face, programs), expected_hash) in faces.into_iter()
                        .zip([&by_id, &secondary_by_id]).zip(spell_wire_sha256)
                    {
                        let id = format!("{prefix}spell:{face}");
                        let (spell, raw) = programs.get(id.as_str())
                            .ok_or_else(|| invalid("Room door lacks its exact cast program"))?;
                        if spell.costs.is_some() || !empty_x_body(spell)
                            || !matches!(spell.kind, np_program_mechanics::artifacts::AbilityKind::Spell)
                            || self.slots.iter().any(|source| source.key == id)
                            || fingerprint(raw, "")? != *expected_hash
                            || !represented.insert(spell.id.as_str())
                        {
                            return Err(invalid("Room door cast program changed or was independently claimed"));
                        }
                    }
                }
                SlotRepresentation::MiracleAsDrawnReveal { .. } => {
                    miracle::verify_slot(card, &self.slots, slot, &by_id, version)?;
                }
                SlotRepresentation::CyclingCatalog { ability } => {
                    if version == 6 {
                        let index = ability.strip_prefix(&format!("{prefix}ability:ab"))
                            .and_then(|n| n.parse::<u32>().ok()).filter(|n| *n > 0)
                            .ok_or_else(|| invalid("invalid cycling catalog ability id"))?;
                        if card.token || slot.face_id != "front" || slot.source_line.is_some()
                            || slot.key != format!("{prefix}catalog:front:ability:ab{index}")
                            || *ability != format!("{prefix}ability:ab{index}")
                            || !self.slots.iter().any(|source|
                                source.key == *ability && source.face_id == slot.face_id
                                    && source.source_line == Some(index)
                                    && matches!(&source.representation, SlotRepresentation::Ability {
                                        cycling: true, equip: false, scry: false, keywords, ..
                                    } if keywords.is_empty()))
                        {
                            return Err(invalid("cycling catalog source differs from its printed activation"));
                        }
                    }
                    if !cycling_catalog.insert(ability.as_str())
                        || !by_id
                            .get(ability.as_str())
                            .is_some_and(|(definition, _)| is_cycling_activation(definition))
                    {
                        return Err(invalid(
                            "Cycling catalog source lacks its linked hand activation",
                        ));
                    }
                }
            }
        }
        if card.all_face_abilities().any(|ability| !miracle::has_reveal_slot(ability, &self.slots)) {
            return Err(invalid("missing or duplicate Miracle as-drawn reveal source"));
        }
        for ability in card.all_face_abilities().filter(|ability| is_enchanted_equipment_scope(ability)) {
            if !self.slots.iter().any(|slot| matches!(&slot.representation,
                SlotRepresentation::EnchantedEquipmentStatic { parent, .. } if *parent == ability.id))
            {
                return Err(invalid("missing granted Equipment static source receipt"));
            }
        }
        let mut schedule_owners = BTreeMap::<&str, Vec<&str>>::new();
        for owner in &card.abilities {
            if let Some(child) = owner.created_group_sacrifice_companion() {
                let (child_key, _) = by_id.get_key_value(child.as_str())
                    .ok_or_else(|| invalid("missing created-token group sacrifice companion"))?;
                schedule_owners.entry(*child_key).or_default().push(&owner.id);
            }
            for body in owner.all_instruction_bodies() {
                np_program_mechanics::artifacts::instruction_path::visit_instruction_paths(body, |_, operation| {
                    if let np_program_mechanics::artifacts::Operation::ScheduleDelayedTrigger { ability_id, .. }
                        | np_program_mechanics::artifacts::Operation::ExtraTurnWithEndStepLoss { ability_id } = operation
                    {
                        schedule_owners.entry(ability_id).or_default().push(&owner.id);
                    }
                }).map_err(invalid)?;
            }
        }
        if schedule_owners.keys().any(|key| !by_id.contains_key(key)) {
            return Err(invalid("scheduled delayed companion is missing"));
        }
        for ability in &card.abilities {
            if let np_program_mechanics::artifacts::AbilityKind::QualifiedContinuous { modifier } = &ability.kind
                && let Some(symbols) = &modifier.station_symbols
            {
                let static_prefix = format!("{prefix}static:front:n");
                for child in symbols.symbols.iter().flat_map(|symbol| &symbol.semantic_keys) {
                    let Some(line) = child.strip_prefix(&static_prefix)
                        .and_then(|line| line.parse::<u32>().ok()) else { continue };
                    if station_keyword_members(card, child, "front", line, version).is_some()
                        && !self.slots.iter().any(|slot| slot.key == *child
                            && matches!(&slot.representation, SlotRepresentation::StationSymbolKeywords { .. }))
                    {
                        return Err(invalid("missing printed Station keyword receipt"));
                    }
                }
            }
            if let Some(child) = np_program_mechanics::artifacts::temporary_activation::bound_bounce(ability)
                && !self.slots.iter().any(|slot| slot.key == child.id && matches!(
                    &slot.representation, SlotRepresentation::SpellGrantedBounceActivation { parent, .. }
                        if *parent == ability.id
                ))
            {
                return Err(invalid("missing temporary bounce source receipt"));
            }
            if matches!(ability.instructions.as_slice(), [np_program_mechanics::artifacts::Operation::GrantTemporaryLandMana { .. }])
                && !self.slots.iter().any(|s| matches!(&s.representation,
                    SlotRepresentation::SpellGrantedLandMana { parent, .. } if *parent == ability.id))
            {
                return Err(invalid("missing temporary land mana source receipt"));
            }
            if granted_spell_trigger(ability).is_some()
                && !self.slots.iter().any(|s| matches!(&s.representation,
                    SlotRepresentation::SpellGrantedTrigger { parent, .. } if *parent == ability.id))
            {
                return Err(invalid("missing embedded granted trigger receipt"));
            }
            if matches!(ability.kind, np_program_mechanics::artifacts::AbilityKind::Triggered { event: np_program_mechanics::artifacts::TriggerEvent::DelayedBoundary })
                || schedule_owners.contains_key(ability.id.as_str())
            {
                let invalid_companion = || invalid("delayed companion differs from its scheduling source");
                let (parent_key, index) = ability.id.rsplit_once(":delayed:").ok_or_else(invalid_companion)?;
                let index = index.parse().map_err(|_| invalid_companion())?;
                let (parent, _) = by_id.get(parent_key).ok_or_else(invalid_companion)?;
                let owner = self.slots.iter().find(|s| s.key == parent_key);
                let child = self.slots.iter().find(|s| s.key == ability.id);
                if version != 6 || !verify_scheduled_companion(parent, ability, index)
                    || !schedule_owners.get(ability.id.as_str()).is_some_and(|owners| owners.as_slice() == [parent_key])
                    || !matches!((owner, child), (Some(a), Some(b))
                        if a.face_id == "front" && a.face_id == b.face_id
                        && a.source_line.is_some() && a.source_line == b.source_line
                        && match &parent.kind {
                            np_program_mechanics::artifacts::AbilityKind::Spell => parent_key == format!("{}:spell:front", card.id),
                            np_program_mechanics::artifacts::AbilityKind::Activated { .. } => parent_key == format!("{}:ability:ab{}", card.id, a.source_line.unwrap()),
                            np_program_mechanics::artifacts::AbilityKind::Triggered { event } => {
                                let expected = format!("{}:trigger:front:n{}", card.id, a.source_line.unwrap());
                                parent_key == expected
                                    || matches!((event, parent.instructions.as_slice()), (
                                        np_program_mechanics::artifacts::TriggerEvent::SagaChapter { chapter },
                                        [np_program_mechanics::artifacts::Operation::ScheduleDelayedTrigger {
                                            timing: np_program_mechanics::artifacts::instruction::DelayedScheduleTiming::SagaCastRider { .. }, ..
                                        }]
                                    ) if parent_key == format!("{expected}:chapter:{chapter}"))
                            },
                            _ => false,
                        }
                        && matches!(a.representation, SlotRepresentation::Ability { .. })
                        && matches!(&b.representation, SlotRepresentation::Ability {
                            keywords, equip: false, scry: false, cycling: false, ..
                        } if keywords.is_empty()))
                {
                    return Err(invalid_companion());
                }
            }
        }
        if let Some((parent, companion)) = card.prepared_next_cast_pair() {
            let valid = self.slots.iter().find(|slot| slot.key == parent.id)
                .zip(self.slots.iter().find(|slot| slot.key == companion.id))
                .is_some_and(|(parent, child)| secondary.is_some_and(|face| parent.face_id == face.face_id)
                    && child.face_id == parent.face_id && parent.source_line.is_some()
                    && child.source_line == parent.source_line
                    && matches!(parent.representation, SlotRepresentation::Ability { .. })
                    && matches!(&child.representation, SlotRepresentation::Ability {
                        keywords, equip: false, scry: false, cycling: false, ..
                    } if keywords.is_empty()));
            if version != 6 || !valid {
                return Err(invalid("Prepared delayed companion lost its inset source slot"));
            }
        }
        if card.abilities.iter().any(|ability| ability.instructions.contains(&np_program_mechanics::artifacts::Operation::SiegeDefeatCast))
            && !self.slots.iter().any(|slot| matches!(slot.representation, SlotRepresentation::IntrinsicSiegeDefeat { .. }))
        {
            return Err(invalid("Siege defeat lacks its intrinsic paired source slot"));
        }
        let implicit_spell = implicit_spell_id(card, version)?;
        if let Some(face) = secondary {
            if secondary_keywords != face.keywords.iter().collect()
                || secondary_enchant != face.aura_enchant.as_ref().map(|aura| aura.ability.as_str())
                || face.abilities.iter().any(|ab| ab.costs.as_ref().is_some_and(|cost| cost.has_kicker()))
            {
                return Err(invalid("secondary keywords or auxiliary source slots do not match"));
            }
        }
        if self.implicit_permanent_spell
            && ([CardType::Instant, CardType::Sorcery, CardType::Land]
                .into_iter()
                .any(|form| card.has_type(form))
                || represented.contains(implicit_spell.as_str())
                || !card.abilities.iter().any(|ability| {
                    ability.id == implicit_spell
                        && matches!(ability.kind, np_program_mechanics::artifacts::AbilityKind::Spell)
                        && ability.instructions.is_empty()
                        && declared_price(ability).as_ref().is_none_or(|cost| {
                            (version >= 5
                                && kicker == Some(implicit_spell.as_str())
                                && cost.objects.is_empty()
                                && cost.x_units == 0
                                && cost.has_kicker())
                                || (printed_x == Some(cost.x_units)
                                    && implicit_spell == format!("{}:spell:front", card.id))
                                || (printed_special_spells.contains(implicit_spell.as_str())
                                    && *cost == (np_program_mechanics::artifacts::CostSpec {
                                        x_units: cost.x_units, ..Default::default()
                                    }))
                                || (bargain == Some(implicit_spell.as_str()) && empty_x_body(ability))
                                || (permanent_gift && empty_x_body(ability))
                                || ((discard_squad || repeatable_spell == Some(implicit_spell.as_str())
                                        || paid_entry_price_spell == Some(implicit_spell.as_str()))
                                    && implicit_spell == format!("{prefix}spell:front")
                                    && empty_x_body(ability))
                        })
                        && ability.modes.is_empty()
                }))
        {
            return Err(invalid("invalid synthesized permanent spell source slot"));
        }
        let actual_printed_special_spells: BTreeSet<_> = card.abilities.iter()
            .chain(secondary.into_iter().flat_map(|face| &face.abilities))
            .filter(|ability| ability.kind == np_program_mechanics::artifacts::AbilityKind::Spell
                && ability.costs.as_ref().is_some_and(|cost| cost.extended_mana.is_some()))
            .map(|ability| ability.id.as_str())
            .collect();
        if actual_printed_special_spells != printed_special_spells {
            return Err(invalid("ordinary special mana lacks its exact physical-face price"));
        }
        let abilities: BTreeSet<_> = card
            .abilities
            .iter()
            .chain(secondary.into_iter().flat_map(|face| &face.abilities))
            .filter_map(|ability| {
                (!self.implicit_permanent_spell || ability.id != implicit_spell)
                    .then_some(ability.id.as_str())
            })
            .collect();
        let actual_kicker = card
            .abilities
            .iter()
            .find(|definition| {
                definition
                    .costs
                    .as_ref()
                    .is_some_and(|cost| cost.has_kicker())
            })
            .map(|definition| definition.id.as_str());
        let actual_per_target_price = card.abilities.iter().find(|ability|
            ability.costs.as_ref().is_some_and(|cost| cost.per_target_mana.is_some()))
            .map(|ability| ability.id.as_str());
        let actual_bargain_reductions = card.abilities.iter()
            .chain(secondary.into_iter().flat_map(|face| &face.abilities))
            .filter(|ability| ability.costs.as_ref().and_then(|cost| cost.bargain.as_ref())
                .is_some_and(|cost| cost.generic_reduction != 0))
            .map(|ability| ability.id.as_str());
        if actual_bargain_reductions.ne(bargain_reduction) {
            return Err(invalid("executable Bargain reduction lacks its exact source slot"));
        }
        let actual_replicate = card.abilities.iter().filter(|ability|
            ability.costs.as_ref().is_some_and(|cost| cost.replicate.is_some()))
            .map(|ability| ability.id.as_str());
        let actual_paid_entry = card.abilities.iter().filter(|ability|
            ability.costs.as_ref().and_then(|cost| cost.paid_entry_copy.as_ref()).is_some_and(|spec|
                spec.keyword != np_program_mechanics::artifacts::cost::PaidEntryCopyKeyword::SquadWithDiscard))
            .map(|ability| ability.id.as_str());
        let actual_conspire = card.abilities.iter()
            .chain(secondary.into_iter().flat_map(|face| &face.abilities))
            .filter_map(|ability| ability.costs.as_ref())
            .flat_map(|cost| &cost.conspire)
            .map(|cost| cost.instance_id.as_str())
            .collect::<Vec<_>>();
        if actual_conspire.len() != conspire_sources.len()
            || !actual_conspire.iter().all(|instance| conspire_sources.contains(*instance))
            || actual_replicate.ne(replicate_price_spell) || actual_paid_entry.ne(paid_entry_price_spell)
        {
            return Err(invalid("executable keyword cast price has no exact source slot"));
        }
        if actual_per_target_price != per_target_price
            || abilities != represented || room_marker != card.printed_room_faces().is_some()
            || keywords != card.keywords.iter().collect()
            || enchant != card.aura_enchant.as_ref().map(|aura| aura.ability.as_str())
            || kicker != actual_kicker
            || equip != [
                card.abilities.iter().any(crate::validation::ordinary_equip),
                secondary.is_some_and(|face| face.abilities.iter().any(crate::validation::ordinary_equip)),
            ]
        {
            return Err(invalid(
                "source slots do not cover the exact native abilities, Enchant or printed keywords",
            ));
        }
        Ok(())
    }
}

pub fn is_admitted_face(face_id: &str, schema_version: u16) -> bool {
    is_admitted_slot_face(face_id, schema_version)
}

pub fn is_cycling(definition: &AbilityDefinition) -> bool {
    is_cycling_activation(definition)
}

pub fn has_scry(definition: &AbilityDefinition) -> Result<bool, ArtifactError> {
    ability_has_scry(definition, &|reason| ArtifactError::new(reason.to_owned()))
}

fn valid_attached_goad_pair(card: &CardDefinition, slots: &[SourceSlot], child: &SourceSlot, version: u16) -> bool {
    use np_program_mechanics::artifacts::{AbilityKind, AttachedGoadSubtype, RecipientBinding};
    let Some(line @ 1..) = child.source_line else { return false };
    let key = format!("{}:static:front:n{line}", card.id);
    let plain = |slot: &SourceSlot| matches!(&slot.representation, SlotRepresentation::Ability {
        keywords, equip: false, scry: false, cycling: false, ..
    } if keywords.is_empty());
    if version != 6 || card.token || child.face_id != "front" || !plain(child)
        || child.key != format!("{key}:attached-goad")
        || !slots.iter().any(|s| s.key == key && s.face_id == child.face_id
            && s.source_line == child.source_line && plain(s))
    {
        return false;
    }
    let Some(pair) = card.abilities.windows(2).find(|pair| pair[0].id == key && pair[1].id == child.key)
        else { return false };
    if pair.iter().any(|a| !a.has_no_extras() || a.has_mode_shape() || !a.target_groups.is_empty()) {
        return false;
    }
    let attached = |binding: &RecipientBinding| matches!(binding, RecipientBinding::AttachedObject { .. });
    let primary = match &pair[0].kind {
        AbilityKind::Continuous { modifier } => attached(&modifier.recipients),
        AbilityKind::QualifiedContinuous { modifier } => attached(&modifier.base.recipients),
        AbilityKind::QualifiedContinuousGroup { modifiers } =>
            modifiers.len() == 2 && modifiers.iter().all(|m| attached(&m.base.recipients)),
        _ => false,
    };
    let source = match pair[1].kind {
        AbilityKind::AttachedGoad { source_subtype: AttachedGoadSubtype::Equipment } =>
            card.has_type(CardType::Artifact) && card.subtypes.iter().any(|s| s == "equipment")
                && card.aura_enchant.is_none(),
        AbilityKind::AttachedGoad { source_subtype: AttachedGoadSubtype::Aura } =>
            card.has_type(CardType::Enchantment) && card.subtypes.iter().any(|s| s == "aura")
                && card.aura_enchant.as_ref().is_some_and(|a| a.predicate.is_some() && a.player.is_none()),
        _ => false,
    };
    primary && source
}

pub fn ordinary_equip_flag(ability: &AbilityDefinition) -> bool {
    crate::validation::ordinary_equip(ability)
}

pub fn build_card_slots(
    card: &CardDefinition,
    stock_preflight_program_fingerprint: String,
    implicit_permanent_spell: bool,
    slots: Vec<SourceSlot>,
    schema_version: u16,
) -> Result<CardSlots, ArtifactError> {
    let candidate = CardSlots {
        oracle_id: card.id.clone(),
        card_program_fingerprint: card.source.card_program_fingerprint.clone(),
        stock_preflight_program_fingerprint,
        implicit_permanent_spell,
        slots,
    };
    let raw_card =
        serde_json::to_value(card).map_err(|err| ArtifactError::new(format!("{}: {err}", card.id)))?;
    candidate.verify(card, &raw_card, schema_version)?;
    Ok(candidate)
}

pub fn build_receipt(
    profile: CapabilityProfile,
    cards: Vec<CardSlots>,
) -> Result<SourceSlotReceipt, ArtifactError> {
    let mut receipt = SourceSlotReceipt {
        schema_version: 1,
        stock_preflight_schema_version: 3,
        profile,
        cards,
        receipt_sha256: String::new(),
    };
    receipt.receipt_sha256 = fingerprint(&receipt, "receipt_sha256")?;
    Ok(receipt)
}

fn token_trigger_amount(ability: &AbilityDefinition) -> Option<i32> {
    use np_program_mechanics::artifacts::{AbilityKind, ManaColor, ManaRetention, Operation, TriggerEvent, quantity::AmountExpr};
    let [Operation::AddMana {
        color: ManaColor::Red, amount: AmountExpr::Fixed(n @ (1 | 2 | 4)),
        retain_until: ManaRetention::EndOfCombat, spend_restriction: None, recipient: None,
    }] = ability.instructions.as_slice() else { return None };
    (matches!(ability.kind, AbilityKind::Triggered { event: TriggerEvent::SelfAttacked })
        && ability.costs.is_none() && !ability.has_mode_shape() && ability.targets.is_empty()
        && ability.target_groups.is_empty()).then_some(*n)
}

// A derivative is outside the parent card wire. Check its own original bytes
// at pack verification, before the ordinary token address and digest checks.
fn verify_token_trigger_slots(
    slots: &CardSlots, card: &CardDefinition, tokens: &[np_program_mechanics::artifacts::TokenDefinition], wire: &Value,
) -> Result<(), ArtifactError> {
    let invalid = || ArtifactError::new(format!("{}: unbound granted token trigger", card.id));
    let mut required = std::collections::BTreeSet::new();
    if let Some(face) = &card.secondary_face {
        for creator in &face.abilities {
            if !matches!(creator.kind, np_program_mechanics::artifacts::AbilityKind::Activated { .. }) { continue; }
            let [np_program_mechanics::artifacts::Operation::CreateToken { token: id, count: 1, .. }] = creator.instructions.as_slice()
                else { continue };
            let Some(derived) = tokens.iter().find(|t| t.id == *id) else { return Err(invalid()) };
            if let [child] = derived.abilities.as_slice()
                && token_trigger_amount(child).is_some()
            {
                required.insert(creator.id.as_str());
            }
        }
    }
    for slot in &slots.slots {
        let SlotRepresentation::TokenGrantedTrigger { parent, token, amount, wire_sha256 } =
            &slot.representation else { continue };
        let (index, derived) = tokens.iter().enumerate()
            .find(|(_, t)| t.id == *token).ok_or_else(invalid)?;
        let [child] = derived.abilities.as_slice() else { return Err(invalid()) };
        let original = &wire["token_definitions"][index];
        let raw = &original["abilities"][0];
        if !required.remove(parent.as_str()) || derived.parent_card != card.id
            || derived.parent_ability != *parent || child.id != format!("{token}:triggered:0")
            || token_trigger_amount(child) != Some(*amount)
            || original["id"].as_str() != Some(token.as_str())
            || original["parent_card"].as_str() != Some(card.id.as_str())
            || original["parent_ability"].as_str() != Some(parent.as_str())
            || raw["id"].as_str() != Some(child.id.as_str()) || fingerprint(raw, "")? != *wire_sha256
        {
            return Err(invalid());
        }
    }
    if !required.is_empty() { return Err(invalid()); }
    Ok(())
}

fn verify_derivative_ability_slots(
    slots: &CardSlots, card: &CardDefinition, tokens: &[np_program_mechanics::artifacts::TokenDefinition], wire: &Value,
) -> Result<(), ArtifactError> {
    let invalid = || ArtifactError::new(format!("{}: unbound derivative ability source slot", card.id));
    let mut represented = BTreeSet::new();
    for slot in &slots.slots {
        let SlotRepresentation::DerivativeAbility { parent, token, child, wire_sha256 } =
            &slot.representation else { continue };
        let (index, derivative) = tokens.iter().enumerate()
            .find(|(_, definition)| definition.id == *token).ok_or_else(invalid)?;
        let child_index = child.child_index(derivative, &slot.key).ok_or_else(invalid)?;
        let nested = card.abilities.iter().chain(
            card.secondary_face.iter().flat_map(|face| &face.abilities),
        ).find(|ability| ability.id == *parent).and_then(|creator| {
            if *child == DerivativeAbilityKind::SacrificeMana && creator.has_mode_shape() {
                let (_, root) = DerivativeAbilityKind::modal_sacrifice_mana_address(
                    creator, &derivative.id,
                )?;
                np_program_mechanics::artifacts::instruction_path::InstructionPath::flat(root)
            } else {
                child.graveyard_exile_creator_path(creator, &derivative.id)
            }
        });
        let original = &wire["token_definitions"][index];
        let raw = &original["abilities"][child_index];
        if derivative.parent_card != card.id || derivative.parent_ability != *parent
            || (!child.is_role() && derivative.instruction_path != nested)
            || original["id"].as_str() != Some(token.as_str())
            || original["parent_card"].as_str() != Some(card.id.as_str())
            || original["parent_ability"].as_str() != Some(parent.as_str())
            || raw["id"].as_str() != Some(derivative.abilities[child_index].id.as_str())
            || fingerprint(raw, "")? != *wire_sha256 || !represented.insert((token.as_str(), *child))
        {
            return Err(invalid());
        }
    }
    for derivative in tokens.iter().filter(|token| token.parent_card == card.id) {
        let mut creators = card.abilities.iter().chain(
            card.secondary_face.iter().flat_map(|face| face.abilities.iter()),
        );
        let Some(creator) = creators.find(|source| source.id == derivative.parent_ability) else {
            continue;
        };
        // A modal mana token uses a flat path within its mode. Its source
        // proof is mandatory even though it has no nested triggered child.
        if DerivativeAbilityKind::SacrificeMana.child_index(derivative, "").is_some()
            && let Some((_, root)) = DerivativeAbilityKind::modal_sacrifice_mana_address(
            creator, &derivative.id,
        ) {
            let kind = DerivativeAbilityKind::SacrificeMana;
            if derivative.instruction_path != np_program_mechanics::artifacts::instruction_path::InstructionPath::flat(root)
                || !represented.contains(&(derivative.id.as_str(), kind))
            {
                return Err(invalid());
            }
            continue;
        }
        if derivative.instruction_path.is_some() && derivative.subtypes != ["aura", "role"] {
            let kind = DerivativeAbilityKind::Triggered;
            let exact_nested = kind.graveyard_exile_creator_path(creator, &derivative.id)
                .is_some_and(|path| derivative.instruction_path.as_ref() == Some(&path));
            if exact_nested && derivative.abilities.iter().any(|ability|
                matches!(ability.kind, np_program_mechanics::artifacts::AbilityKind::Triggered { .. }))
                && !represented.contains(&(derivative.id.as_str(), kind))
            {
                return Err(invalid());
            }
            continue;
        }
        if DerivativeAbilityKind::EquipmentAttack.child_index(derivative, "").is_some()
            && DerivativeAbilityKind::EquipmentAttack.creator_root(creator, &derivative.id).is_none()
        {
            return Err(invalid());
        }
        for child in [DerivativeAbilityKind::EquipmentStatic, DerivativeAbilityKind::EquipmentEquip,
            DerivativeAbilityKind::EquipmentAttack, DerivativeAbilityKind::EquipmentEquipAfterAttack,
            DerivativeAbilityKind::RoleModifier, DerivativeAbilityKind::RoleDeparture,
            DerivativeAbilityKind::SacrificeMana] {
            if child.creator_root(creator, &derivative.id).is_some() && child.child_index(derivative, "").is_some()
                && !represented.contains(&(derivative.id.as_str(), child))
            {
                return Err(invalid());
            }
        }
        if let [child] = derivative.abilities.as_slice()
            && (child.id.starts_with(&format!("{}:granted:", derivative.id))
                || child.id == format!("{}:departure", derivative.id)
                || (matches!(creator.kind, np_program_mechanics::artifacts::AbilityKind::Triggered {
                    event: np_program_mechanics::artifacts::TriggerEvent::SelfRoomUnlocked { door: Some(_) },
                }) && exact_self_death_damage_child(derivative, child))
                || (attack_life_token_creator(creator) && exact_attack_gain_life_child(derivative, child))
                || ((paid_power_token_creator(creator)
                        || DerivativeAbilityKind::Triggered.creator_root(creator, &derivative.id) == Some(1))
                    && child.id == format!("{}:triggered:0", derivative.id)
                    && child.instructions == [np_program_mechanics::artifacts::Operation::GainLife { amount: 1 }]))
            && DerivativeAbilityKind::Triggered.creator_root(creator, &derivative.id).is_some()
            && !represented.contains(&(derivative.id.as_str(), DerivativeAbilityKind::Triggered))
        {
            return Err(invalid());
        }
    }
    for &(token, kind) in &represented {
        let companion = match kind {
            DerivativeAbilityKind::Triggered | DerivativeAbilityKind::SacrificeMana
            | DerivativeAbilityKind::RoleModifier => continue,
            DerivativeAbilityKind::RoleDeparture => DerivativeAbilityKind::RoleModifier,
            DerivativeAbilityKind::EquipmentStatic => {
                if represented.contains(&(token, DerivativeAbilityKind::EquipmentEquipAfterAttack)) {
                    DerivativeAbilityKind::EquipmentAttack
                } else {
                    DerivativeAbilityKind::EquipmentEquip
                }
            }
            DerivativeAbilityKind::EquipmentEquip | DerivativeAbilityKind::EquipmentAttack =>
                DerivativeAbilityKind::EquipmentStatic,
            DerivativeAbilityKind::EquipmentEquipAfterAttack => DerivativeAbilityKind::EquipmentAttack,
        };
        if !represented.contains(&(token, companion)) {
            return Err(invalid());
        }
    }
    Ok(())
}

pub fn verify(
    schema_version: u16,
    source_slots: Option<&SourceSlotReceipt>,
    cards: &[CardDefinition],
    token_definitions: &[np_program_ir::artifacts::TokenDefinition],
    profile: CapabilityProfile,
    source_wire: Option<&Value>,
) -> Result<(), ArtifactError> {
    if schema_version < 4 {
        if source_slots.is_some() {
            return Err(ArtifactError::new(
                "Historical packs cannot carry a V4 source-slot receipt",
            ));
        }
        return Ok(());
    }
    let receipt = source_slots
        .as_ref()
        .ok_or_else(|| ArtifactError::new("V4 pack lacks the fresh stock source-slot receipt"))?;
    let wire =
        source_wire.ok_or_else(|| ArtifactError::new("Missing verified original V4 wire"))?;
    let raw_cards = wire["cards"]
        .as_array()
        .ok_or_else(|| ArtifactError::new("Missing original V4 card rows"))?;
    if receipt.schema_version != 1
        || receipt.stock_preflight_schema_version != 3
        || receipt.profile != profile
        || receipt.cards.len() != cards.len()
        || raw_cards.len() != cards.len()
        || fingerprint(&wire["source_slots"], "receipt_sha256")? != receipt.receipt_sha256
    {
        return Err(ArtifactError::new(
            "Invalid or profile-mismatched V4 source-slot receipt",
        ));
    }
    for ((slot, card), raw) in receipt.cards.iter().zip(cards).zip(raw_cards) {
        slot.verify(card, raw, schema_version)?;
        verify_token_trigger_slots(slot, card, token_definitions, wire)?;
        if schema_version == 6 {
            verify_derivative_ability_slots(slot, card, token_definitions, wire)?;
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    #[test]
    fn creature_exile_derivative_requires_its_exact_nested_address() {
        use np_program_mechanics::artifacts::instruction_path::{EffectCondition, InstructionBranch, InstructionPath};
        use np_program_mechanics::artifacts::{AbilityKind, ActivationAccess, ActivationResult, ActivationSpec, ManaColor, Operation}; use crate::test_support::fixture_ability;
        use np_game_types::object::Zone;

        let parent = "a:ability:ab1";
        let path = InstructionPath::flat(0).unwrap().child(InstructionBranch::Sequence, 1).unwrap()
            .child(InstructionBranch::Then, 0).unwrap();
        let id = np_program_mechanics::artifacts::derivative_address::derivative_id(parent, &path).unwrap();
        let mut activation = ActivationSpec::from_v1(ManaColor::Green);
        activation.access = ActivationAccess::BattlefieldController;
        activation.result = ActivationResult::Stack;
        let mut creator = fixture_ability(parent, AbilityKind::Activated { activation }, vec![], vec![
            Operation::Sequence { body: vec![
                Operation::Exile { target: 0 },
                Operation::Conditional {
                    condition: EffectCondition::PriorZoneCardType {
                        slot: 0, origin: Zone::Graveyard, card_type: CardType::Creature,
                    },
                    then_body: vec![Operation::CreateToken {
                        token: id.clone(), count: 1, recipient: None, tapped: false,
                        attacking: false, cleanup: None,
                    }],
                    else_body: vec![],
                },
            ] },
        ]);
        let kind = DerivativeAbilityKind::Triggered;
        assert_eq!(kind.graveyard_exile_creator_path(&creator, &id), Some(path));
        assert!(kind.graveyard_exile_creator_path(&creator, "token:a:ability:ab1:0").is_none());
        let Operation::Sequence { body } = &mut creator.instructions[0] else { unreachable!() };
        body.swap(0, 1);
        assert!(kind.graveyard_exile_creator_path(&creator, &id).is_none());
    }

    use super::*;
    use np_program_mechanics::artifacts::*;

    #[derive(serde::Serialize)]
    struct Pack {
        schema_version: u16,
        fingerprint: String,
        provenance: np_program_mechanics::artifacts::PackProvenance,
        cards: Vec<CardDefinition>,
        decks: Vec<np_program_mechanics::artifacts::DeckDefinition>,
        token_definitions: Vec<TokenDefinition>,
        emblems: Vec<np_program_mechanics::artifacts::EmblemDefinition>,
        source_slots: Option<SourceSlotReceipt>,
        registered_decks: Vec<crate::registration::RegisteredDeck>,
    }
    fn verify_pack(pack: &Pack, profile: CapabilityProfile, wire: Option<&Value>) -> Result<(), ArtifactError> {
        verify(pack.schema_version, pack.source_slots.as_ref(), &pack.cards, &pack.token_definitions, profile, wire)
    }

    fn sample_slot(key: &str, face_id: &str, source_line: Option<u32>) -> SourceSlot {
        SourceSlot {
            key: key.into(),
            face_id: face_id.into(),
            source_line,
            representation: SlotRepresentation::PrintedKeywords {
                keywords: vec![Keyword::Flying],
                equip: false,
            },
        }
    }

    #[test]
    fn modal_sacrifice_mana_slots_reject_the_wrong_mode_root_and_line() {
        use np_program_mechanics::artifacts::{AbilityKind,ModeDefinition,Operation};
        use crate::test_support::fixture_ability;
        use np_program_mechanics::artifacts::cost::ModeId;
        use np_program_mechanics::artifacts::derivative_address::derivative_id_for_mode;
        use np_program_mechanics::artifacts::instruction_path::InstructionPath;
        let mut creator=fixture_ability("modal:source",AbilityKind::Spell,vec![],vec![]);
        creator.mode_count = Some(1);
        let path=InstructionPath::flat(0).unwrap();
        let id=derivative_id_for_mode(&creator.id,1,&path).unwrap();
        let exact=Operation::CreateToken { token:id.clone(),count:1,recipient:None,tapped:false,attacking:false,cleanup:None };
        creator.modes=vec![
            ModeDefinition {id:ModeId(0),targets:vec![],target_groups:vec![],distinct_this_turn:false,
                instructions:vec![Operation::Draw {amount:1}]},
            ModeDefinition {id:ModeId(1),targets:vec![],target_groups:vec![],distinct_this_turn:false,
                instructions:vec![exact.clone()]},
        ];
        let child=DerivativeAbilityKind::SacrificeMana;
        assert_eq!(child.creator_root(&creator,&id),Some(0));
        assert!(child.parent_line_matches_derivative(&creator,&id,3,5));
        assert!(!child.parent_line_matches_derivative(&creator,&id,3,4));
        creator.modes[0].instructions=vec![exact.clone()];
        assert_eq!(child.creator_root(&creator,&id),None);
        creator.modes[0].instructions=vec![Operation::Draw {amount:1}];
        creator.modes[1].instructions.insert(0,Operation::Draw {amount:1});
        assert_eq!(child.creator_root(&creator,&id),None);
    }

    #[test]
    fn saga_copy_companions_verify_exact_chapter_count_and_cast_scope() {
        use np_program_mechanics::artifacts::{AbilityKind,Operation,TriggerEvent};
        use np_program_mechanics::artifacts::instruction::{DelayedScheduleTiming,NextCastSpellScope,StackCopySource,StackCopyTargetMode};
        let id="test:saga:chapter";
        let child_id=format!("{id}:delayed:0");
        let copy=Operation::CopyStackItem {source:StackCopySource::EventSpellCopySource,target_mode:StackCopyTargetMode::Retarget};
        for chapter in [2u8,3] {
            let parent=crate::test_support::fixture_ability(id,
                AbilityKind::Triggered {event:TriggerEvent::SagaChapter {chapter}},vec![],
                vec![Operation::ScheduleDelayedTrigger {timing:DelayedScheduleTiming::SameTurnNextSpellCast {
                    scope:NextCastSpellScope::InstantOrSorcery,maximum_mana_value:None,
                },ability_id:child_id.clone(),bind_source:false,object_binding:None}]);
            let mut child=crate::test_support::fixture_ability(child_id.clone(),
                AbilityKind::Triggered {event:TriggerEvent::DelayedBoundary},vec![],
                vec![copy.clone();usize::from(chapter-1)]);
            assert!(verify_scheduled_companion(&parent,&child,0));
            assert!(!verify_scheduled_companion(&parent,&child,1));
            child.instructions.push(copy.clone());
            assert!(!verify_scheduled_companion(&parent,&child,0));
            child.instructions.pop();
            let mut wrong=parent;
            let Operation::ScheduleDelayedTrigger {timing,..}=&mut wrong.instructions[0] else {panic!()};
            *timing=DelayedScheduleTiming::SameTurnNextSpellCast {scope:NextCastSpellScope::Any,maximum_mana_value:None};
            assert!(!verify_scheduled_companion(&wrong,&child,0));
        }
    }

    #[test]
    fn combat_copy_and_equipped_return_companions_reject_forged_body_and_counterpart() {
        use np_program_mechanics::artifacts::instruction::{
            DelayedFixedObjectAction, DelayedObjectBinding, DelayedScheduleTiming, NextCastSpellScope,
            StackCopySource, StackCopyTargetMode,
        };
        use np_program_mechanics::artifacts::{AbilityKind, Operation, TriggerEvent};
        use np_program_mechanics::event_spec::{
            Cardinality, SelfCombatDamageRecipient, SourceRoster, Subscription, Timing,
            death_observers::{DiesObserverFilter, DiesSubjectFilter},
        };
        let key = "fixture:trigger:front:n2";
        let child_key = format!("{key}:delayed:0");
        for equipped in [false, true] {
            let (event, timing, binding, action) = if equipped {
                (TriggerEvent::DiesObserverFiltered {
                    source: SourceRoster::Battlefield,
                    filter: DiesObserverFilter { subject: DiesSubjectFilter::AttachedToSource,
                        ..DiesObserverFilter::default() },
                    intervening: None,
                }, DelayedScheduleTiming::NextEndStep,
                Some(DelayedObjectBinding::EquippedCreatureDeathArrival),
                Operation::ApplyDelayedReferredObject {
                    action: DelayedFixedObjectAction::ReturnDeathArrivalToOwnerBattlefield,
                })
            } else {
                (TriggerEvent::Subscription(Subscription {
                    source: SourceRoster::Battlefield, cardinality: Cardinality::EachMember,
                    timing: Timing::SelfCombatDamage {
                        recipient: SelfCombatDamageRecipient::Player, opponents_only: false,
                    }, limit: None, intervening: None,
                }), DelayedScheduleTiming::SameTurnNextSpellCast {
                    scope: NextCastSpellScope::InstantOrSorcery, maximum_mana_value: None,
                }, None, Operation::CopyStackItem {
                    source: StackCopySource::EventSpellCopySource, target_mode: StackCopyTargetMode::Retarget,
                })
            };
            let parent = crate::test_support::fixture_ability(key, AbilityKind::Triggered { event }, vec![], vec![
                Operation::ScheduleDelayedTrigger {
                    timing, ability_id: child_key.clone(), bind_source: false, object_binding: binding,
                },
            ]);
            let child = crate::test_support::fixture_ability(&child_key,
                AbilityKind::Triggered { event: TriggerEvent::DelayedBoundary }, vec![], vec![action]);
            assert!(verify_scheduled_companion(&parent, &child, 0));
            assert!(!verify_scheduled_companion(&parent, &child, 1));
            let mut forged = child.clone();
            forged.instructions.push(Operation::Draw { amount: 1 });
            assert!(!verify_scheduled_companion(&parent, &forged, 0));
            let mut wrong_event = parent.clone();
            wrong_event.kind = AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield };
            assert!(!verify_scheduled_companion(&wrong_event, &child, 0));
        }
    }

    #[test]
    fn delayed_discard_source_slot_binds_owner_line_face_kind_and_wire() {
        use np_program_mechanics::artifacts::instruction::DelayedScheduleTiming;
        use np_program_mechanics::artifacts::{AbilityKind, Operation, TriggerEvent};
        use np_game_types::object::Zone;
        let id = "00000000-0000-0000-0000-000000000051";
        let mut card = sample_card(id, vec![CardType::Instant], vec![], vec![], None);
        let parent = format!("{}:trigger:front:n2", card.id);
        let child = format!("{parent}:delayed:1");
        let mut source = crate::test_support::fixture_ability(&parent,
            AbilityKind::Triggered { event: TriggerEvent::SelfDiscardedByOpponentEffect }, vec![], vec![]);
        source.instructions = vec![Operation::GainLife { amount: 2 }, Operation::ScheduleDelayedTrigger {
            timing: DelayedScheduleTiming::NextEndStep, ability_id: child.clone(), bind_source: true,
            object_binding: None,
        }];
        let mut result = crate::test_support::fixture_ability(&child,
            AbilityKind::Triggered { event: TriggerEvent::DelayedBoundary }, vec![], vec![]);
        result.instructions = vec![Operation::MoveSourceToOwnerZone { destination: Zone::Hand, position: None }];
        card.abilities.extend([source, result]);
        let slots: Vec<_> = card.abilities.iter().map(|ability| SourceSlot {
            key: ability.id.clone(), face_id: "front".to_owned(), source_line: Some(2),
            representation: SlotRepresentation::Ability {
                keywords: vec![], equip: false, scry: false, cycling: false,
                wire_sha256: ability_wire_sha256(ability),
            },
        }).collect();
        let verify = |card, slots| build_card_slots(card, "1".repeat(64), false, slots, 6);
        assert!(verify(&card, slots.clone()).is_ok());
        for bad in 0..4 {
            let mut slots = slots.clone();
            match bad {
                0 => slots[1].source_line = Some(1),
                1 => slots[1].face_id = "back".into(),
                2 => slots[1].key = format!("{parent}:delayed:0"),
                _ => if let SlotRepresentation::Ability { wire_sha256, .. } = &mut slots[1].representation {
                    *wire_sha256 = "0".repeat(64);
                },
            }
            assert!(verify(&card, slots).is_err());
        }
        let mut wrong = card.clone();
        wrong.abilities[1].kind = AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield };
        let mut slots = slots;
        if let SlotRepresentation::Ability { wire_sha256, .. } = &mut slots[1].representation {
            *wire_sha256 = ability_wire_sha256(&wrong.abilities[1]);
        }
        assert!(verify(&wrong, slots).is_err());
    }

    #[test]
    fn role_creator_address_binds_the_exact_executable_mode_and_root() {
        use np_program_mechanics::artifacts::{AbilityKind, ModeDefinition, ModeId, Operation, TargetRequirement, TriggerEvent};
        use np_program_mechanics::artifacts::instruction_path::InstructionPath;
        let mut creator = scry_spell("card:trigger:front:n1");
        creator.kind = AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield };
        creator.instructions.clear();
        let path = InstructionPath::flat(0).unwrap();
        let token = np_program_mechanics::artifacts::derivative_address::derivative_id_for_mode(
            &creator.id, 1, &path,
        ).unwrap();
        let modal = |id, instruction, targets| ModeDefinition {
            id: ModeId(id), targets, instructions: vec![instruction],
            target_groups: vec![], distinct_this_turn: false,
        };
        creator.modes = vec![
            modal(0, Operation::Draw { amount: 1 }, vec![]),
            modal(1, Operation::CreateAttachedRoleToken { token: token.clone(), target: 0 },
                vec![TargetRequirement::Creature]),
        ];
        assert_eq!(DerivativeAbilityKind::role_creator_address(&creator, &token), Some((Some(1), 0)));
        creator.modes.swap(0, 1);
        assert_eq!(DerivativeAbilityKind::role_creator_address(&creator, &token), None);
        creator.modes.swap(0, 1);
        let role = creator.modes[1].instructions[0].clone();
        creator.modes[1].instructions.insert(0, Operation::Draw { amount: 1 });
        assert_eq!(DerivativeAbilityKind::role_creator_address(&creator, &token), None);
        creator.modes[1].instructions = vec![role.clone()];
        creator.modes[0].instructions = vec![role];
        assert_eq!(DerivativeAbilityKind::role_creator_address(&creator, &token), None);
    }

    #[test]
    fn role_source_slot_requires_the_real_modifier_and_wire_digest() {
        use np_program_mechanics::artifacts::{AbilityKind, ControllerRelation, Keyword, Operation, TargetRequirement,
            TokenDefinition, TriggerEvent};
        use np_program_mechanics::artifacts::continuous::{ContinuousModifier, RecipientBinding};
        use np_program_mechanics::layer_spec::Modifier;

        let id = "00000000-0000-0000-0000-000000000003";
        let parent = format!("{id}:trigger:front:n1");
        let token_id = format!("token:{parent}:0");
        let key = format!("{id}:static:front:n1:role:1");
        let mut creator = scry_spell(&parent);
        creator.kind = AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield };
        creator.targets = vec![TargetRequirement::Creature];
        creator.instructions = vec![Operation::CreateAttachedRoleToken { token: token_id.clone(), target: 0 }];
        let mut modifier = scry_spell(&format!("{token_id}:role:modifier"));
        modifier.kind = AbilityKind::Continuous { modifier: ContinuousModifier {
            recipients: RecipientBinding::AttachedObject {
                predicate: np_program_mechanics::artifacts::attachment::creature_predicate(ControllerRelation::Any, false),
            },
            modifier: Modifier {
                power: 1, toughness: 1, keywords: vec![Keyword::Trample],
                granted_abilities: vec![], remove_keywords: vec![], protection: vec![],
            },
        }};
        modifier.instructions.clear();
        let derivative = TokenDefinition {
            id: token_id.clone(), parent_card: id.into(), parent_ability: parent.clone(),
            instruction_path: None, definition_sha256: String::new(),
            name: "Monster".into(), card_types: vec![CardType::Enchantment], legendary: false,
            subtypes: vec!["aura".into(), "role".into()], colors: vec![], power: None,
            toughness: None, keywords: vec![], abilities: vec![modifier.clone()],
        };
        let implicit_spell = crate::test_support::fixture_ability(
            format!("{id}:spell:front"), AbilityKind::Spell, vec![], vec![],
        );
        let card = sample_card(id, vec![CardType::Creature], vec![],
            vec![implicit_spell, creator.clone()], None);
        let mut source = sample_slot(&parent, "front", Some(1));
        source.representation = SlotRepresentation::Ability {
            keywords: vec![], equip: false, scry: false, cycling: false,
            wire_sha256: fingerprint(&serde_json::to_value(creator).unwrap(), "").unwrap(),
        };
        let mut child = sample_slot(&key, "front", Some(1));
        child.representation = SlotRepresentation::DerivativeAbility {
            parent, token: token_id, child: DerivativeAbilityKind::RoleModifier,
            wire_sha256: fingerprint(&serde_json::to_value(modifier).unwrap(), "").unwrap(),
        };
        let slots = build_card_slots(&card, hex64('c'), true, vec![source, child], 6).unwrap();
        let wire = serde_json::json!({"token_definitions":[&derivative]});
        let verify = |slots: &CardSlots, wire: &Value| {
            verify_derivative_ability_slots(slots, &card, std::slice::from_ref(&derivative), wire)
        };
        assert!(verify(&slots, &wire).is_ok());
        let mut missing = slots.clone();
        missing.slots.retain(|slot| slot.key != key);
        assert!(verify(&missing, &wire).is_err());
        let mut forged = wire.clone();
        forged["token_definitions"][0]["abilities"][0]["kind"]["modifier"]["modifier"]["power"] =
            serde_json::json!(2);
        assert!(verify(&slots, &forged).is_err());
    }

    #[test]
    fn sacrifice_mana_slot_requires_exact_middle_creator_and_one_colorless() {
        use np_program_mechanics::artifacts::{ActivationSpec, ManaColor, ObjectPredicate, Operation, RecipientRef,
            TargetRequirement, TokenDefinition};
        use np_program_mechanics::artifacts::private_selection::{ApnapAction, ApnapSelection, ApnapZone};
        use np_game_types::object::Zone;
        let id = "00000000-0000-0000-0000-000000000051";
        let parent = format!("{id}:spell:front");
        let token_id = format!("token:{parent}:1");
        let key = format!("{id}:ability:granted:front:n2:token:1");
        let mut creator = scry_spell(&parent);
        creator.targets = vec![TargetRequirement::OpponentPlayer];
        creator.instructions = vec![
            Operation::ChooseCardsApnap { selection: ApnapSelection {
                players: RecipientRef::AnnouncedTarget { slot: 0 },
                zone: ApnapZone::Graveyard,
                predicate: ObjectPredicate { zones: vec![Zone::Graveyard], ..Default::default() },
                count: 1, count_expr: None, alternative_discard: None, minimum: None,
                hidden: false, action: ApnapAction::Exile,
            }},
            Operation::CreateToken { token: token_id.clone(), count: 1, recipient: None,
                tapped: false, attacking: false, cleanup: None },
            Operation::Draw { amount: 1 },
        ];
        let mut child = scry_spell(&format!("{token_id}:mana:0"));
        child.instructions.clear();
        let mut activation = ActivationSpec::from_v1(ManaColor::Colorless);
        activation.cost.tap_source = false;
        activation.cost.sacrifice_source = true;
        child.kind = np_program_mechanics::artifacts::AbilityKind::Activated { activation };
        let mut derivative = TokenDefinition {
            id: token_id.clone(), parent_card: id.into(), parent_ability: parent.clone(),
            instruction_path: None, definition_sha256: String::new(),
            name: "Eldrazi Scion Token".into(), card_types: vec![CardType::Creature],
            legendary: false, subtypes: vec!["eldrazi".into(), "scion".into()],
            colors: vec![], power: Some(1), toughness: Some(1), keywords: vec![],
            abilities: vec![child.clone()],
        };
        let card = sample_card(id, vec![CardType::Instant], vec![], vec![creator.clone()], None);
        let mut source = sample_slot(&parent, "front", Some(2));
        source.representation = SlotRepresentation::Ability {
            keywords: vec![], equip: false, scry: false, cycling: false,
            wire_sha256: fingerprint(&serde_json::to_value(&creator).unwrap(), "").unwrap(),
        };
        let mut slot = sample_slot(&key, "front", Some(2));
        slot.representation = SlotRepresentation::DerivativeAbility {
            parent, token: token_id, child: DerivativeAbilityKind::SacrificeMana,
            wire_sha256: fingerprint(&serde_json::to_value(&child).unwrap(), "").unwrap(),
        };
        let slots = build_card_slots(&card, hex64('c'), false, vec![source, slot], 6).unwrap();
        let read = |slots: &CardSlots, token: &TokenDefinition| {
            let wire = serde_json::json!({"token_definitions":[token]});
            verify_derivative_ability_slots(slots, &card, std::slice::from_ref(token), &wire)
        };
        assert!(read(&slots, &derivative).is_ok());
        let mut missing = slots.clone();
        missing.slots.retain(|slot| slot.key != key);
        assert!(read(&missing, &derivative).is_err());

        creator.instructions.swap(0, 1);
        assert!(DerivativeAbilityKind::SacrificeMana.creator_root(&creator, &derivative.id).is_none());
        let np_program_mechanics::artifacts::AbilityKind::Activated { activation } = &mut derivative.abilities[0].kind
            else { unreachable!() };
        activation.cost.sacrifice_source = false;
        assert!(read(&slots, &derivative).is_err());
    }

    #[test]
    fn native_trigger_derivatives_require_the_bound_attack_or_death_body_and_room_face() {
        use np_program_mechanics::event_spec::{Cardinality, SourceRoster, SubjectRelation, Subscription, Timing, ZoneTiming};
        use np_game_types::object::RoomDoor;
        use np_game_types::object::Zone;
        use np_program_mechanics::artifacts::{AbilityKind, CardFaceDefinition, CardLayout, ObjectPredicate, Operation,
            TargetRequirement, TokenDefinition, TriggerEvent};

        let id = "00000000-0000-0000-0000-000000000052";
        let parent = format!("{id}:trigger:Left Door:n1");
        let token_id = format!("token:{parent}:0");
        let mut left = scry_spell(&parent);
        left.kind = AbilityKind::Triggered { event: TriggerEvent::SelfRoomUnlocked { door: Some(RoomDoor::Left) } };
        left.instructions = vec![Operation::CreateToken { token: token_id.clone(), count: 3,
            recipient: None, tapped: false, attacking: false, cleanup: None }];
        let mut room = sample_card(id, vec![CardType::Enchantment], vec![], vec![left.clone()], None);
        room.name = "Left Door // Right Door".into();
        room.layout = CardLayout::Split;
        room.subtypes = vec!["room".into()];
        room.secondary_face = Some(CardFaceDefinition {
            face_id: "Right Door".into(), name: "Right Door".into(), card_types: vec![CardType::Enchantment],
            legendary: false, basic: false, snow: false, world: false, subtypes: vec!["room".into()],
            power: None, toughness: None, loyalty: None, defense: None, keywords: vec![], colors: vec![],
            mana_cost: None, aura_enchant: None, saga_final_chapter: None, abilities: vec![],
        });
        assert!(room_token_creator_on_own_face(&room, &left, "Left Door"));
        assert!(!room_token_creator_on_own_face(&room, &left, "Right Door"));

        let mut trigger = scry_spell(&format!("{token_id}:triggered:0"));
        trigger.kind = AbilityKind::Triggered { event: TriggerEvent::Subscription(Subscription {
            source: SourceRoster::Battlefield,
            timing: Timing::Zone {
                transition: ZoneTiming::Dies, subject: SubjectRelation::Source,
                predicate: ObjectPredicate { zones: vec![Zone::Battlefield], ..Default::default() },
                token: None, mana_value_at_most: None, equipped: None,
            },
            cardinality: Cardinality::EachMember, limit: None, intervening: None,
        })};
        trigger.targets = vec![TargetRequirement::AnyTarget];
        trigger.instructions = vec![Operation::Damage { amount: 1, target: 0 }];
        let mut token = TokenDefinition {
            id: token_id, parent_card: id.into(), parent_ability: parent,
            instruction_path: None, definition_sha256: String::new(), name: "Devil Token".into(),
            card_types: vec![CardType::Creature], legendary: false, subtypes: vec!["devil".into()],
            colors: vec![np_program_mechanics::artifacts::ManaColor::Red], power: Some(1), toughness: Some(1),
            keywords: vec![], abilities: vec![trigger],
        };
        assert_eq!(DerivativeAbilityKind::Triggered.child_index(&token, ""), Some(0));
        token.abilities[0].instructions = vec![Operation::Damage { amount: 2, target: 0 }];
        assert_eq!(DerivativeAbilityKind::Triggered.child_index(&token, ""), None);

        token.abilities[0].kind = AbilityKind::Triggered { event: TriggerEvent::SelfAttacked };
        token.abilities[0].instructions = vec![Operation::GainLife { amount: 1 }];
        assert_eq!(DerivativeAbilityKind::Triggered.child_index(&token, ""), None);
        token.abilities[0].targets.clear();
        assert_eq!(DerivativeAbilityKind::Triggered.child_index(&token, ""), Some(0));
        token.abilities[0].instructions = vec![Operation::GainLife { amount: 2 }];
        assert_eq!(DerivativeAbilityKind::Triggered.child_index(&token, ""), None);
    }

    #[test]
    fn derivative_slots_bind_owning_ability_face_line_role_and_wire() {
        use np_program_mechanics::artifacts::{AbilityKind, Operation, TokenDefinition, TriggerEvent};

        let id = "00000000-0000-0000-0000-000000000003";
        let parent = format!("{id}:spell:front");
        let token_id = format!("token:{parent}:0");
        let key = format!("{id}:trigger:front:n1:granted:token:1");
        let mut creator = scry_spell(&parent);
        creator.instructions = vec![Operation::CreateToken {
            token: token_id.clone(), count: 1, recipient: None,
            tapped: false, attacking: false, cleanup: None,
        }];
        let mut child = scry_spell(&format!("{token_id}:granted:{key}"));
        child.kind = AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield };
        let mut derivative = TokenDefinition {
            id: token_id.clone(), parent_card: id.into(), parent_ability: parent.clone(),
            instruction_path: None, definition_sha256: String::new(),
            name: "Test creature token".into(), card_types: vec![CardType::Creature],
            legendary: false, subtypes: vec![], colors: vec![], power: Some(1), toughness: Some(1),
            keywords: vec![], abilities: vec![child.clone()],
        };
        let card = sample_card(id, vec![CardType::Instant], vec![], vec![creator.clone()], None);
        let mut parent_slot = sample_slot(&parent, "front", Some(1));
        parent_slot.representation = SlotRepresentation::Ability {
            keywords: vec![], equip: false, scry: false, cycling: false,
            wire_sha256: fingerprint(&serde_json::to_value(creator).unwrap(), "").unwrap(),
        };
        let mut slot = sample_slot(&key, "front", Some(1));
        slot.representation = SlotRepresentation::DerivativeAbility {
            parent, token: token_id, child: DerivativeAbilityKind::Triggered,
            wire_sha256: fingerprint(&serde_json::to_value(child).unwrap(), "").unwrap(),
        };
        let build = |slot| build_card_slots(
            &card, hex64('c'), false, vec![parent_slot.clone(), slot], 6,
        );
        let mut slots = build(slot.clone()).unwrap();
        let wire = serde_json::json!({"token_definitions": [&derivative]});
        let verify = |slots: &CardSlots, derivative: &TokenDefinition, wire: &Value| {
            verify_derivative_ability_slots(slots, &card, std::slice::from_ref(derivative), wire)
        };
        assert!(verify(&slots, &derivative, &wire).is_ok());
        derivative.instruction_path = np_program_mechanics::artifacts::instruction_path::InstructionPath::flat(0);
        assert!(verify(&slots, &derivative, &wire).is_err());
        derivative.instruction_path = None;
        let mut omitted = slots.clone();
        omitted.slots.retain(|item| item.key != key);
        assert!(verify(&omitted, &derivative, &wire).is_err());
        for (face, line) in [("back", 1), ("front", 2)] {
            let mut wrong = slot.clone();
            wrong.face_id = face.into();
            wrong.source_line = Some(line);
            assert!(build(wrong).is_err());
        }
        let mut changed_wire = wire.clone();
        changed_wire["token_definitions"][0]["abilities"][0]["instructions"] =
            serde_json::json!([{"op": "gain_life", "amount": 1}]);
        assert!(verify(&slots, &derivative, &changed_wire).is_err());
        derivative.parent_ability = "foreign".into();
        assert!(verify(&slots, &derivative, &wire).is_err());
        derivative.parent_ability = card.abilities[0].id.clone();
        let SlotRepresentation::DerivativeAbility { child, .. } = &mut slots.slots[1].representation
            else { unreachable!() };
        *child = DerivativeAbilityKind::EquipmentStatic;
        assert!(verify(&slots, &derivative, &wire).is_err());
    }

    #[test]
    fn qualified_activation_requires_the_exact_named_face() {
        let check = |key: &str, face: &str, version| {
            let mut slot = sample_slot(key, face, Some(2));
            slot.representation = SlotRepresentation::Ability {
                keywords: vec![], equip: false, scry: false, cycling: false,
                wire_sha256: "a".repeat(64),
            };
            let valid = validate_slot_header("card:", &slot, &mut BTreeSet::new(), version, false);
            valid
        };
        assert!(check("card:ability:ab2:face:Moon", "Moon", 6));
        assert!(check("card:ability:ab2", "Moon", 6));
        assert!(!check("card:ability:ab2:face:Sun", "Moon", 6));
        assert!(!check("card:ability:ab2:face:Moon:face:Sun", "Sun", 6));
        assert!(!check("card:ability:ab:face:Moon", "Moon", 6));
        assert!(!check("card:ability:ab2:face:back", "back", 5));
        let wrong_kind = sample_slot("card:ability:ab2:face:Moon", "Moon", Some(2));
        assert!(!validate_slot_header("card:", &wrong_kind, &mut BTreeSet::new(), 6, false));
    }

    #[test]
    fn slot_face_admission_gates_multiface_on_v6() {
        assert!(is_admitted_slot_face("front", 4));
        assert!(is_admitted_slot_face("front", 6));
        for face in [
            "back",
            "transform",
            "melded",
            "adventure",
            "Strength of the Harvest",
            "Dorothea's Retribution",
        ] {
            assert!(!is_admitted_slot_face(face, 5));
            assert!(is_admitted_slot_face(face, 6));
        }
        for invalid in ["", " front", "back ", "a:b", "a\nb"] {
            assert!(!is_admitted_slot_face(invalid, 6));
        }
    }

    #[test]
    fn slot_header_rejects_duplicate_zero_line_and_bad_prefix() {
        let mut seen = BTreeSet::new();
        let valid = sample_slot("card:static:back:n1", "back", Some(1));
        assert!(!validate_slot_header("card:", &valid, &mut seen, 5, false));
        assert!(validate_slot_header("card:", &valid, &mut seen, 6, false));
        assert!(!validate_slot_header("card:", &valid, &mut seen, 6, false));

        let zero_line = sample_slot("card:static:front:n2", "front", Some(0));
        assert!(!validate_slot_header("card:", &zero_line, &mut seen, 6, false));

        let bad_prefix = sample_slot("other:static:front:n1", "front", Some(1));
        assert!(!validate_slot_header("card:", &bad_prefix, &mut seen, 6, false));
    }

    fn hex64(digit: char) -> String {
        digit.to_string().repeat(64)
    }

    fn sample_provenance(id: &str) -> np_program_mechanics::artifacts::CardProvenance {
        np_program_mechanics::artifacts::CardProvenance {
            oracle_source_hash: hex64('a'),
            rulings_source_hash: hex64('b'),
            card_program_fingerprint: format!("{id:0>64}"),
            commander_legal: true,
        }
    }

    fn sample_card(
        id: &str,
        card_types: Vec<CardType>,
        keywords: Vec<Keyword>,
        abilities: Vec<AbilityDefinition>,
        aura_enchant: Option<np_program_mechanics::artifacts::AuraEnchant>,
    ) -> CardDefinition {
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: format!("Test {id}"),
            card_types,
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            token: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords,
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: None,
            aura_enchant,
            abilities,
            source: sample_provenance(&"c".repeat(64)),
            saga_final_chapter: None,
        }
    }

    fn ability_wire_sha256(ability: &AbilityDefinition) -> String {
        fingerprint(&serde_json::to_value(ability).unwrap(), "").unwrap()
    }

    fn sample_pack(cards: Vec<CardDefinition>, receipt: SourceSlotReceipt) -> Pack {
        let profile = receipt.profile;
        Pack {
            schema_version: np_program_mechanics::artifacts::PACK_SCHEMA_VERSION,
            fingerprint: hex64('0'),
            provenance: np_program_mechanics::artifacts::PackProvenance {
                source_revision: "1".repeat(40),
                compiler_version: "oracle-ir-v1301".into(),
                card_program_schema_version: 2,
                profile: profile.name().into(),
                rules_source_sha256: hex64('2'),
                oracle_source_sha256: hex64('3'),
                rulings_source_sha256: hex64('4'),
                capability_registry_fingerprint: hex64('5'),
                capability_evidence_fingerprint: hex64('6'),
                authoring_inputs_sha256: Some(hex64('7')),
                producer_extension_sha256: Some(hex64('8')),
                profile_receipt: None,
            },
            cards,
            decks: Vec::new(),
            token_definitions: Vec::new(),
            emblems: Vec::new(),
            source_slots: Some(receipt),
            registered_decks: Vec::new(),
        }
    }

    fn scry_spell(id: &str) -> AbilityDefinition {
        AbilityDefinition {
            id: id.into(),
            kind: np_program_mechanics::artifacts::AbilityKind::Spell,
            targets: Vec::new(),
            instructions: vec![np_program_mechanics::artifacts::Operation::Library {
                instruction: np_program_mechanics::artifacts::library::LibraryInstruction::Scry { count: 1 },
            }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        }
    }

    fn cycling_ability(id: &str) -> AbilityDefinition {
        AbilityDefinition {
            id: id.into(),
            kind: np_program_mechanics::artifacts::AbilityKind::Activated {
                activation: np_program_mechanics::artifacts::ActivationSpec {
                    access: np_program_mechanics::artifacts::ActivationAccess::CyclingHand,
                    timing: np_program_mechanics::artifacts::ActivationTiming::Priority,
                    cost: np_program_mechanics::artifacts::ActivationCost {
                        mana: np_program_mechanics::artifacts::ManaCost {
                            generic: 2,
                            colored: [0; 6],
                        },
                        tap_source: false,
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
                    result: np_program_mechanics::artifacts::ActivationResult::Stack,
                    spend_restriction: None,
                    requirements: np_program_mechanics::artifacts::ActivationRequirements::default(),
                },
            },
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        }
    }

    fn ordinary_equip_ability(id: &str) -> AbilityDefinition {
        AbilityDefinition {
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            id: id.into(),
            kind: np_program_mechanics::artifacts::AbilityKind::Activated {
                activation: np_program_mechanics::artifacts::ActivationSpec {
                    access: np_program_mechanics::artifacts::ActivationAccess::BattlefieldController,
                    timing: np_program_mechanics::artifacts::ActivationTiming::Sorcery,
                    cost: np_program_mechanics::artifacts::ActivationCost {
                        mana: np_program_mechanics::artifacts::ManaCost {
                            generic: 1,
                            colored: [0; 6],
                        },
                        tap_source: false,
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
                    result: np_program_mechanics::artifacts::ActivationResult::Stack,
                    spend_restriction: None,
                    requirements: np_program_mechanics::artifacts::ActivationRequirements::default(),
                },
            },
            targets: vec![np_program_mechanics::artifacts::TargetRequirement::Object {
                predicate: np_program_mechanics::artifacts::ObjectPredicate {
                    zones: vec![np_game_types::object::Zone::Battlefield],
                    controller: np_program_mechanics::artifacts::ControllerRelation::ContextController,
                    types_all: vec![CardType::Creature],
                    ..np_program_mechanics::artifacts::ObjectPredicate::default()
                },
            }],
            instructions: vec![np_program_mechanics::artifacts::Operation::AttachSource { target: 0 }],
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            target_groups: Vec::new(),
        }
    }

    #[test]
    fn static_composition_receipt_checks_source_coordinates_kinds_and_wire() {
        use np_program_mechanics::artifacts::{AbilityKind, CounterKind, EntryRule, entry::IntrinsicCounterType}; use crate::test_support::fixture_ability;
        let key = "a:static:front:n1";
        let child_key = "a:static:front:n1:intrinsic-lore";
        let parent = fixture_ability(key, AbilityKind::Entry {
            rule: EntryRule::ReadAhead { chapters: vec![1] },
        }, vec![], vec![]);
        let child = fixture_ability(child_key, AbilityKind::Entry {
            rule: EntryRule::IntrinsicCounter {
                counter: CounterKind::Lore, amount: 1, required_type: Some(IntrinsicCounterType::Saga),
            },
        }, vec![], vec![]);
        let mut card = sample_card("a", vec![CardType::Enchantment], vec![], vec![parent, child], None);
        card.subtypes.push("saga".into());
        let make_slot = |card: &CardDefinition| SourceSlot {
            key: key.into(), face_id: "front".into(), source_line: Some(1),
            representation: SlotRepresentation::StaticComposition {
                composition: StaticComposition::ReadAheadLore,
                wire_sha256: card.abilities.iter().map(ability_wire_sha256).collect(),
            },
        };
        let slot = make_slot(&card);
        let build = |card, slot, version| build_card_slots(card, hex64('a'), false, vec![slot], version);
        let receipt = build(&card, slot.clone(), 6).unwrap();
        assert!(build(&card, slot.clone(), 5).is_err());

        let mut wrong_line = slot.clone();
        wrong_line.source_line = Some(2);
        assert!(build(&card, wrong_line, 6).is_err());
        let mut wrong_face = slot.clone();
        wrong_face.face_id = "back".into();
        assert!(build(&card, wrong_face, 6).is_err());
        let mut wrong_key = slot.clone();
        wrong_key.key = child_key.into();
        assert!(build(&card, wrong_key, 6).is_err());
        let mut transposed = slot.clone();
        let SlotRepresentation::StaticComposition { wire_sha256, .. } = &mut transposed.representation
            else { unreachable!() };
        wire_sha256.swap(0, 1);
        assert!(build(&card, transposed, 6).is_err());

        let mut foreign = card.clone();
        foreign.abilities[1].id = "a:static:front:n2:intrinsic-lore".into();
        assert!(build(&foreign, make_slot(&foreign), 6).is_err());
        let mut wrong_kind = card.clone();
        wrong_kind.abilities[1].kind = AbilityKind::Entry {
            rule: EntryRule::ReadAhead { chapters: vec![1] },
        };
        assert!(build(&wrong_kind, make_slot(&wrong_kind), 6).is_err());

        let mut raw = serde_json::to_value(&card).unwrap();
        raw["abilities"][0]["rules"] = serde_json::json!({ "foreign": true });
        assert!(receipt.verify(&card, &raw, 6).is_err());

        let body_slots = card.abilities.iter().map(|ability| SourceSlot {
            key: ability.id.clone(), face_id: "front".into(), source_line: Some(1),
            representation: SlotRepresentation::Ability {
                keywords: vec![], equip: false, scry: false, cycling: false,
                wire_sha256: ability_wire_sha256(ability),
            },
        }).collect();
        assert!(build_card_slots(&card, hex64('a'), false, body_slots, 6).is_err());
    }

    #[test]
    fn evoke_entry_source_slot_rejects_relabeling_and_rehashed_trigger_mutations() {
        use np_program_mechanics::artifacts::{AbilityKind, CastPermission, ManaCost, Operation, TriggerEvent}; use crate::test_support::fixture_ability;
        use np_program_mechanics::artifacts::cast_permissions::evoke_entry_subscription;
        let key = "a:static:front:n2";
        let parent = fixture_ability(key, AbilityKind::CastPermission {
            permission: CastPermission::Evoke {
                mana: ManaCost { generic: 1, colored: [0; 6] }, extended_mana: None,
            },
        }, vec![], vec![]);
        let trigger = fixture_ability(format!("{key}:evoke-entry"), AbilityKind::Triggered {
            event: TriggerEvent::Subscription(evoke_entry_subscription()),
        }, vec![], vec![Operation::SacrificeSourceByCurrentController]);
        let card = sample_card("a", vec![CardType::Creature], vec![], vec![parent, trigger], None);
        let slot = |card: &CardDefinition, composition| SourceSlot {
            key: key.into(), face_id: "front".into(), source_line: Some(2),
            representation: SlotRepresentation::StaticComposition {
                composition, wire_sha256: card.abilities.iter().map(ability_wire_sha256).collect(),
            },
        };
        let bind = |card, slot| build_card_slots(card, hex64('a'), false, vec![slot], 6);
        let receipt = bind(&card, slot(&card, StaticComposition::EvokeManaEntry)).unwrap();
        let pack = sample_pack(vec![card.clone()],
            build_receipt(CapabilityProfile::CommanderReview, vec![receipt]).unwrap());
        let wire = serde_json::to_value(&pack).unwrap();
        verify_pack(&pack, CapabilityProfile::CommanderReview, Some(&wire)).unwrap();

        let mut wrong_line = slot(&card, StaticComposition::EvokeManaEntry);
        wrong_line.source_line = Some(3);
        assert!(bind(&card, wrong_line).is_err());
        assert!(bind(&card, slot(&card, StaticComposition::EvokeHandExileEntry)).is_err());
        let mut altered = card.clone();
        altered.abilities[1].instructions = vec![Operation::SacrificeSource];
        assert!(bind(&altered, slot(&altered, StaticComposition::EvokeManaEntry)).is_err());
        let mut altered = card.clone();
        altered.abilities[1].kind = AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield };
        assert!(bind(&altered, slot(&altered, StaticComposition::EvokeManaEntry)).is_err());
        let mut altered = card.clone();
        altered.abilities[1].id = "a:trigger:front:n3".into();
        let ordinary_slots = altered.abilities.iter().enumerate().map(|(index, ability)| SourceSlot {
            key: ability.id.clone(), face_id: "front".into(), source_line: Some(index as u32 + 2),
            representation: SlotRepresentation::Ability {
                keywords: vec![], equip: false, scry: false, cycling: false,
                wire_sha256: ability_wire_sha256(ability),
            },
        }).collect();
        assert!(build_card_slots(&altered, hex64('a'), false, ordinary_slots, 6).is_err());
    }

    #[test]
    fn derived_entry_receipt_rejects_transposed_hashes_and_changed_designation() {
        use np_program_mechanics::artifacts::{AbilityKind, ManaColor, entry::EntryRule};
        let id = "69fc70b8-b143-4662-ac95-e2743037239d";
        let key = format!("{id}:static:front:n1");
        let entry = |suffix: &str, rule| {
            let mut ab = scry_spell(&format!("{key}:{suffix}"));
            ab.kind = AbilityKind::Entry { rule };
            ab.instructions.clear();
            ab
        };
        let tapped = entry("tapped", EntryRule::Tapped);
        for excluded in [None, Some(ManaColor::Blue)] {
            let color = entry("entry", excluded.map_or(EntryRule::ChooseColor,
                |excluded| EntryRule::ChooseColorExcluding { excluded }));
            let card = sample_card(id, vec![CardType::Land], vec![], vec![tapped.clone(), color.clone()], None);
            let source = SourceSlot {
                key: key.clone(), face_id: "front".into(), source_line: Some(1),
                representation: SlotRepresentation::TappedColorEntry {
                    tapped_sha256: ability_wire_sha256(&tapped),
                    color_sha256: ability_wire_sha256(&color), excluded,
                },
            };
            let check = |slots| build_card_slots(&card, hex64('d'), false, slots, 6);
            check(vec![source.clone()]).unwrap();
            let mut bad = source.clone();
            if let SlotRepresentation::TappedColorEntry { tapped_sha256, color_sha256, .. } = &mut bad.representation {
                std::mem::swap(tapped_sha256, color_sha256);
            }
            assert!(check(vec![bad]).is_err());
            let mut bad = source.clone();
            if let SlotRepresentation::TappedColorEntry { excluded, .. } = &mut bad.representation {
                *excluded = Some(ManaColor::Black);
            }
            assert!(check(vec![bad]).is_err());
            let mut bad = source.clone();
            bad.source_line = Some(2);
            assert!(check(vec![bad]).is_err());
            assert!(check(vec![source.clone(), source]).is_err());
        }
    }

    #[test]
    fn miracle_slots_reject_missing_cross_face_and_rehashed_siblings() {
        use np_program_mechanics::artifacts::{AbilityKind, CastPermission, CostSpec, ManaCost}; use crate::test_support::fixture_ability;
        let id = "ea2a7aff-5758-48e0-a041-a4e10d336982";
        let trigger = fixture_ability(
            format!("{id}:trigger:front:n2"),
            AbilityKind::CastPermission {
                permission: CastPermission::Miracle {
                    mana: ManaCost { generic: 0, colored: [1, 0, 0, 0, 0, 0] }, x_units: 1,
                },
            },
            vec![], vec![],
        );
        let spell_key = format!("{id}:spell:front");
        let mut spell = fixture_ability(spell_key.clone(), AbilityKind::Spell, vec![], vec![]);
        spell.costs = Some(CostSpec { x_units: 2, ..Default::default() });
        let slots_for = |trigger: &AbilityDefinition, spell: &AbilityDefinition| {
            let ordinary = |ability: &AbilityDefinition, line| SourceSlot {
                key: ability.id.clone(), face_id: "front".into(), source_line: Some(line),
                representation: SlotRepresentation::Ability {
                    keywords: vec![], equip: false, scry: false, cycling: false,
                    wire_sha256: ability_wire_sha256(ability),
                },
            };
            vec![
                ordinary(spell, 1), ordinary(trigger, 2),
                SourceSlot {
                    key: format!("{id}:static:front:n2"), face_id: "front".into(), source_line: Some(2),
                    representation: SlotRepresentation::MiracleAsDrawnReveal {
                        trigger: trigger.id.clone(),
                        trigger_wire_sha256: ability_wire_sha256(trigger),
                        spell_wire_sha256: ability_wire_sha256(spell),
                    },
                },
            ]
        };
        let card_for = |trigger: AbilityDefinition, spell: AbilityDefinition| {
            sample_card(id, vec![CardType::Sorcery], vec![], vec![spell, trigger], None)
        };
        let card = card_for(trigger.clone(), spell.clone());
        let check = |candidate: &CardDefinition, slots| build_card_slots(candidate, hex64('d'), false, slots, 6);
        let slots = slots_for(&trigger, &spell);
        check(&card, slots.clone()).unwrap();

        let mut forged = slots.clone();
        forged.pop();
        assert!(check(&card, forged).is_err());

        let mut forged = slots.clone();
        forged[2].face_id = "back".into();
        assert!(check(&card, forged).is_err());

        let mut forged = slots.clone();
        forged[1].source_line = Some(3);
        assert!(check(&card, forged).is_err());

        let mut forged = slots.clone();
        if let SlotRepresentation::MiracleAsDrawnReveal { trigger, trigger_wire_sha256, .. } =
            &mut forged[2].representation
        {
            *trigger = spell_key;
            *trigger_wire_sha256 = ability_wire_sha256(&spell);
        }
        assert!(check(&card, forged).is_err());

        let mut altered_spell = spell;
        altered_spell.costs = None;
        let forged = slots_for(&trigger, &altered_spell);
        assert!(check(&card_for(trigger, altered_spell), forged).is_err());
    }

    #[test]
    fn cycling_catalog_cannot_borrow_another_printed_activation() {
        let id = "87050537-99c9-4993-a770-4329b2e749e4";
        let key = format!("{id}:ability:ab3");
        let host = cycling_ability(&key);
        let card = sample_card(id, vec![CardType::Creature], vec![], vec![host.clone()], None);
        let printed = SourceSlot {
            key: key.clone(), face_id: "front".into(), source_line: Some(3),
            representation: SlotRepresentation::Ability {
                keywords: vec![], equip: false, scry: false, cycling: true,
                wire_sha256: ability_wire_sha256(&host),
            },
        };
        let catalog = SourceSlot {
            key: format!("{id}:catalog:front:ability:ab3"), face_id: "front".into(), source_line: None,
            representation: SlotRepresentation::CyclingCatalog { ability: key },
        };
        let check = |slots| build_card_slots(&card, hex64('d'), false, slots, 6);
        check(vec![catalog.clone(), printed.clone()]).unwrap();
        let mut bad = catalog.clone();
        bad.key = format!("{id}:catalog:front:ability:ab2");
        assert!(check(vec![printed.clone(), bad]).is_err());
        let mut bad = catalog.clone();
        bad.face_id = "back".into();
        assert!(check(vec![printed.clone(), bad]).is_err());
        let mut bad = printed;
        bad.source_line = Some(2);
        assert!(check(vec![bad, catalog.clone()]).is_err());
        assert!(check(vec![catalog]).is_err());
    }

    #[test]
    fn build_receipt_and_verify_round_trip_vanilla_and_scry_and_cycling() {
        let vanilla = sample_card(
            "00000000-0000-0000-0000-000000000001",
            vec![CardType::Creature],
            vec![Keyword::Flying],
            Vec::new(),
            None,
        );
        let vanilla_slots = build_card_slots(
            &vanilla,
            hex64('d'),
            false,
            vec![SourceSlot {
                key: format!("{}:static:front:n1", vanilla.id),
                face_id: "front".into(),
                source_line: Some(1),
                representation: SlotRepresentation::PrintedKeywords {
                    keywords: vec![Keyword::Flying],
                    equip: false,
                },
            }],
            np_program_mechanics::artifacts::PACK_SCHEMA_VERSION,
        )
        .unwrap();

        let scry_id = "00000000-0000-0000-0000-000000000002:spell:front";
        let scry_ab = scry_spell(scry_id);
        assert!(has_scry(&scry_ab).unwrap());
        let scry_card = sample_card(
            "00000000-0000-0000-0000-000000000002",
            vec![CardType::Sorcery],
            Vec::new(),
            vec![scry_ab.clone()],
            None,
        );
        let scry_slots = build_card_slots(
            &scry_card,
            hex64('e'),
            false,
            vec![SourceSlot {
                key: scry_id.into(),
                face_id: "front".into(),
                source_line: Some(1),
                representation: SlotRepresentation::Ability {
                    keywords: Vec::new(),
                    equip: false,
                    scry: true,
                    cycling: false,
                    wire_sha256: ability_wire_sha256(&scry_ab),
                },
            }],
            np_program_mechanics::artifacts::PACK_SCHEMA_VERSION,
        )
        .unwrap();

        let cyc_id = "00000000-0000-0000-0000-000000000003:activated:front:n1";
        let cyc_ab = cycling_ability(cyc_id);
        assert!(is_cycling(&cyc_ab));
        let cyc_card = sample_card(
            "00000000-0000-0000-0000-000000000003",
            vec![CardType::Instant],
            Vec::new(),
            vec![cyc_ab.clone()],
            None,
        );
        let cyc_slots = build_card_slots(
            &cyc_card,
            hex64('f'),
            false,
            vec![SourceSlot {
                key: cyc_id.into(),
                face_id: "front".into(),
                source_line: Some(1),
                representation: SlotRepresentation::Ability {
                    keywords: Vec::new(),
                    equip: false,
                    scry: false,
                    cycling: true,
                    wire_sha256: ability_wire_sha256(&cyc_ab),
                },
            }],
            np_program_mechanics::artifacts::PACK_SCHEMA_VERSION,
        )
        .unwrap();

        let cards = vec![vanilla, scry_card, cyc_card];
        let receipt = build_receipt(
            CapabilityProfile::CommanderReview,
            vec![vanilla_slots, scry_slots, cyc_slots],
        )
        .unwrap();
        let pack = sample_pack(cards, receipt);
        let wire = serde_json::to_value(&pack).unwrap();
        verify_pack(&pack, CapabilityProfile::CommanderReview, Some(&wire)).unwrap();
    }

    #[test]
    fn build_card_slots_rejects_zero_source_line_bad_face_and_keyword_mismatch() {
        let card = sample_card(
            "00000000-0000-0000-0000-000000000010",
            vec![CardType::Creature],
            vec![Keyword::Flying],
            Vec::new(),
            None,
        );
        let zero_line = build_card_slots(
            &card,
            hex64('d'),
            false,
            vec![sample_slot(
                &format!("{}:static:front:n1", card.id),
                "front",
                Some(0),
            )],
            np_program_mechanics::artifacts::PACK_SCHEMA_VERSION,
        );
        assert!(zero_line.is_err());

        let bad_face_v5 = build_card_slots(
            &card,
            hex64('d'),
            false,
            vec![sample_slot(
                &format!("{}:static:front:n1", card.id),
                "unknown",
                Some(1),
            )],
            5,
        );
        assert!(bad_face_v5.is_err());

        let bad_face_v6 = build_card_slots(
            &card,
            hex64('d'),
            false,
            vec![sample_slot(
                &format!("{}:static:front:n1", card.id),
                "bad:face",
                Some(1),
            )],
            np_program_mechanics::artifacts::PACK_SCHEMA_VERSION,
        );
        assert!(bad_face_v6.is_err());

        let kw_mismatch = build_card_slots(
            &card,
            hex64('d'),
            false,
            vec![SourceSlot {
                key: format!("{}:static:front:n1", card.id),
                face_id: "front".into(),
                source_line: Some(1),
                representation: SlotRepresentation::PrintedKeywords {
                    keywords: vec![Keyword::Trample],
                    equip: false,
                },
            }],
            np_program_mechanics::artifacts::PACK_SCHEMA_VERSION,
        );
        assert!(kw_mismatch.is_err());
    }

    #[test]
    fn secondary_source_slots_require_exact_body_owner_and_keyword_inventory() {
        use np_program_mechanics::artifacts::{AbilityKind, CardFaceDefinition, CardLayout, TriggerEvent};
        let id = "30000000-0000-0000-0000-000000000052";
        let mut implicit = scry_spell(&format!("{id}:spell:Chronicle"));
        implicit.instructions.clear();
        let mut card = sample_card(id, vec![CardType::Enchantment], vec![], vec![implicit], None);
        card.layout = CardLayout::Transform;
        card.name = "Chronicle // Witness".into();
        let mut trigger = scry_spell(&format!("{id}:trigger:Witness:n2"));
        trigger.kind = AbilityKind::Triggered { event: TriggerEvent::SelfEnteredBattlefield };
        let slot = SourceSlot {
            key: trigger.id.clone(), face_id: "Witness".into(), source_line: Some(2),
            representation: SlotRepresentation::Ability {
                keywords: vec![], equip: false, scry: true, cycling: false,
                wire_sha256: ability_wire_sha256(&trigger),
            },
        };
        card.secondary_face = Some(CardFaceDefinition {
            face_id: "Witness".into(), name: "Witness".into(), card_types: vec![CardType::Creature],
            legendary: false, basic: false, snow: false, world: false, subtypes: vec![],
            power: Some(2), toughness: Some(2), loyalty: None, defense: None,
            keywords: vec![Keyword::Flying], colors: vec![], mana_cost: None,
            aura_enchant: None, saga_final_chapter: None, abilities: vec![trigger],
        });
        let keys = vec![sample_slot(&format!("{id}:static:Witness:n1"), "Witness", Some(1)), slot];
        let valid = build_card_slots(&card, hex64('d'), true, keys.clone(), 6).unwrap();
        let wire = serde_json::to_value(&card).unwrap();
        assert!(valid.verify(&card, &wire, 5).is_err());
        let mut wrong = valid.clone();
        wrong.slots[1].face_id = "Chronicle".into();
        assert!(wrong.verify(&card, &wire, 6).is_err());
        let mut changed = wire.clone();
        changed["secondary_face"]["abilities"][0]["instructions"] = serde_json::json!([]);
        assert!(valid.verify(&card, &changed, 6).is_err());
        let mut missing = wire.clone();
        missing["secondary_face"]["abilities"] = serde_json::json!([]);
        assert!(valid.verify(&card, &missing, 6).is_err());
        let mut duplicate = card.clone();
        duplicate.secondary_face.as_mut().unwrap().abilities.push(card.abilities[0].clone());
        assert!(build_card_slots(&duplicate, hex64('d'), true, keys, 6).is_err());
    }

    #[test]
    fn repeatable_cast_price_requires_its_exact_host_price_and_wire() {
        use np_program_mechanics::artifacts::cost::{CostSlotId, RepeatableAddon};
        use np_program_mechanics::artifacts::{CostSpec, ManaCost};
        let id = "00000000-0000-0000-0000-000000000021";
        let price = ManaCost { generic: 1, colored: [0; 6] };
        let spell_id = format!("{id}:spell:front");
        let mut spell = scry_spell(&spell_id);
        spell.instructions.clear();
        spell.costs = Some(CostSpec {
            addons: vec![RepeatableAddon { slot: CostSlotId(0), mana: price }],
            ..CostSpec::default()
        });
        let card = sample_card(id, vec![CardType::Creature], vec![], vec![spell.clone()], None);
        let slot = SourceSlot {
            key: format!("{id}:static:front:n2"), face_id: "front".into(), source_line: Some(2),
            representation: SlotRepresentation::RepeatableCastPrice {
                ability: spell_id, price, spell_wire_sha256: ability_wire_sha256(&spell),
            },
        };
        let build = |slot| build_card_slots(&card, hex64('d'), true, vec![slot], 6);
        assert!(build(slot.clone()).is_ok());
        let mut wrong_line = slot.clone();
        wrong_line.source_line = Some(1);
        assert!(build(wrong_line).is_err());
        let mut wrong_face = slot.clone();
        wrong_face.face_id = "back".into();
        assert!(build(wrong_face).is_err());
        let mut wrong_price = slot.clone();
        let SlotRepresentation::RepeatableCastPrice { price, .. } = &mut wrong_price.representation
            else { panic!("expected repeatable price") };
        price.generic += 1;
        assert!(build(wrong_price).is_err());
        let mut wrong_wire = slot;
        let SlotRepresentation::RepeatableCastPrice { spell_wire_sha256, .. } = &mut wrong_wire.representation
            else { panic!("expected repeatable price") };
        *spell_wire_sha256 = hex64('9');
        assert!(build(wrong_wire).is_err());
    }

    #[test]
    fn enchanted_equipment_slots_verify_exact_aura_parent_and_native_modifier_wire() {
        use np_program_mechanics::artifacts::continuous::{ContinuousModifier, RecipientBinding};
        use np_program_mechanics::artifacts::{AbilityKind, AuraEnchant, ObjectPredicate};
        use np_program_mechanics::layer_spec::Modifier;
        use np_game_types::object::Zone;

        let id = "00000000-0000-0000-0000-000000000019";
        let parent = format!("{id}:static:front:n4");
        let child = format!("{id}:static:granted:front:n4");
        let enchant = AuraEnchant {
            ability: format!("{id}:static:front:n1"),
            predicate: Some(ObjectPredicate {
                zones: vec![Zone::Battlefield], exclude_source: true, ..Default::default()
            }),
            player: None,
        };
        let mut spell = scry_spell(&format!("{id}:spell:front"));
        spell.instructions.clear();
        spell.targets = vec![enchant.target_requirement()];
        let mut owner = spell.clone();
        owner.id = parent.clone();
        owner.targets.clear();
        owner.kind = AbilityKind::Continuous { modifier: ContinuousModifier {
            recipients: RecipientBinding::EnchantedEquipmentBearer {
                predicate: ObjectPredicate {
                    zones: vec![Zone::Battlefield], types_all: vec![CardType::Creature], ..Default::default()
                },
            },
            modifier: Modifier { power: 1, toughness: 1, keywords: vec![Keyword::Trample], ..Default::default() },
        }};
        let mut card = sample_card(
            id, vec![CardType::Enchantment], vec![], vec![spell, owner], Some(enchant.clone()),
        );
        card.subtypes = vec!["aura".into()];
        let owner_wire = serde_json::to_value(&card.abilities[1]).unwrap();
        let native = owner_wire.pointer("/kind/modifier").unwrap();
        let parent_digest = fingerprint(&owner_wire, "").unwrap();
        let child_digest = fingerprint(native, "").unwrap();
        let slots = [
            SourceSlot {
                key: enchant.ability,
                face_id: "front".into(),
                source_line: Some(1),
                representation: SlotRepresentation::AuraEnchant,
            },
            SourceSlot {
                key: parent.clone(),
                face_id: "front".into(),
                source_line: Some(4),
                representation: SlotRepresentation::Ability {
                    keywords: vec![], equip: false, scry: false, cycling: false,
                    wire_sha256: parent_digest,
                },
            },
            SourceSlot {
                key: child,
                face_id: "front".into(),
                source_line: Some(4),
                representation: SlotRepresentation::EnchantedEquipmentStatic {
                    parent, wire_sha256: child_digest,
                },
            },
        ];
        let verify = |card: &CardDefinition, slots: Vec<SourceSlot>| {
            build_card_slots(card, hex64('d'), true, slots, 6)
        };
        assert!(verify(&card, slots.to_vec()).is_ok());
        assert!(verify(&card, slots[..2].to_vec()).is_err());
        assert!(verify(&card, vec![slots[0].clone(), slots[2].clone()]).is_err());

        for mutation in 0..5 {
            let mut malformed = slots.to_vec();
            match mutation {
                0 => malformed[2].source_line = Some(3),
                1 => malformed[2].face_id = "back".into(),
                2 => malformed[2].key = format!("{id}:static:granted:front:n3"),
                3 => {
                    let SlotRepresentation::EnchantedEquipmentStatic { parent, .. } =
                        &mut malformed[2].representation else { unreachable!() };
                    *parent = card.abilities[0].id.clone();
                }
                _ => {
                    let SlotRepresentation::EnchantedEquipmentStatic { wire_sha256, .. } =
                        &mut malformed[2].representation else { unreachable!() };
                    *wire_sha256 = hex64('9');
                }
            }
            assert!(verify(&card, malformed).is_err());
        }

        let mut rewritten = card.clone();
        let AbilityKind::Continuous { modifier } = &mut rewritten.abilities[1].kind else { unreachable!() };
        modifier.modifier.power = 2;
        let mut receipt = slots.to_vec();
        let SlotRepresentation::Ability { wire_sha256, .. } = &mut receipt[1].representation
            else { unreachable!() };
        *wire_sha256 = fingerprint(&serde_json::to_value(&rewritten.abilities[1]).unwrap(), "").unwrap();
        assert!(verify(&rewritten, receipt).is_err());
    }

    #[test]
    fn build_card_slots_rejects_missing_or_foreign_ability_wire_sha256() {
        let id = "00000000-0000-0000-0000-000000000020";
        let ab_id = format!("{id}:spell:front");
        let ab = scry_spell(&ab_id);
        let card = sample_card(id, vec![CardType::Sorcery], Vec::new(), vec![ab], None);

        let missing = build_card_slots(
            &card,
            hex64('d'),
            false,
            Vec::new(),
            np_program_mechanics::artifacts::PACK_SCHEMA_VERSION,
        );
        assert!(missing.is_err());

        let foreign_sha = build_card_slots(
            &card,
            hex64('d'),
            false,
            vec![SourceSlot {
                key: ab_id,
                face_id: "front".into(),
                source_line: Some(1),
                representation: SlotRepresentation::Ability {
                    keywords: Vec::new(),
                    equip: false,
                    scry: true,
                    cycling: false,
                    wire_sha256: hex64('9'),
                },
            }],
            np_program_mechanics::artifacts::PACK_SCHEMA_VERSION,
        );
        assert!(foreign_sha.is_err());
    }

    #[test]
    fn build_card_slots_accepts_implicit_permanent_spell_and_aura_enchant() {
        let id = "00000000-0000-0000-0000-000000000030";
        let implicit_spell = AbilityDefinition {
            id: format!("{id}:spell:front"),
            kind: np_program_mechanics::artifacts::AbilityKind::Spell,
            targets: Vec::new(),
            instructions: Vec::new(),
            costs: None,
            modes: Vec::new(),
            mode_count: None,
            min_modes: None,
            max_modes: None,
            allow_repeat_modes: false,
            target_groups: Vec::new(),
        };
        let enchant_key = format!("{id}:static:front:n1");
        let card = sample_card(
            id,
            vec![CardType::Enchantment],
            Vec::new(),
            vec![implicit_spell],
            Some(np_program_mechanics::artifacts::AuraEnchant {
                ability: enchant_key.clone(),
                predicate: None,
                player: Some(np_program_mechanics::artifacts::attachment::PlayerEnchant::Any),
            }),
        );
        let slots = build_card_slots(
            &card,
            hex64('d'),
            true,
            vec![SourceSlot {
                key: enchant_key,
                face_id: "front".into(),
                source_line: Some(1),
                representation: SlotRepresentation::AuraEnchant,
            }],
            np_program_mechanics::artifacts::PACK_SCHEMA_VERSION,
        )
        .unwrap();
        assert!(slots.implicit_permanent_spell);
    }

    #[test]
    fn catalog_equip_slot_rejects_mismatched_face_and_line() {
        let id = "00000000-0000-0000-0000-000000000040";
        let key = format!("{id}:catalog:front:ability:ab3");
        let ability = ordinary_equip_ability(&key);
        let mut card = sample_card(id, vec![CardType::Artifact], vec![], vec![ability.clone()], None);
        card.subtypes.push("equipment".into());
        let original = vec![
            SourceSlot {
                key, face_id: "front".into(), source_line: None,
                representation: SlotRepresentation::Ability {
                    keywords: vec![], equip: false, scry: false, cycling: false,
                    wire_sha256: ability_wire_sha256(&ability),
                },
            },
            SourceSlot {
                key: format!("{id}:static:front:n3"), face_id: "front".into(), source_line: Some(3),
                representation: SlotRepresentation::PrintedKeywords { keywords: vec![], equip: true },
            },
        ];
        let check = |slots| build_card_slots(&card, hex64('d'), false, slots, 6);
        assert!(check(original.clone()).is_ok());
        for change in 0..4 {
            let mut slots = original.clone();
            match change {
                0 => slots[0].face_id = "back".into(),
                1 => slots[1].source_line = Some(2),
                2 => slots[1].key = format!("{id}:static:front:n2"),
                _ => slots[1].source_line = None,
            }
            assert!(check(slots).is_err());
        }
    }

    #[test]
    fn named_face_equip_slots_cover_only_their_exact_face_owner() {
        use np_program_mechanics::artifacts::{CardFaceDefinition, CardLayout};

        let id = "00000000-0000-0000-0000-000000000041";
        let front = "First: Equipment";
        let back = "Second, Equipment";
        let key = |face: &str, line| format!("{id}:catalog:{face}:ability:ab{line}");
        let mut card = sample_card(id, vec![CardType::Artifact], vec![], vec![
            ordinary_equip_ability(&key(front, 2)),
        ], None);
        card.name = format!("{front} // {back}");
        card.layout = CardLayout::Transform;
        card.subtypes.push("equipment".into());
        card.secondary_face = Some(CardFaceDefinition {
            face_id: back.into(), name: back.into(), card_types: vec![CardType::Artifact],
            legendary: false, basic: false, snow: false, world: false,
            subtypes: vec!["equipment".into()], power: None, toughness: None,
            loyalty: None, defense: None, keywords: vec![], colors: vec![],
            mana_cost: None, aura_enchant: None, saga_final_chapter: None,
            abilities: vec![ordinary_equip_ability(&key(back, 3))],
        });
        let make_slots = |face: &str, line, owner: &AbilityDefinition| [
            SourceSlot {
                key: owner.id.clone(), face_id: face.into(), source_line: None,
                representation: SlotRepresentation::Ability {
                    keywords: vec![], equip: false, scry: false, cycling: false,
                    wire_sha256: ability_wire_sha256(owner),
                },
            },
            SourceSlot {
                key: format!("{id}:static:{face}:n{line}"), face_id: face.into(), source_line: Some(line),
                representation: SlotRepresentation::PrintedKeywords { keywords: vec![], equip: true },
            },
        ];
        let mut slots = make_slots(front, 2, &card.abilities[0]).to_vec();
        slots.extend(make_slots(back, 3, &card.secondary_face.as_ref().unwrap().abilities[0]));
        let check = |card: &CardDefinition, slots| build_card_slots(card, hex64('d'), false, slots, 6);
        assert!(check(&card, slots.clone()).is_ok());
        for mutation in 0..4 {
            let mut wrong = slots.clone();
            match mutation {
                0 => wrong[2].face_id = front.into(),
                1 => wrong[3].face_id = front.into(),
                2 => wrong[3].source_line = Some(2),
                _ => { wrong.pop(); }
            }
            assert!(check(&card, wrong).is_err());
        }
        let mut non_equipment = card.clone();
        non_equipment.secondary_face.as_mut().unwrap().subtypes.clear();
        assert!(check(&non_equipment, slots.clone()).is_err());

        let mut positional_alias = card.clone();
        positional_alias.abilities.clear();
        let face = positional_alias.secondary_face.as_mut().unwrap();
        face.face_id = "back".into();
        face.abilities[0].id = key("back", 3);
        let alias_slots = make_slots("back", 3, &face.abilities[0]).to_vec();
        assert!(check(&positional_alias, alias_slots).is_err());

        card.abilities.clear();
        assert!(check(&card, slots[2..].to_vec()).is_ok());
    }

    #[test]
    fn build_card_slots_accepts_ordinary_equip_keyword_slot() {
        let id = "00000000-0000-0000-0000-000000000040";
        let ab_id = format!("{id}:activated:front:n1");
        let equip_ab = ordinary_equip_ability(&ab_id);
        assert!(ordinary_equip_flag(&equip_ab));
        let card = sample_card(
            id,
            vec![CardType::Artifact],
            Vec::new(),
            vec![equip_ab.clone()],
            None,
        );
        let slots = build_card_slots(
            &card,
            hex64('d'),
            false,
            vec![
                SourceSlot {
                    key: ab_id,
                    face_id: "front".into(),
                    source_line: Some(1),
                    representation: SlotRepresentation::Ability {
                        keywords: Vec::new(),
                        equip: false,
                        scry: false,
                        cycling: false,
                        wire_sha256: ability_wire_sha256(&equip_ab),
                    },
                },
                SourceSlot {
                    key: format!("{id}:static:front:n2"),
                    face_id: "front".into(),
                    source_line: Some(2),
                    representation: SlotRepresentation::PrintedKeywords {
                        keywords: Vec::new(),
                        equip: true,
                    },
                },
            ],
            np_program_mechanics::artifacts::PACK_SCHEMA_VERSION,
        )
        .unwrap();
        assert_eq!(slots.slots.len(), 2);
    }
}
