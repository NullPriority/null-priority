//! Host boundary trait decoupling `np-rules-actions-activate` and
//! `np-rules-actions-casting` from unextracted
//! `np-rules-native` modules (including sibling `actions/*` modules).

use std::collections::{BTreeMap, BTreeSet};

use serde::{Deserialize, Serialize};

use crate::artifacts::activation::{ManaSpendRestriction, ScalarManaAmount};
use crate::artifacts::activation_requirements::{
    PaidActivationPrice, PaidCounterCost, PayerCostReceipt,
};
use crate::artifacts::cast_permissions::{
    BuybackAdditionalCost, CastMethod, FixedAlternatePayment,
};
use crate::artifacts::continuous::GrantedAbility;
use crate::artifacts::cost::{
    CostDeclaration, CostSlotId, CostSpec, ModeId, ObjectCost, PaidCostReceipt,
    PrintedSymbolPayment,
};
use crate::artifacts::quantity::{PublicCondition, QueryQuantity};
use crate::artifacts::static_payment::StaticCastPaymentSource;
use crate::artifacts::{
    AbilityDefinition, AbilityId, CardDefinition, CardFaceDefinition, CardType, Catalog,
    CounterKind, Keyword, ManaBundle, ManaColor, ManaCost, ManaOutput, ObjectPredicate,
    TargetRequirement,
};
use crate::combat::AttackRecipient;
use crate::events::{
    CommittedLibraryAction as _, DamageSource, DepartureCause, DepartureReceipt, EventError,
    EventId, EventKind, LibraryActionKind, PaidDepartureKind, QuantityDemand, ZoneArrival,
    ZoneContinuation, ZoneOptions, ZoneProposal,
};
use crate::layers::CharacteristicFacts;
use crate::scheduler::{ProgramRef, StackEntry, StackKind, StackObject, Step};
use crate::state::{
    Card, ConsumedPlayPermission, ExileDesignationKind, ManaPool, ObjectRef, PlayPermissionId,
    Player, RoomDoor, SeatId, StackId, State, Zone,
};
use crate::wire::{ChoiceSlot, ChoiceValue, Error, ErrorCode, ManaModeId, Offer, Selection, Target};
use np_card_program::permission_spec::cast_permissions::{
    StaticCastCondition, StaticCastOriginZone, StaticCastPlayerScope, StaticCastRuleKind,
    StaticPlayerRestrictionKind,
};
use np_card_program::permission_spec::static_permissions::{
    StaticActionPermission, StaticManaSpendingMode,
};
use np_game_state::object_forms::RoomDoorTransition;
use np_rules_state_data::actions::colored_life::Authority as ColoredLifeAuthority;
use np_rules_state_data::actions::{QuotedManaPrice, StackNote};

/// Timestamp phase mirrored from `rules-runtime/src/game/events/event_time_index.rs`.
#[derive(Clone, Copy, Debug, Eq, Ord, PartialEq, PartialOrd)]
pub enum EventTimePhase {
    Setup,
    Beginning,
    Main,
    Combat,
    Ending,
}

/// Event timestamp snapshot mirrored from `rules-runtime/src/game/events/event_time_index.rs`.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct EventTimeStamp {
    pub revision: u64,
    pub turn_sequence: u64,
    pub active_player: Option<SeatId>,
    pub phase: EventTimePhase,
    pub step: Step,
    pub step_occurrence: u64,
}

/// Read stage passed to quantity queries.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ReadStage {
    StablePublic,
    Complete,
}

/// Predicate matching context.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct MatchContext {
    pub controller: SeatId,
    pub source: Option<ObjectRef>,
}

/// Effective creature projection returned by the layers host.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct EffectiveCreature {
    pub power: i32,
    pub toughness: i32,
    pub keywords: Vec<Keyword>,
}

impl EffectiveCreature {
    #[inline]
    pub fn has_keyword(&self, keyword: Keyword) -> bool {
        self.keywords.contains(&keyword)
    }
}

/// Owned active-abilities snapshot returned across the object-safe host boundary.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct ActiveAbilities {
    pub registry_owner: String,
    pub programs: Vec<AbilityDefinition>,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PaymentQuote {
    pub next: Vec<ChoiceSlot>,
    pub can_finish: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub price: Option<QuotedManaPrice>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub updates: Vec<QuoteDomainUpdate>,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct QuoteDomainUpdate {
    pub slot: String,
    pub domain: QuotedSlotDomain,
}

#[derive(Clone, Debug, Eq, PartialEq, Deserialize, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum QuotedSlotDomain {
    Unchanged,
    Inactive,
    Constrained {
        min: u16,
        max: u16,
        options: Vec<ChoiceValue>,
    },
}

impl QuoteDomainUpdate {
    pub fn constrained(slot: &ChoiceSlot) -> Self {
        Self {
            slot: slot.id.clone(),
            domain: QuotedSlotDomain::Constrained {
                min: slot.min,
                max: slot.max,
                options: slot.options.clone(),
            },
        }
    }

    pub fn inactive(slot: String) -> Self {
        Self {
            slot,
            domain: QuotedSlotDomain::Inactive,
        }
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct PriorityContext {
    pub is_active_player: bool,
    pub in_main_phase: bool,
    pub stack_is_empty: bool,
}

impl PriorityContext {
    #[inline]
    pub fn sorcery_timing(self) -> bool {
        self.is_active_player && self.in_main_phase && self.stack_is_empty
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct TargetContext { pub actor: SeatId, pub source: Option<ObjectRef>, pub source_stack: Option<StackId> }
impl TargetContext { pub const fn announcing(actor: SeatId, source: ObjectRef) -> Self { Self { actor, source: Some(source), source_stack: None } } }

/// Trigger conditions captured before costs change the battlefield.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct PreparedWard {
    pub source: ObjectRef,
    pub controller: SeatId,
    pub card: String,
    pub cost: np_rules_state_data::actions::WardPaymentCost,
}

/// Opaque handle representing an in-flight cast placement owned by the host.
pub struct ProvisionalCast {
    pub id: StackId,
    pub placement: EventId,
    pub raw: Option<std::sync::Arc<dyn std::any::Any + Send + Sync>>,
}

impl std::fmt::Debug for ProvisionalCast {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("ProvisionalCast")
            .field("id", &self.id)
            .field("placement", &self.placement)
            .finish()
    }
}

impl ProvisionalCast {
    pub fn id(&self) -> StackId {
        self.id
    }

    pub fn placement_event(&self) -> EventId {
        self.placement
    }
}

/// Outcome returned from casting, land-play, activation, and special-action commits.
pub struct ActionOutcome {
    pub stack: Option<StackObject>,
    pub provisional_cast: Option<ProvisionalCast>,
    pub events: Vec<EventKind>,
    pub paid_cost: Option<PaidCostReceipt>,
    pub pending_land: Option<PendingLandPlay>,
    pub note: Option<StackNote>,
    pub wards: Vec<PreparedWard>,
}

impl ActionOutcome {
    pub fn complete(event: EventKind) -> Self {
        Self {
            stack: None,
            provisional_cast: None,
            events: vec![event],
            paid_cost: None,
            pending_land: None,
            note: None,
            wards: Vec::new(),
        }
    }

    pub fn empty() -> Self {
        Self {
            stack: None,
            provisional_cast: None,
            events: Vec::new(),
            paid_cost: None,
            pending_land: None,
            note: None,
            wards: Vec::new(),
        }
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct PaidUnblockedDeparture {
    pub attacker: ObjectRef,
    pub combat: EventId,
    pub aim: AttackRecipient,
    pub cause: EventId,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum EntryAim {
    Chosen(AttackRecipient),
    FromPaidAttacker(PaidUnblockedDeparture),
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct EnteringAttack {
    pub controller: SeatId,
    pub arrival: ObjectRef,
    pub arrival_event: EventId,
    pub combat: EventId,
    pub aim: EntryAim,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct NinjutsuReturnCandidate {
    pub attacker: ObjectRef,
    pub payer: SeatId,
    pub combat: EventId,
    pub recipient: AttackRecipient,
}

#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
pub struct DepartureDemand {
    pub effective: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub offering_cost: bool,
    pub damage: bool,
    pub attachments: bool,
    pub attack_declaration: Option<EventId>,
    pub quantities: Vec<QuantityDemand>,
    #[serde(default)]
    pub counters: bool,
    #[serde(default)]
    pub modified: bool,
    #[serde(default, skip_serializing_if = "std::ops::Not::not")]
    pub attacking: bool,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum CounterDirection { Add, Place, Remove }

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct ResolvedCounterLeg {
    pub object: ObjectRef,
    pub counter: CounterKind,
    pub direction: CounterDirection,
    pub amount: u32,
    pub cause: Option<EventId>,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct PaidCounterRemoval {
    pub payer: SeatId,
    pub ability: AbilityId,
    pub slot: CostSlotId,
    pub subject: ObjectRef,
    pub counter: CounterKind,
    pub amount: u32,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ManaProductionProposal {
    pub actor: SeatId,
    pub source: ObjectRef,
    pub ability: AbilityId,
    pub paid_tap: bool,
    pub replaced_bundle: ManaBundle,
    pub input_spent: Option<ManaBundle>,
    pub restriction: Option<ManaSpendRestriction>,
}

/// Host-issued draft receipt for zone-change transactions.
#[derive(Clone, Debug)]
pub struct ZoneDraft {
    pub token: u64,
    pub failed_land: Option<(ObjectRef, Zone)>,
    pub consumed_permission: Option<ConsumedPlayPermission>,
    pub payload: Option<std::sync::Arc<dyn std::any::Any + Send + Sync>>,
}

impl PartialEq for ZoneDraft {
    fn eq(&self, other: &Self) -> bool {
        self.token == other.token
            && self.failed_land == other.failed_land
            && self.consumed_permission == other.consumed_permission
            && match (&self.payload, &other.payload) {
                (None, None) => true,
                (Some(a), Some(b)) => std::sync::Arc::ptr_eq(a, b),
                _ => false,
            }
    }
}

impl Eq for ZoneDraft {}

impl ZoneDraft {
    pub fn failed_land_destination(&self, source: ObjectRef) -> Option<Zone> {
        self.failed_land
            .filter(|(object, _)| *object == source)
            .map(|(_, destination)| destination)
    }

    pub fn play_permission(&self) -> Option<&ConsumedPlayPermission> {
        self.consumed_permission.as_ref()
    }
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum ZoneProgress {
    Complete(ZoneDraft),
    Awaiting(ZoneContinuation),
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct CommittedLibraryAction {
    pub actor: SeatId,
    pub library_owner: SeatId,
    pub kind: LibraryActionKind,
    pub cause: Option<EventId>,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct StaticPermissionSource {
    pub source: ObjectRef,
    pub controller: SeatId,
    pub permission: StaticActionPermission,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct StaticCastRule {
    pub kind: StaticCastRuleKind,
    pub player_scope: StaticCastPlayerScope,
    pub spell_queries: Vec<np_card_program::permission_spec::cast_permissions::SpellQuery>,
    pub condition: StaticCastCondition,
    pub origin_zones: BTreeSet<StaticCastOriginZone>,
    pub maximum_per_turn: Option<u8>,
    pub chosen_name: bool,
    pub affects_abilities: bool,
    pub required_enchant_spec: Option<String>,
    pub player_restriction: Option<StaticPlayerRestrictionKind>,
    pub linked_exile_names: BTreeSet<String>,
    pub source: ObjectRef,
    pub source_controller: SeatId,
    pub source_tapped: bool,
    pub source_chosen_name: String,
    pub source_attached_player: Option<SeatId>,
    pub source_attached_creature: bool,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ManaLotSpec { pub provider: ObjectRef, pub ability: AbilityId, pub bundle: ManaBundle, pub restriction: Option<ManaSpendRestriction>, pub snow: bool, pub treasure: bool }

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct FundingStep {
    pub source: ObjectRef, pub ability: AbilityId, pub mode: ManaModeId, pub input: Option<ManaColor>,
    pub restriction: Option<ManaSpendRestriction>, pub bundle: ManaBundle, pub quoted_lots: Option<Vec<ManaLotSpec>>, pub self_damage: u32,
}
impl FundingStep {
    pub fn output_lots(&self) -> impl Iterator<Item = (ManaBundle, Option<ManaSpendRestriction>, bool)> + '_ {
        self.quoted_lots
            .iter()
            .flat_map(|lots| {
                lots.iter()
                    .map(|lot| (lot.bundle, lot.restriction.clone(), lot.snow))
            })
            .chain(
                self.quoted_lots
                    .is_none()
                    .then(|| (self.bundle, self.restriction.clone(), false)),
            )
    }
}

#[derive(Clone, Debug)]
pub struct FundingGroup {
    pub source: ObjectRef,
    pub modes: Vec<FundingStep>,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Price {
    pub generic: i64,
    pub fixed: [i64; 6],
    pub snow: i64,
}

impl Price {
    pub fn new(mana: &ManaCost, prior_command_casts: u32) -> Self {
        Self { generic: i64::from(mana.generic).saturating_add(2i64.saturating_mul(i64::from(prior_command_casts))), fixed: mana.colored.map(i64::from), snow: 0 }
    }
    pub fn with_snow(self, snow: u16) -> Self { Self { snow: self.snow.saturating_add(i64::from(snow)), ..self } }
    pub fn add_generic(self, amount: i64) -> Self { Self { generic: self.generic.saturating_add(amount.max(0)), ..self } }
    pub fn add_fixed(self, added: &ManaCost) -> Self { self.add_repetitions(added, 1) }
    pub fn snow(self) -> i64 { self.snow }
    pub fn add_repetitions(self, added: &ManaCost, repetitions: u32) -> Self {
        let repetitions = i64::from(repetitions);
        Self {
            generic: self
                .generic
                .saturating_add(i64::from(added.generic).saturating_mul(repetitions)),
            fixed: std::array::from_fn(|index| {
                self.fixed[index]
                    .saturating_add(i64::from(added.colored[index]).saturating_mul(repetitions))
            }),
            snow: self.snow,
        }
    }
    pub fn adjust_colors(mut self, delta: [i64; 5]) -> Self {
        for (pip, change) in self.fixed.iter_mut().zip(delta) {
            *pip = pip.saturating_add(change);
        }
        self
    }
    pub fn reduce_generic(self, reduction: i64) -> Self {
        Self {
            generic: self.generic.saturating_sub(reduction.max(0)),
            fixed: self.fixed.map(|value| value.max(0)),
            ..self
        }
    }
    pub fn reduce_offering(mut self, credit: ManaCost) -> Self {
        let mut generic = i64::from(credit.generic);
        for (pip, reduction) in self.fixed.iter_mut().zip(credit.colored) {
            let available = i64::from(reduction);
            let matched = available.min((*pip).max(0));
            *pip -= matched;
            generic += available - matched;
        }
        self.reduce_generic(generic)
    }
    pub fn apply_discount(self, generic_reduction: i64, colored_reduction: [u32; 6]) -> Result<Self, Error> {
        if generic_reduction < 0 {
            return Err(Error::new(ErrorCode::IllegalAction, "Cost reduction cannot be negative"));
        }
        let generic = self
            .generic
            .checked_sub(generic_reduction)
            .filter(|&remaining| remaining >= 0)
            .ok_or_else(|| Error::new(ErrorCode::IllegalAction, "Payment discount exceeds the remaining generic mana cost"))?;
        let mut fixed = self.fixed;
        for color in 0..6 {
            let cut = i64::from(colored_reduction[color]);
            fixed[color] = fixed[color]
                .checked_sub(cut)
                .filter(|&remaining| remaining >= 0)
                .ok_or_else(|| Error::new(ErrorCode::IllegalAction, "Colored payment discount exceeds the required colored mana"))?;
        }
        Ok(Self { generic, fixed, snow: self.snow })
    }
    pub fn advice(self) -> (ManaPool, u64) {
        (
            self.fixed.map(|amount| amount.clamp(0, i64::from(u32::MAX)) as u32),
            self.generic.max(0).saturating_add(self.snow.max(0)) as u64,
        )
    }
}

pub const CREATURE_TYPE_WORDS: usize = np_card_program::vocabulary::CREATURE_SUBTYPES.len().div_ceil(64);

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct SpellSpendIdentity {
    pub legendary: bool,
    pub has_devoid: bool,
    pub owned_by_caster: bool,
    pub facedown: bool,
    pub mana_value: Option<u32>,
    pub printed_x: bool,
    pub own_commander: bool,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum SpendPurpose { SpecialAction, Spell, ActivatedAbility, ResolutionPayment }

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct SpendContext {
    pub purpose: SpendPurpose,
    pub card_types: u16,
    pub colors: u8,
    pub origin_zone: Option<Zone>,
    pub requires_snow: bool,
    pub is_kicked: bool,
    pub spell_identity: Option<SpellSpendIdentity>,
    pub face_up_creature: Option<bool>,
    pub is_equip: bool,
    pub ability_source_colors_known: bool,
    pub has_equipment_subtype: bool,
    pub creature_types: [u64; CREATURE_TYPE_WORDS],
    pub subtypes_raw: [u64; 8],
    pub subtype_count: u8,
}
impl SpendContext {
    pub const fn card_type_bit(kind: CardType) -> u16 {
        match kind {
            CardType::Land => 1 << 0,
            CardType::Creature => 1 << 1,
            CardType::Artifact => 1 << 2,
            CardType::Enchantment => 1 << 3,
            CardType::Instant => 1 << 4,
            CardType::Sorcery => 1 << 5,
            CardType::Planeswalker => 1 << 6,
            CardType::Battle => 1 << 7,
            CardType::Kindred => 1 << 8,
            CardType::Dungeon => 1 << 9,
        }
    }
    pub fn activated_ability(types: impl Iterator<Item = CardType>) -> Self {
        let card_types = types.fold(0u16, |acc, kind| acc | Self::card_type_bit(kind));
        Self {
            purpose: SpendPurpose::ActivatedAbility,
            card_types,
            colors: 0,
            origin_zone: None,
            requires_snow: false,
            is_kicked: false,
            spell_identity: None,
            face_up_creature: None,
            is_equip: false,
            ability_source_colors_known: false,
            has_equipment_subtype: false,
            creature_types: [0; CREATURE_TYPE_WORDS],
            subtypes_raw: [0; 8],
            subtype_count: 0,
        }
    }
    pub fn with_source_equipment(mut self, is_equip: bool) -> Self { self.is_equip = is_equip; self }
    pub fn with_activation_zone(mut self, zone: Zone) -> Self { self.origin_zone = Some(zone); self }
    pub fn with_subtypes<'a>(mut self, subtypes: impl Iterator<Item = &'a str>) -> Self {
        let mut count = 0usize;
        let mut hashes = [0u64; 8];
        for subtype in subtypes {
            self.has_equipment_subtype |= subtype.eq_ignore_ascii_case("equipment");
            let trimmed = subtype.trim();
            if trimmed.is_empty() { continue; }
            let lower = trimmed.to_ascii_lowercase();
            if let Ok(index) = np_card_program::vocabulary::CREATURE_SUBTYPES.binary_search(&lower.as_str()) {
                self.creature_types[index / 64] |= 1u64 << (index % 64);
            }
            let mut hash: u64 = 0xcbf2_9ce4_8422_2325;
            for byte in trimmed.bytes() {
                hash ^= u64::from(byte.to_ascii_lowercase());
                hash = hash.wrapping_mul(0x0000_0100_0000_01b3);
            }
            if hashes[..count].contains(&hash) || count == 8 { continue; }
            hashes[count] = hash;
            count += 1;
        }
        hashes[..count].sort_unstable();
        self.subtype_count = count as u8;
        self.subtypes_raw = hashes;
        self
    }
    pub fn with_all_creature_types(mut self, all: bool) -> Self {
        if all {
            self.creature_types = [u64::MAX; CREATURE_TYPE_WORDS];
        }
        self
    }
    pub fn with_activation_spend_facts(mut self, colors: Option<&[ManaColor]>, is_equip: bool) -> Self {
        self.ability_source_colors_known = colors.is_some();
        if let Some(colors) = colors {
            self.colors = colors.iter().copied().fold(0, |mask, c| mask | (1u8 << c.index()));
        }
        self.is_equip = is_equip;
        self
    }
    pub fn with_kicked(mut self, paid: bool) -> Self { self.is_kicked = paid; self }
    pub fn allows_creature_only(self) -> bool {
        matches!(self.purpose, SpendPurpose::Spell) && (self.card_types & Self::card_type_bit(CardType::Creature)) != 0
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum SpendScope {
    CreatureSpell,
    Other,
    Context(SpendContext),
    ExiledSpellAnyColor(SpendContext),
    ExiledSpellAnyType(SpendContext),
}
impl SpendScope {
    pub fn context(self) -> SpendContext {
        match self {
            Self::Context(c) | Self::ExiledSpellAnyColor(c) | Self::ExiledSpellAnyType(c) => c,
            Self::CreatureSpell => SpendContext {
                purpose: SpendPurpose::Spell,
                card_types: SpendContext::card_type_bit(CardType::Creature),
                colors: 0, origin_zone: None, requires_snow: false, is_kicked: false,
                spell_identity: None, face_up_creature: None,
                is_equip: false, ability_source_colors_known: false, has_equipment_subtype: false,
                creature_types: [0; CREATURE_TYPE_WORDS], subtypes_raw: [0; 8], subtype_count: 0,
            },
            Self::Other => SpendContext {
                purpose: SpendPurpose::SpecialAction,
                card_types: 0,
                colors: 0, origin_zone: None, requires_snow: false, is_kicked: false,
                spell_identity: None, face_up_creature: None,
                is_equip: false, ability_source_colors_known: false, has_equipment_subtype: false,
                creature_types: [0; CREATURE_TYPE_WORDS], subtypes_raw: [0; 8], subtype_count: 0,
            },
        }
    }
    pub fn with_kicked(self, paid: bool) -> Self {
        match self {
            Self::Context(c) => Self::Context(c.with_kicked(paid)),
            Self::ExiledSpellAnyColor(c) => Self::ExiledSpellAnyColor(c.with_kicked(paid)),
            Self::ExiledSpellAnyType(c) => Self::ExiledSpellAnyType(c.with_kicked(paid)),
            other => other,
        }
    }
}

#[derive(Clone, Debug)]
pub struct PaymentPlan {
    pub scope: SpendScope,
    pub steps: Vec<FundingStep>,
    pub remaining: ManaPool,
    pub spent: ManaPool,
    pub restricted_spent: ManaPool,
    pub snow_unrestricted: ManaPool,
    pub snow_creature_only: ManaPool,
}

/// Host-backed payment window carrying immutable context and [`ActionsCastingHost`].
#[derive(Clone)]
pub struct PaymentWindow<'a> {
    pub state: &'a State,
    pub player: &'a Player,
    pub catalog: &'a Catalog,
    pub scope: SpendScope,
    pub price: Price,
    pub sources: &'a [FundingGroup],
    pub excluded_source: Option<ObjectRef>,
    pub legacy: bool,
    pub waterbend: Vec<ObjectRef>,
    pub host: Option<&'a dyn ActionsCastingHost>,
}

impl<'a> PaymentWindow<'a> {
    #[allow(clippy::too_many_arguments)]
    pub fn for_player(host: &'a dyn ActionsCastingHost, state: &'a State, player: &'a Player, catalog: &'a Catalog, scope: SpendScope, price: Price, sources: &'a [FundingGroup], excluded_source: Option<ObjectRef>, legacy: bool) -> Result<Self, Error> {
        Ok(Self {
            state,
            player,
            catalog,
            scope,
            price,
            sources,
            excluded_source,
            legacy,
            waterbend: Vec::new(),
            host: Some(host),
        })
    }

    pub fn payable(&self) -> bool {
        let Some(host) = self.host else {
            return false;
        };
        host.payment_window_payable(self)
    }

    pub fn slots(&self) -> Result<Vec<ChoiceSlot>, Error> {
        self.host
            .ok_or_else(|| Error::new(ErrorCode::InvalidState, "ActionsCastingHost missing"))?
            .payment_window_slots(self)
    }

    pub fn quote(&self, prefix: &Selection, offered: &[ChoiceSlot], required: Vec<ChoiceSlot>, can_finish: bool) -> Result<PaymentQuote, Error> {
        self.host.ok_or_else(|| Error::new(ErrorCode::InvalidState, "ActionsCastingHost missing"))?
            .payment_window_quote(self, prefix, offered, required, can_finish)
    }

    pub fn plan(&self, selection: &Selection) -> Result<PaymentPlan, Error> {
        self.host.ok_or_else(|| Error::new(ErrorCode::InvalidState, "ActionsCastingHost missing"))?.payment_window_plan(self, selection)
    }
    pub fn generic_due(&self) -> Result<u16, Error> { u16::try_from(self.price.generic.max(0)).map_err(|_| Error::new(ErrorCode::InvalidState, "generic price overflow")) }
    pub fn with_waterbend(mut self, taps: &[ObjectRef]) -> Result<Self, Error> {
        if self.waterbend.len().saturating_add(taps.len()) > usize::from(self.generic_due()?) {
            return Err(Error::new(ErrorCode::IllegalAction, "Waterbend exceeds the remaining generic price"));
        }
        self.waterbend.extend_from_slice(taps);
        Ok(self)
    }
}

/// Borrowed read frame pairing immutable state, catalog, and [`ActionsCastingHost`].
#[derive(Clone, Copy)]
pub struct CharacteristicRead<'a> {
    state: &'a State,
    catalog: &'a Catalog,
    host: Option<&'a dyn ActionsCastingHost>,
    bestow_announcement: Option<CastingSubject>,
}

impl<'a> CharacteristicRead<'a> {
    pub fn new(state: &'a State, catalog: &'a Catalog) -> Self {
        Self {
            state,
            catalog,
            host: None,
            bestow_announcement: None,
        }
    }

    pub fn with_host(state: &'a State, catalog: &'a Catalog, host: &'a dyn ActionsCastingHost) -> Self {
        Self {
            state,
            catalog,
            host: Some(host),
            bestow_announcement: None,
        }
    }

    #[inline]
    pub fn state(&self) -> &'a State {
        self.state
    }

    #[inline]
    pub fn catalog(&self) -> &'a Catalog {
        self.catalog
    }

    #[inline]
    pub fn host(&self) -> Option<&'a dyn ActionsCastingHost> {
        self.host
    }

    pub fn with_bestow_announcement(mut self, subject: CastingSubject) -> Self {
        self.bestow_announcement = Some(subject);
        self
    }
    pub fn bestow_announcement(&self) -> Option<CastingSubject> {
        self.bestow_announcement
    }
    pub fn current(&self, object: ObjectRef) -> Result<Option<CharacteristicFacts>, Error> {
        let Some(h) = self.host else {
            return Err(Error::new(ErrorCode::InvalidState, "ActionsCastingHost not attached"));
        };
        if let Some(subject) = self.bestow_announcement.filter(|s| s.source == object) {
            return h.casting_characteristics_for_bestow(self.state, self.catalog, subject).map(Some);
        }
        h.current_characteristics(self.state, self.catalog, object)
    }
    pub fn target_facts(&self, target: ObjectRef) -> Result<Option<std::sync::Arc<CharacteristicFacts>>, Error> {
        Ok(self.current(target)?.map(std::sync::Arc::new))
    }
    pub fn ability_available(&self, source: ObjectRef, ability: &str) -> Result<bool, Error> {
        match self.host { Some(h) => h.ability_available(self.state, self.catalog, source, ability), None => Err(Error::new(ErrorCode::InvalidState, "ActionsCastingHost not attached")) }
    }
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct CommittedPaymentReceipt {
    pub amounts: ManaPool,
    pub sources: Vec<crate::state::SpentManaPortion>,
}

/// Object-safe boundary trait into unextracted `np-rules-native` subsystems
/// (`layers`, `events`, `combat`, `effects`, `scheduler`, `state` mutations,
/// and sibling `actions/*` modules).
pub trait ActionsCastingHost {
    // --- Layers / characteristics ---

    fn current_characteristics(&self, state: &State, catalog: &Catalog, object: ObjectRef) -> Result<Option<CharacteristicFacts>, Error>;

    fn active_source_abilities(&self, state: &State, catalog: &Catalog, object: ObjectRef) -> Result<Option<ActiveAbilities>, Error>;

    fn effective_creature(&self, state: &State, catalog: &Catalog, object: ObjectRef) -> Result<Option<EffectiveCreature>, Error>;

    fn public_condition_holds(&self, state: &State, catalog: &Catalog, condition: &PublicCondition, ctx: MatchContext, subject: Option<ObjectRef>) -> Result<bool, Error>;

    fn component_ability_active(&self, state: &State, catalog: &Catalog, object: ObjectRef, ability_id: &str) -> Result<bool, Error>;

    // --- Events / timestamps / departures / life ---

    fn event_time(&self, state: &State, id: EventId) -> Option<EventTimeStamp>;

    fn has_event_time(&self, state: &State) -> bool;

    fn emit_event(&self, state: &mut State, kind: EventKind) -> Result<EventId, Error>;

    fn emit_caused(&self, state: &mut State, cause: EventId, kind: EventKind) -> Result<EventId, Error>;

    fn can_pay_life_with_catalog(&self, state: &State, catalog: &Catalog, seat: SeatId, amount: u32) -> Result<bool, Error>;

    fn pay_life_with_event(&self, state: &mut State, catalog: &Catalog, seat: SeatId, amount: u32, source: Option<DamageSource>, cause: Option<EventId>) -> Result<Option<EventId>, Error>;

    fn exact_mana_cost_payment(&self, spent: &ManaBundle, price: &ManaCost) -> bool {
        let mut excess = 0u64;
        for index in 0..6 {
            let paid = u64::from(spent[index]);
            let required = u64::from(price.colored[index]);
            if paid < required {
                return false;
            }
            excess = excess.saturating_add(paid - required);
        }
        excess == u64::from(price.generic)
    }

    fn historical_battlefield_control(&self, state: &State, event: EventId, object: ObjectRef, controller: SeatId) -> bool;

    #[allow(clippy::too_many_arguments)]
    fn paid_selected_departure(&self, state: &State, object: ObjectRef, event: EventId, payer: SeatId, ability: &str, slot: CostSlotId, occurrence: u16, kind: PaidDepartureKind) -> Result<DepartureReceipt, Error>;

    #[allow(clippy::too_many_arguments)]
    fn paid_departure(&self, state: &State, object: ObjectRef, event: EventId, payer: SeatId, ability: &str, slot: CostSlotId, kind: PaidDepartureKind) -> Result<DepartureReceipt, Error>;

    #[allow(clippy::too_many_arguments)]
    fn validate_selected_tap_payment(&self, state: &State, event: EventId, object: ObjectRef, payer: SeatId, ability: &str, slot: CostSlotId, occurrence: u16) -> Result<(), Error>;

    fn publish_room_unlocked(&self, state: &mut State, catalog: &Catalog, cause: Option<EventId>, source: ObjectRef, door: RoomDoor, became_fully_unlocked: bool) -> Result<(), Error>;

    fn publish_hand_disclosure(&self, state: &mut State, cause: Option<EventId>, kind: EventKind) -> Result<EventId, Error>;

    fn publish_hand_exile_action(&self, state: &mut State, movement: EventId, kind: EventKind) -> Result<EventId, Error>;

    fn commit_hand_special_exile(&self, state: &mut State, catalog: &Catalog, actor: SeatId, source: ObjectRef, kind: ExileDesignationKind) -> Result<ZoneArrival, Error>;

    fn prepare_zone_change(&self, state: &State, catalog: &Catalog, proposals: Vec<ZoneProposal>) -> Result<ZoneProgress, Error>;

    fn prepare_zone_with_options(&self, state: &State, catalog: &Catalog, proposals: Vec<ZoneProposal>, options: ZoneOptions) -> Result<ZoneProgress, Error>;

    fn commit_zone_change_with_demands(&self, state: &mut State, catalog: &Catalog, draft: ZoneDraft, demands: BTreeMap<ObjectRef, DepartureDemand>) -> Result<Vec<ZoneArrival>, Error>;

    #[allow(clippy::too_many_arguments)]
    fn commit_permitted_draft(&self, state: &mut State, catalog: &Catalog, actor: SeatId, source: ObjectRef, permission: Option<PlayPermissionId>, ready: ZoneDraft, destination: Zone, count_error: &str, mismatch_error: &str) -> Result<(ZoneArrival, Option<ConsumedPlayPermission>), Error>;

    fn move_zone_for_cost(&self, state: &mut State, catalog: &Catalog, proposal: ZoneProposal, cause: DepartureCause, demand: DepartureDemand) -> Result<ZoneArrival, Error>;

    // --- Combat ---

    fn is_blocking_step_ready(&self, state: &State) -> bool;

    fn beginning_combat_receipt(&self, state: &State) -> Option<EventId>;

    fn declaration_id(&self, state: &State) -> Option<EventId>;

    fn ninjutsu_return_candidates(&self, catalog: &Catalog, state: &State, actor: SeatId) -> Result<Vec<NinjutsuReturnCandidate>, Error>;

    fn ninjutsu_available(&self, state: &State, catalog: &Catalog, actor: SeatId, spec: &crate::artifacts::activation::ActivationSpec) -> Result<bool, Error>;

    fn ninjutsu_offer_return_slot(&self, state: &State, catalog: &Catalog, actor: SeatId, spec: &crate::artifacts::activation::ActivationSpec) -> Result<Option<ChoiceSlot>, Error>;

    #[allow(clippy::too_many_arguments)]
    fn commit_ninjutsu_costs(&self, state: &mut State, catalog: &Catalog, actor: SeatId, source: ObjectRef, ability: &AbilityDefinition, spec: &crate::artifacts::activation::ActivationSpec, selection: &Selection) -> Result<Option<crate::artifacts::cost::PaidObjectCost>, Error>;

    fn commit_attacking_entry(&self, state: &mut State, catalog: &Catalog, entering: EnteringAttack) -> Result<Option<EventId>, Error>;

    // --- Effects / permissions ---

    fn can_play_land_from_own_graveyard(&self, state: &State, catalog: &Catalog, actor: SeatId, source: ObjectRef, permissions: &[StaticPermissionSource]) -> bool;

    fn can_play_forest_from_own_graveyard(&self, state: &State, catalog: &Catalog, actor: SeatId, source: ObjectRef) -> Result<bool, Error>;

    fn has_battlefield_top_library_land_action_permission(&self, state: &State, catalog: &Catalog, actor: SeatId) -> Result<bool, Error>;

    fn may_play_own_discarded_land(&self, state: &State, printed: &CardDefinition, actor: SeatId, source: ObjectRef) -> bool;

    // --- Scheduler ---

    fn suspend_hand_timing(&self, catalog: &Catalog, state: &State, actor: SeatId, source: ObjectRef) -> Result<bool, Error>;

    fn suspend_finish_exile(&self, catalog: &Catalog, state: &mut State, actor: SeatId, exile: ObjectRef, event: EventId) -> Result<(), Error>;

    fn suspend_valid_live_count(&self, state: &State, object: ObjectRef) -> bool;

    // --- State mutations ---

    fn unlock_room_door(&self, state: &mut State, object: ObjectRef, actor: SeatId, door: RoomDoor) -> Result<RoomDoorTransition, Error>;

    #[allow(clippy::too_many_arguments)]
    fn create_copy_of_object(&self, state: &mut State, catalog: &Catalog, owner: SeatId, controller: SeatId, source: ObjectRef, destination: Zone, tapped: bool, additional_type: Option<CardType>) -> Result<ObjectRef, Error>;

    fn install_declared_back_face(&self, state: &mut State, catalog: &Catalog, arrival: ObjectRef, destination: Zone) -> Result<(), Error>;

    fn paid_prepared_inset<'a>(&self, state: &State, catalog: &'a Catalog, actor: SeatId, source: ObjectRef) -> Option<&'a CardFaceDefinition>;

    fn spend_land_play(&self, state: &mut State, seat: SeatId) -> Result<(), Error>;

    fn clear_mana_reversibility(&self, state: &mut State, seat: SeatId) -> Result<(), Error>;

    fn consume_temporary_cast_timing(&self, state: &mut State, actor: SeatId, definition: &CardDefinition) -> bool;

    fn record_hand_special_exile_action(&self, state: &mut State, actor: SeatId, object: ObjectRef, event: EventId) -> Result<(), Error>;

    // --- Funding / payment / sibling actions ---

    fn discover_funding(&self, state: &State, catalog: &Catalog, player: &Player) -> Result<Vec<FundingGroup>, Error>;

    fn payment_window_payable(&self, window: &PaymentWindow<'_>) -> bool;

    fn payment_window_slots(&self, window: &PaymentWindow<'_>) -> Result<Vec<ChoiceSlot>, Error>;

    fn payment_window_quote(&self, window: &PaymentWindow<'_>, prefix: &Selection, offered: &[ChoiceSlot], required: Vec<ChoiceSlot>, can_finish: bool) -> Result<PaymentQuote, Error>;
    fn spend_scope_permits(&self, scope: SpendScope, restriction: &ManaSpendRestriction) -> bool;
    fn casting_characteristics_for_bestow(&self, state: &State, catalog: &Catalog, subject: CastingSubject) -> Result<CharacteristicFacts, Error>;
    fn quote_payment_modifiers(&self, state: &State, actor: SeatId, quote: &CastQuote<'_>) -> Vec<crate::artifacts::cost::CostPaymentModifier>;

    fn payment_window_plan(&self, window: &PaymentWindow<'_>, selection: &Selection) -> Result<PaymentPlan, Error>;

    fn apply_room_unlock_cost_modifiers(&self, state: &State, catalog: &Catalog, actor: SeatId, source: ObjectRef, base: ManaCost) -> Result<ManaCost, Error>;

    fn commit_payment(&self, state: &mut State, catalog: &Catalog, actor: SeatId, plan: PaymentPlan) -> Result<(), Error>;

    fn commit_payment_with_receipt(&self, state: &mut State, catalog: &Catalog, actor: SeatId, plan: PaymentPlan) -> Result<CommittedPaymentReceipt, Error>;

    fn offer_object_payment_slots(&self, state: &State, catalog: &Catalog, actor: SeatId, source: ObjectRef, spec: &CostSpec) -> Result<Option<Vec<ChoiceSlot>>, Error>;
    // --- Cast paths / layers / effects / receipts ---
    fn casting_characteristics(&self, state: &State, catalog: &Catalog, subject: CastingSubject) -> Result<CharacteristicFacts, Error>;
    fn owned_creature_flash(&self, state: &State, catalog: &Catalog, card: &Card) -> Result<bool, Error>;
    fn matches_predicate(&self, facts: &CharacteristicFacts, query: &ObjectPredicate, context: MatchContext) -> bool;
    fn is_non_creature_subtype(&self, subtype: &str) -> bool;
    fn current_object_attachment(&self, state: &State, source: ObjectRef) -> Result<Option<AttachmentLink>, Error>;
    fn declared_attacked_players(&self, state: &State) -> Option<BTreeSet<SeatId>>;
    fn has_battlefield_top_library_spell_permission(&self, state: &State, catalog: &Catalog, actor: SeatId, face: crate::artifacts::CardFaceRef<'_>) -> Result<bool, Error>;
    fn has_next_spell_free_cast(&self, state: &State, actor: SeatId, facts: &CharacteristicFacts) -> bool;
    fn has_live_next_spell_free_grants(&self, state: &State, actor: SeatId) -> bool;
    fn cast_prohibition(&self, world: &CastRuleWorld, caster: SeatId, spell: &SpellQueryView, x_value: Option<u32>, x_unannounced: bool) -> Option<CastProhibitionReason>;
    fn cast_timing_query(&self, world: &CastRuleWorld, caster: SeatId, spell: &SpellQueryView) -> bool;
    fn escape_candidate_is_valid(&self, state: &State, actor: SeatId, source: ObjectRef, candidate: ObjectRef) -> bool;
    fn buyback_price<'a>(&self, version: u16, printed: &'a CardDefinition, face: crate::state::FaceState) -> Option<BuybackPrice<'a>>;
    fn validate_permitted_zone_arrival(&self, state: &State, permission: &ConsumedPlayPermission, arrival: EventId, source: ObjectRef) -> Result<(), Error>;
    fn validate_child_cast_receipt(&self, state: &State, catalog: &Catalog, entry: &StackEntry, origin: Zone) -> Result<(), Error>;
    fn validate_required_colored_mana(&self, spent: ManaPool, declaration: &CostDeclaration, cost: Option<&CostSpec>) -> Result<(), Error>;
    fn validate_paid_cost_for(&self, receipt: &PaidCostReceipt, cost: Option<&CostSpec>) -> Result<(), Error>;
    fn checked_addon_count(&self, receipt: &PaidCostReceipt, cost: Option<&CostSpec>, slot: CostSlotId) -> Result<u32, Error>;
    fn mana_bundle_before(&self, state: &State, event: EventId, action: Option<EventId>, bundle: ManaBundle) -> ManaBundle;
    fn final_mana_sources<'a>(&self, state: &'a State, action: EventId) -> Option<&'a [crate::state::SpentManaPortion]>;
    fn mana_was_produced_by_treasure(&self, state: &State, production: EventId, source: ObjectRef) -> Option<bool>;
    fn upkeep_completed(&self, state: &State) -> Option<bool>;
    fn temporary_cast_timing_allows_spell(&self, state: &State, actor: SeatId, definition: &CardDefinition) -> bool;
    fn temporary_cast_timing_allows_bestow(&self, state: &State, actor: SeatId) -> bool;
    fn can_pay_escape_graveyard_cost(&self, state: &State, actor: SeatId, source: ObjectRef, count: u16) -> bool;
    fn validate_escape_graveyard_cost(&self, state: &State, actor: SeatId, source: ObjectRef, count: u16, exiles: &[ObjectRef]) -> Result<(), Error>;
    fn validate_offering_receipt(&self, state: &State, entry: &StackEntry, printed: &CardDefinition, ability: &AbilityDefinition, paid: Option<&PaidCostReceipt>, source: ObjectRef, actor: SeatId) -> Result<bool, Error>;
    // --- Sibling cast_offers / child_cast / activation host hooks ---
    fn quotes_for_window<'a>(&self, state: &State, catalog: &'a Catalog, player: &Player, context: PriorityContext, card: &Card, printed: &'a CardDefinition, targets: &[Target], resolving: Option<np_rules_state_data::scheduler::child_cast::ChildMana>) -> Result<Vec<CastQuote<'a>>, Error>;
    fn commit_cast(&self, state: &mut State, catalog: &Catalog, actor: SeatId, context: PriorityContext, source: ObjectRef, ability: &str, offer: &Offer, selection: &Selection, child: Option<&np_rules_state_data::scheduler::child_cast::ChildQuote>) -> Result<ActionOutcome, Error>;
    fn declaration_offer(&self, state: &State, quote: &CastQuote<'_>, player: &Player, catalog: &Catalog, sources: &[FundingGroup], addon_ceiling: Option<u32>, modifier_generic_capacity: i64, allow_kicker: bool, complete: bool) -> Result<Option<DeclarationOffer>, Error>;
    fn declaration_terms_read(&self, spec: Option<&CostSpec>, selection: &Selection, complete: bool) -> Result<DeclarationTerms, Error>;
    fn declaration_validate_x_limit(&self, state: &State, spec: Option<&CostSpec>, announced_x: Option<u32>) -> Result<(), Error>;
    fn declaration_read_buyback<'a>(&self, price: Option<BuybackPrice<'a>>, selection: &Selection) -> Result<Option<BuybackPrice<'a>>, Error>;
    fn printed_symbol_branches(&self, cost: Option<&CostSpec>) -> Option<Vec<PrintedSymbolPayment>>;
    fn colored_life_plan_read(&self, state: &State, catalog: &Catalog, actor: SeatId, quote: &CastQuote<'_>, selection: &Selection) -> Result<ColoredLifePlan, Error>;
    fn spell_cost_blocker(&self, cost: &CostSpec, hybrid: Option<ManaColor>, printed_symbol: bool) -> Result<Option<&'static str>, Error>;
    fn addon_target_ceiling(&self, frame: &CharacteristicRead<'_>, context: TargetContext, ability: &AbilityDefinition) -> Result<Option<u32>, Error>;
    fn sacrifice_or_mana<'a>(&self, spec: &'a CostSpec) -> Option<(&'a ObjectCost, ManaCost)>;
    fn sacrifice_or_mana_slot(&self, frame: &CharacteristicRead<'_>, actor: SeatId, source: ObjectRef, cost: &ObjectCost, payable: bool) -> Result<Option<ChoiceSlot>, Error>;
    fn buyback_object_slots(&self, frame: &CharacteristicRead<'_>, actor: SeatId, source: ObjectRef, price: BuybackPrice<'_>) -> Result<Option<Vec<ChoiceSlot>>, Error>;
    fn escape_exile_slot(&self, state: &State, actor: SeatId, source: ObjectRef, card_def: &CardDefinition, spec: Option<&CostSpec>, method: CastMethod) -> Result<EscapeSlotOffer, Error>;
    fn read_modifier_payments(&self, frame: &CharacteristicRead<'_>, actor: SeatId, source: ObjectRef, modifiers: &[crate::artifacts::cost::CostPaymentModifier], selection: &Selection) -> Result<ModifierPaymentDecl, Error>;
    fn reserve_modifier_objects(&self, funding: &[FundingGroup], payments: &ModifierPaymentDecl) -> Vec<FundingGroup>;
    fn maximum_affordable(&self, high: u32, fits: &mut dyn FnMut(u32) -> Result<bool, Error>) -> Result<u32, Error>;
    fn declaration_slot(&self, slot: &str) -> Option<DeclarationSlot>;
    fn offer_object_slots(&self, frame: &CharacteristicRead<'_>, actor: SeatId, source: ObjectRef, spec: &CostSpec) -> Result<Option<Vec<ChoiceSlot>>, Error>;
    fn funding_upper_pool(&self, base: [i64; 6], groups: &[FundingGroup]) -> Result<[i64; 6], Error>;
    fn prepare_ward_triggers(&self, state: &State, catalog: &Catalog, actor: SeatId, targets: &[Target]) -> Result<Vec<PreparedWard>, Error>;
    fn is_hand_channel_damage_x(&self, ability: &AbilityDefinition) -> bool;
    fn scalar_mana_is_paid_sacrifice_output(&self, ability: &AbilityDefinition) -> bool;
    fn temporary_activation_def<'a>(&self, catalog: &'a Catalog, ability: &str) -> Option<&'a AbilityDefinition>;
    fn temporary_activation_active_frame(&self, frame: &CharacteristicRead<'_>, source: ObjectRef) -> Result<Option<AbilityDefinition>, Error>;
    fn scalar_mana_live_amount(&self, state: &State, catalog: &Catalog, actor: SeatId, source: ObjectRef, amount: &ScalarManaAmount) -> Result<u32, Error>;
    fn scalar_mana_preview_modes(&self, state: &State, catalog: &Catalog, actor: SeatId, chosen: ObjectRef, output: &ManaOutput) -> Result<Vec<(ManaModeId, ManaBundle)>, Error>;
    fn scalar_mana_modes_with_paid(&self, state: &State, catalog: &Catalog, actor: SeatId, source: ObjectRef, ability: &str, output: &ManaOutput, paid: &[crate::artifacts::cost::PaidObjectCost]) -> Result<Vec<(ManaModeId, ManaBundle)>, Error>;
    fn max_modifier_generic_discount(&self, slots: &[ChoiceSlot]) -> i64;
    fn spell_cost_blocker_for_method(&self, cost: &CostSpec, hybrid: Option<ManaColor>, printed_symbol: bool, method: CastMethod) -> Result<Option<&'static str>, Error>;
    fn ability_available(&self, state: &State, catalog: &Catalog, source: ObjectRef, ability: &str) -> Result<bool, Error>;
    fn can_activate_equip_at_instant(&self, state: &State, actor: SeatId, permissions: &[StaticPermissionSource]) -> Result<bool, Error>;
    fn effective_tap_mana_multiplier(&self, state: &State, actor: SeatId, is_basic_land: bool, permissions: &[StaticPermissionSource]) -> Result<u32, Error>;
    fn static_mana_spending_modes(&self, state: &State, actor: SeatId, permissions: &[StaticPermissionSource]) -> Result<Vec<StaticManaSpendingMode>, Error>;
    fn can_activate_controlled_creature_as_haste(&self, state: &State, catalog: &Catalog, actor: SeatId) -> Result<bool, Error>;
    fn controlled_planeswalker_loyalty_cap(&self, state: &State, catalog: &Catalog, actor: SeatId) -> Result<u32, Error>;
    fn source_has_self_loyalty_instant(&self, state: &State, catalog: &Catalog, source: ObjectRef) -> Result<bool, Error>;
    fn validate_life_payment_receipt(&self, receipt: &PaidCostReceipt, cost: Option<&CostSpec>) -> Result<u32, Error>;
    fn move_zone(&self, state: &mut State, catalog: &Catalog, proposal: ZoneProposal) -> Result<ZoneArrival, Error>;
    fn pay_power_cost_tap(&self, state: &mut State, catalog: &Catalog, object: ObjectRef, payer: SeatId, ability: &str, permanent: ObjectRef, saddle: bool, occurrence: u16) -> Result<EventId, Error>;
    fn pay_selected_tap(&self, state: &mut State, catalog: &Catalog, object: ObjectRef, payer: SeatId, ability: &str, slot: CostSlotId, occurrence: u16) -> Result<EventId, Error>;
    fn publish_action_event(&self, state: &mut State, catalog: &Catalog, kind: EventKind) -> Result<EventId, Error>;
    fn prepare_and_commit_counters(&self, state: &mut State, catalog: Option<&Catalog>, actor: Option<SeatId>, removals: Vec<PaidCounterRemoval>, legs: Vec<ResolvedCounterLeg>) -> Result<Vec<EventId>, Error>;
    fn can_ignore_mana_production(&self, state: &State, catalog: &Catalog, proposal: &ManaProductionProposal) -> Result<bool, Error>;
    fn exact_x_destroy_group(&self, ability: &AbilityDefinition) -> bool;
    fn commit_prepared_mana_step(&self, state: &mut State, catalog: &Catalog, actor: SeatId, step: &FundingStep, input_spent: Option<ManaBundle>, explicit_paid_tap: Option<bool>, paid_objects: &[crate::artifacts::cost::PaidObjectCost], reversible: Option<crate::state::ReversibleManaStamp>) -> Result<Vec<EventId>, Error>;
    fn spend_mana(&self, state: &mut State, seat: SeatId, total: ManaPool, creature_only: ManaPool) -> Result<(), Error>;
    fn priority_window_clock(&self, state: &State) -> WindowTime;
    fn offer_ability_targets(&self, frame: &CharacteristicRead<'_>, context: TargetContext, ability: &AbilityDefinition) -> Result<Option<Vec<ChoiceSlot>>, Error>;
    fn declare_ability_targets(&self, state: &State, catalog: &Catalog, frame: &CharacteristicRead<'_>, context: TargetContext, ability: &AbilityDefinition, addons: &[crate::artifacts::cost::DeclaredAddon], entwine_paid: bool, selection: &Selection) -> Result<(Vec<ModeId>, Vec<Target>, Option<DeclaredTargetGroups>), Error>;
    fn entwine_modes_legal(&self, frame: &CharacteristicRead<'_>, context: TargetContext, ability: &AbilityDefinition) -> Result<bool, Error>;
    fn record_modes(&self, declaration: &mut CostDeclaration, ability: &AbilityDefinition, modes: Vec<ModeId>);
    fn bound_mode_parts<'a>(&self, ability: &'a AbilityDefinition, modes: &[ModeId]) -> Result<Vec<BoundAbilityBody<'a>>, Error>;
    fn group_slots(&self, frame: &CharacteristicRead<'_>, context: TargetContext, groups: &[crate::artifacts::TargetGroup]) -> Result<Option<Vec<ChoiceSlot>>, Error>;
    fn convoke_augment_offer(&self, state: &State, catalog: &Catalog, player: &Player, quote: &CastQuote<'_>, funding: &[FundingGroup], modifier_slots: &[ChoiceSlot], prices: &mut Option<DeclarationOffer>) -> Result<(), Error>;
    fn offer_splice_slots(&self, frame: &CharacteristicRead<'_>, actor: SeatId, host_source: ObjectRef, host_def: &CardDefinition, face: crate::state::FaceState) -> Result<SpliceOffer, Error>;
    fn restrict_affordable_x_targets(&self, frame: &CharacteristicRead<'_>, requirements: &[TargetRequirement], payment: &[ChoiceSlot], choices: &mut [ChoiceSlot]) -> Result<bool, Error>;
    fn offer_modifier_slots(&self, frame: &CharacteristicRead<'_>, actor: SeatId, source: ObjectRef, modifiers: &[crate::artifacts::cost::CostPaymentModifier]) -> Result<Vec<ChoiceSlot>, Error>;
    fn offer_kicker_object(&self, frame: &CharacteristicRead<'_>, actor: SeatId, source: ObjectRef, cost: &CostSpec) -> Result<Option<ChoiceSlot>, Error>;
    fn offer_slots_with_life_origin(&self, frame: &CharacteristicRead<'_>, actor: SeatId, source: ObjectRef, spec: &CostSpec, origin: LifeCostOrigin<'_>) -> Result<Option<Vec<ChoiceSlot>>, Error>;
    fn declare_object_payment(&self, frame: &CharacteristicRead<'_>, actor: SeatId, source: ObjectRef, spec: Option<&CostSpec>, selection: &Selection, terms: DeclarationTerms) -> Result<CostDeclaration, Error>;
    fn commit_object_payment(&self, state: &mut State, catalog: &Catalog, actor: SeatId, source: ObjectRef, ability: &AbilityDefinition, declaration: &CostDeclaration, source_demand: DepartureDemand) -> Result<Vec<crate::artifacts::cost::PaidObjectCost>, Error>;
    fn commit_life_payments(&self, state: &mut State, catalog: &Catalog, actor: SeatId, source: ObjectRef, ability: &AbilityDefinition, declaration: &CostDeclaration, cast_arrival: Option<EventId>) -> Result<Option<EventId>, Error>;
    fn object_additional_mana(&self, spec: Option<&CostSpec>, selection: &Selection) -> Result<Option<ManaCost>, Error>;
    fn ensure_random_discard_available(&self, state: &State, actor: SeatId, source: ObjectRef, spec: Option<&CostSpec>) -> Result<(), Error>;
    fn crew_contribution(&self, frame: &CharacteristicRead<'_>, object: ObjectRef, facts: &CharacteristicFacts) -> Result<i64, Error>;
    fn crew_power_bonus_for_object(&self, frame: &CharacteristicRead<'_>, object: ObjectRef, is_saddle: bool) -> Result<u32, Error>;
    fn validate_crew_tap(&self, frame: &CharacteristicRead<'_>, actor: SeatId, source: ObjectRef, required_power: u32, creatures: &[ObjectRef]) -> Result<i64, Error>;
    fn validate_saddle_tap(&self, frame: &CharacteristicRead<'_>, actor: SeatId, source: ObjectRef, required_power: u32, creatures: &[ObjectRef]) -> Result<i64, Error>;
    fn activation_rule_blocks(&self, read: &CharacteristicRead<'_>, actor: SeatId, source: ObjectRef, is_mana: bool, is_loyalty: bool, is_cycling: bool) -> Result<bool, Error>;
    fn extra_boast_permitted(&self, state: &State, catalog: &Catalog, actor: SeatId, card: &Card, ability: &AbilityId, req: &crate::artifacts::activation_requirements::ActivationRequirements) -> Result<bool, Error>;
    fn activation_requirements_hold(&self, state: &State, catalog: &Catalog, actor: SeatId, source: &Card, req: &crate::artifacts::activation_requirements::ActivationRequirements) -> Result<bool, Error>;
    fn activation_limits_permit(&self, state: &State, card: &Card, ability: &AbilityId, req: &crate::artifacts::activation_requirements::ActivationRequirements, ctx: Option<PriorityContext>) -> Result<bool, Error>;
    fn pay_source_counter(&self, state: &mut State, actor: SeatId, source: ObjectRef, ability: &AbilityId, price: Option<crate::artifacts::activation_requirements::SourceCounterCost>) -> Result<Option<PaidCounterCost>, Error>;
    // --- Remaining events / layers / state mutations for activation.rs ---
    fn active_granted_abilities(&self, read: &CharacteristicRead<'_>, source: ObjectRef) -> Result<Vec<GrantedAbility>, Error>;
    fn active_source_abilities_for_intrinsic_mana<'a>(&self, read: &CharacteristicRead<'a>, source: ObjectRef) -> Result<Option<(&'a CardDefinition, &'a [AbilityDefinition])>, Error>;
    fn select_battlefield(&self, state: &State, catalog: &Catalog, query: &ObjectPredicate, context: MatchContext) -> Result<Vec<ObjectRef>, Error>;
    fn read_quantity_wide(&self, state: &State, catalog: &Catalog, quantity: &QueryQuantity, context: MatchContext, stage: ReadStage) -> Result<Option<i64>, Error>;
    fn count_controlled_distinct_basic_land_types(&self, state: &State, catalog: &Catalog, controller: SeatId) -> Result<Option<i64>, Error>;
    fn attached_untap_prohibited(&self, state: &State, catalog: &Catalog, object: ObjectRef) -> Result<bool, Error>;
    fn commander_identity_life_due(&self, state: &State, catalog: &Catalog, seat: SeatId) -> Result<u32, Error>;
    fn damage_source_for_object(&self, state: &State, catalog: &Catalog, reference: ObjectRef) -> Result<Option<DamageSource>, Error>;
    fn mana_modes(&self, state: &State, catalog: &Catalog, actor: SeatId, source: ObjectRef, output: &ManaOutput) -> Result<Vec<(ManaModeId, ManaBundle)>, Error>;
    fn move_zones_for_cost(&self, state: &mut State, catalog: &Catalog, costs: Vec<(ZoneProposal, DepartureCause, DepartureDemand)>) -> Result<Vec<ZoneArrival>, Error>;
    fn pay_activation_life(&self, state: &mut State, catalog: &Catalog, payer: SeatId, source: ObjectRef, ability: &str, amount: u32) -> Result<EventId, Error>;
    fn pay_temporary_activation_tap(&self, state: &mut State, catalog: &Catalog, object: ObjectRef, payer: SeatId, ability: &str) -> Result<EventId, Error>;
    fn publish_effect_discard(&self, state: &mut State, catalog: &Catalog, actor: SeatId, owner: SeatId, arrivals: &[ZoneArrival], cause: Option<EventId>) -> Result<Option<EventId>, Error>;
    fn publish_exerted(&self, state: &mut State, catalog: &Catalog, permanent: ObjectRef, linked_program: &str) -> Result<Option<EventId>, Error>;
    fn publish_library_result(&self, state: &mut State, catalog: &Catalog, result: CommittedLibraryAction) -> Result<EventId, Error>;
    fn set_tapped(&self, state: &mut State, reference: ObjectRef, tapped: bool) -> Result<(), Error>;
    fn set_mana(&self, state: &mut State, seat: SeatId, mana: ManaPool) -> Result<(), Error>;
    fn add_mana(&self, state: &mut State, seat: SeatId, bundle: ManaPool) -> Result<ManaPool, Error>;
    fn debit_mana(&self, state: &mut State, seat: SeatId, total: ManaPool, creature_only: ManaPool, snow_unrestricted: ManaPool, snow_creature_only: ManaPool, collect: bool, permits: &dyn Fn(&ManaSpendRestriction) -> bool) -> Result<Vec<crate::state::SpentManaPortion>, Error>;
    fn record_mana_lot(&self, state: &mut State, seat: SeatId, lot: crate::state::ManaSourceLot) -> Result<(), Error>;
    fn bind_mana_production_events(&self, state: &mut State, seat: SeatId, first_new_lot: usize, events: &[EventId]) -> Result<(), Error>;
    fn mark_permanent_activation(&self, state: &mut State, source: ObjectRef) -> Result<(), Error>;
    fn undo_reversible_mana(&self, state: &mut State, seat: SeatId, source: ObjectRef, expected: &crate::state::ReversibleManaStamp) -> Result<ManaPool, Error>;
    fn record_activation_use_with_limit(&self, state: &mut State, reference: ObjectRef, ability: &AbilityId, max_uses: u32) -> Result<(), Error>;
    fn record_exhaust_activation(&self, state: &mut State, reference: ObjectRef, ability: &AbilityId) -> Result<(), Error>;
    fn remove_player_counters(&self, state: &mut State, seat: SeatId, name: &crate::state::PlayerCounterName, max_amount: u32) -> Result<u32, Error>;
    fn exert_permanent(&self, state: &mut State, reference: ObjectRef) -> Result<(), Error>;
    fn commit_counters_recording_types(&self, state: &mut State, catalog: Option<&Catalog>, legs: Vec<ResolvedCounterLeg>) -> Result<Vec<EventId>, Error>;
    fn commit_counters_with_catalog(&self, state: &mut State, catalog: &Catalog, legs: Vec<ResolvedCounterLeg>) -> Result<Vec<EventId>, Error>;
    fn commit_zone_change(&self, state: &mut State, catalog: &Catalog, draft: ZoneDraft) -> Result<Vec<ZoneArrival>, Error>;
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct CastingSubject { pub source: ObjectRef, pub actor: SeatId, pub origin: Zone }

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct AttachmentLink { pub source: ObjectRef, pub recipient: ObjectRef, pub timestamp: Option<u64>, pub effect: Option<crate::state::AttachmentEffect> }

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CastProhibitionReason { SplitSecond, StaticCastProhibition, StaticCastLimit }

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct SpellCastHistoryEvent { pub actor: SeatId, pub object: ObjectRef, pub types: BTreeSet<CardType>, pub mana_value: u32 }

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub struct SpellQueryView {
    pub printed_name: String, pub announced_face_name: Option<String>, pub face_down: bool,
    pub types: BTreeSet<CardType>, pub subtypes: BTreeSet<String>, pub colors: BTreeSet<ManaColor>,
    pub legendary: bool, pub origin_zone: Zone, pub base_mana_value: u32, pub mana_value_per_x: u32,
    pub enchant_spec: Option<String>,
    pub effective_power: Option<i32>, pub alternate_rules_names: BTreeSet<String>,
}
impl Default for SpellQueryView {
    fn default() -> Self {
        Self {
            printed_name: String::new(), announced_face_name: None, face_down: false,
            types: BTreeSet::new(), subtypes: BTreeSet::new(), colors: BTreeSet::new(),
            legendary: false, origin_zone: Zone::Hand, base_mana_value: 0, mana_value_per_x: 0,
            enchant_spec: None, effective_power: None, alternate_rules_names: BTreeSet::new(),
        }
    }
}

#[derive(Clone, Debug, Default)]
pub struct CastRuleWorld {
    pub rules: Vec<StaticCastRule>,
    pub active_seats: BTreeSet<SeatId>,
    pub active_player: SeatId,
    pub step: Step,
    pub intrinsic_split_second_active: bool,
    pub spell_cast_history: Vec<SpellCastHistoryEvent>,
    pub attacked_players_this_turn: BTreeSet<SeatId>,
    pub sorcery_timing_seats: BTreeSet<SeatId>,
    pub land_counts: BTreeMap<SeatId, u32>,
}

#[derive(Clone, Copy, Debug)]
pub struct BuybackPrice<'a> { pub mana: ManaCost, pub graveyard_resolution: bool, pub additional: &'a [BuybackAdditionalCost] }
impl BuybackPrice<'_> {
    pub fn life(self) -> u32 {
        match self.additional.first() { Some(BuybackAdditionalCost::LifePayment { amount }) => *amount, _ => 0 }
    }
    pub fn paid_ability<'a>(self, mut ability: std::borrow::Cow<'a, AbilityDefinition>) -> Result<std::borrow::Cow<'a, AbilityDefinition>, Error> {
        if self.additional.is_empty() { return Ok(ability); }
        if ability.costs.is_some() {
            return Err(Error::new(ErrorCode::InvalidState, "Buyback overlaps another supplemental spell price"));
        }
        let spec = self.object_spec();
        if !spec.objects.is_empty() || spec.random_discard != 0 {
            ability.to_mut().costs = Some(spec);
        }
        Ok(ability)
    }
    pub fn for_quote(self, quote: &CastQuote<'_>) -> bool {
        if self.additional.is_empty() {
            return quote.default_destination == Zone::Battlefield
                || (quote.default_destination == Zone::Graveyard && self.graveyard_resolution);
        }
        quote.default_destination == Zone::Graveyard && quote.ability.costs.is_none()
    }
    pub fn object_spec(self) -> CostSpec {
        let mut spec = CostSpec::default();
        for term in self.additional {
            match term {
                BuybackAdditionalCost::Selected { term } => spec.objects.push(
                    ObjectCost::Selected { term: term.clone() },
                ),
                BuybackAdditionalCost::RandomDiscard { count } => spec.random_discard = *count,
                BuybackAdditionalCost::LifePayment { .. } => {}
            }
        }
        spec
    }
}

#[derive(Clone, Debug, Default, Eq, PartialEq)]
pub struct DeclarationTerms { pub announced_x: Option<u32>, pub kicker_paid: bool, pub entwine_paid: bool, pub addon: Option<crate::artifacts::cost::DeclaredAddon> }
impl DeclarationTerms {
    pub fn raw_price_with_extra_mana(&self, quote: &CastQuote<'_>, extra_mana: &[ManaCost]) -> Result<Price, Error> {
        let invalid_sel = |msg: &str| Error::new(ErrorCode::InvalidSelection, msg);
        let spec = quote.ability.costs.as_ref();
        let mut price = quote.before_reduction;
        if let Some(cost) = spec {
            if let Some(x) = self.announced_x {
                if cost.x_units != 0 {
                    price = price.add_generic(i64::from(x).saturating_mul(i64::from(cost.x_units)));
                }
            }
            if self.kicker_paid {
                if let Some(kicker) = &cost.kicker {
                    price = price.add_fixed(kicker);
                } else if cost.kicker_life.is_none() {
                    return Err(invalid_sel("The selected kicker was not admitted"));
                }
            }
            if self.entwine_paid {
                let entwine = cost
                    .entwine
                    .as_ref()
                    .ok_or_else(|| invalid_sel("The selected entwine was not admitted"))?;
                price = price.add_fixed(&entwine.mana);
            }
            if let Some(addon) = self.addon {
                let approved = cost
                    .addons
                    .iter()
                    .find(|price| price.slot == addon.slot)
                    .ok_or_else(|| invalid_sel("The selected repeatable price slot was not admitted"))?;
                price = price.add_repetitions(&approved.mana, addon.repetitions);
            }
        } else if self.announced_x.is_some()
            || self.kicker_paid
            || self.entwine_paid
            || self.addon.is_some()
        {
            return Err(invalid_sel("This spell does not admit declared additional price terms"));
        }
        for added in extra_mana {
            price = price.add_fixed(added);
        }
        Ok(price)
    }
    pub fn checked_price_with_life_reductions(&self, quote: &CastQuote<'_>, extra: &[ManaCost], generic_discount: i64, colored_discount: [u32; 6], life: [i64; 5]) -> Result<Price, Error> {
        if !quote.path.method.permits_announced_mana_x() && self.announced_x.is_some_and(|x| x != 0) {
            return Err(Error::new(ErrorCode::InvalidSelection, "This fixed alternate price requires X to be zero"));
        }
        let raw = self.raw_price_with_extra_mana(quote, extra)?;
        let base = quote.adjust_total_with_life_reductions(raw, life);
        if generic_discount == 0 && colored_discount == [0; 6] {
            return Ok(base);
        }
        base.apply_discount(generic_discount, colored_discount)
    }
    pub fn checked_price_with_extra_mana(&self, quote: &CastQuote<'_>, extra: &[ManaCost]) -> Result<Price, Error> {
        if !quote.path.method.permits_announced_mana_x() && self.announced_x.is_some_and(|x| x != 0) {
            return Err(Error::new(ErrorCode::InvalidSelection, "This fixed alternate price requires X to be zero"));
        }
        self.price_with_extra_mana(quote, extra)
    }
    pub fn price_with_extra_mana(&self, quote: &CastQuote<'_>, extra: &[ManaCost]) -> Result<Price, Error> {
        Ok(quote.adjust_total(self.raw_price_with_extra_mana(quote, extra)?))
    }
}
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct OfferingChoice { pub subject: ObjectRef, pub credit: ManaCost }
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum LifeCostOrigin<'a> { Battlefield, FixedAlternate(&'a FixedAlternatePayment), PaidGraveyard }
#[derive(Clone, Debug, Default)]
pub struct SpliceOffer { pub slots: Vec<ChoiceSlot>, pub extra_mana: Vec<ManaCost> }
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum EscapeSlotOffer { NotEscape, Unpayable, Slot(ChoiceSlot) }
#[derive(Clone, Debug, Default)]
pub struct DeclaredTargetGroups { pub groups: Vec<crate::artifacts::action_targets::DeclaredTargetGroup>, pub shares: Vec<crate::artifacts::action_targets::DamageShare> }
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct WindowTime { pub turn: u64, pub priority_epoch: u64 }
#[derive(Clone, Debug, Default)]
pub struct DeclarationOffer { pub declaration: Vec<ChoiceSlot>, pub payment: Vec<ChoiceSlot> }
#[derive(Clone, Debug, Default)]
pub struct ModifierPaymentDecl {
    pub convoke: Vec<(ObjectRef, Option<ManaColor>)>,
    pub delve: Vec<ObjectRef>,
    pub improvise: Vec<ObjectRef>,
    pub generic_discount: i64,
    pub colored_discount: [u32; 6],
}
#[derive(Clone, Debug, Default)]
pub struct ColoredLifePlan {
    pub reductions: [i64; 5],
}
impl ColoredLifePlan { pub fn reductions(&self) -> [i64; 5] { self.reductions } }
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct BoundAbilityBody<'a> { pub targets: &'a [TargetRequirement], pub target_groups: &'a [crate::artifacts::TargetGroup], pub instructions: &'a [crate::artifacts::Operation], pub mode: Option<ModeId> }
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum DeclarationSlot { Mode, X, TargetGroup(crate::artifacts::action_targets::TargetGroupId), DamageShare { group: crate::artifacts::action_targets::TargetGroupId, occurrence: u16 }, Addon(CostSlotId), PriceOption }
#[derive(Clone)]
pub struct CastQuote<'a> {
    pub ability: std::borrow::Cow<'a, AbilityDefinition>,
    pub price: Price, pub before_reduction: Price, pub reduction: i64, pub minimum_mana_floor: u16,
    pub spend_scope: SpendScope, pub default_destination: Zone,
    pub path: CastPath<'a>,
    pub printed_symbol: Option<PrintedSymbolPayment>,
    pub offering: Option<OfferingChoice>,
    pub harmonize: Option<HarmonizeChoice>,
    pub colored_life_sources: Vec<ColoredLifeAuthority>,
    pub static_payments: Vec<StaticCastPaymentSource>,
}
impl CastQuote<'_> {
    pub fn with_bargain_reduction(mut self, selected: bool) -> Self {
        let amount = self.ability.costs.as_ref().and_then(|cost| cost.bargain.as_ref())
            .map_or(0, |bargain| bargain.generic_reduction);
        if selected && amount != 0 {
            self.reduction = self.reduction.saturating_add(i64::from(amount));
            self.price = self.adjust_total(self.before_reduction);
        }
        self
    }
    pub fn adjust_total(&self, base: Price) -> Price {
        self.adjust_total_with_life_reductions(base, [0; 5])
    }
    pub fn adjust_total_with_life_reductions(&self, base: Price, reductions: [i64; 5]) -> Price {
        let base = base.adjust_colors(reductions.map(|amount| -amount));
        let current_generic = i64::try_from(base.advice().1).unwrap_or(i64::MAX);
        let reduced = base.reduce_generic(self.reduction.max(0).min(current_generic));
        let reduced = self.offering.map_or(reduced, |payment| reduced.reduce_offering(payment.credit));
        let (colored, generic) = reduced.advice();
        let total = colored.into_iter().map(i64::from).fold(
            i64::try_from(generic).unwrap_or(i64::MAX), i64::saturating_add,
        );
        reduced.add_generic(i64::from(self.minimum_mana_floor).saturating_sub(total).max(0))
    }
    pub fn payment_modifiers(&self, host: &dyn ActionsCastingHost, state: &State, actor: SeatId) -> Vec<crate::artifacts::cost::CostPaymentModifier> {
        host.quote_payment_modifiers(state, actor, self)
    }
}

pub trait StaticCastRuleSpecRuntime {
    #[allow(clippy::too_many_arguments)]
    fn bind(&self, source: ObjectRef, source_controller: SeatId, source_tapped: bool, source_chosen_name: String, source_attached_player: Option<SeatId>, source_attached_creature: bool, linked_exile_names: BTreeSet<String>) -> StaticCastRule;
}

impl StaticCastRuleSpecRuntime for np_card_program::permission_spec::cast_permissions::StaticCastRuleSpec {
    fn bind(&self, source: ObjectRef, source_controller: SeatId, source_tapped: bool, source_chosen_name: String, source_attached_player: Option<SeatId>, source_attached_creature: bool, linked_exile_names: BTreeSet<String>) -> StaticCastRule {
        StaticCastRule {
            kind: self.kind, player_scope: self.player_scope, spell_queries: self.spell_queries.clone(),
            condition: self.condition, origin_zones: self.origin_zones.clone(), maximum_per_turn: self.maximum_per_turn,
            chosen_name: self.chosen_name, affects_abilities: self.affects_abilities, required_enchant_spec: self.required_enchant_spec.clone(),
            player_restriction: self.player_restriction, linked_exile_names, source, source_controller, source_tapped,
            source_chosen_name, source_attached_player, source_attached_creature,
        }
    }
}

// --- Shared cast/land/harmonize types moved from sibling modules to keep
// `np-rules-actions-casting -> np-rules-actions-activate` strictly cycle-free. ---

use crate::state::{CommanderDesignationId, FaceState};
use crate::wire::Action;
use np_rules_state_data::actions::land_entry::LandAnnouncement;

/// Harmonize tap-reduction choice carried on [`CastQuote`].
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct HarmonizeChoice {
    pub subject: ObjectRef,
    pub power: i32,
}

/// Pending land play continuation carried on [`ActionOutcome`].
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct PendingLandPlay {
    pub announcement: LandAnnouncement,
    pub continuation: ZoneContinuation,
}

const CAST_METHOD_SLOT: &str = "cast_method";

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum OfferedCastRoute {
    Printed,
    PrintedPublicZone,
    GrantedPrinted,
    Flashback,
    GrantedFlashback,
    Escape,
    Evoke,
    Bestow,
    Madness,
    Spectacle,
    Foretell,
    Plot,
    Disguise,
    Warp,
    AlternativeFixedMana,
    WebSlinging,
    GraveyardDiscard,
    GraveyardPaid,
    JumpStart,
    Aftermath,
    Harmonize,
    Offering,
    Sneak,
    WithoutManaCost,
    LibraryTopLife,
    Overload,
    GrantedOverload,
    Cleave,
    GrantedCleave,
    Awaken,
    GrantedAwaken,
}

impl OfferedCastRoute {
    const ALL_NON_PRINTED: [Self; 30] = [
        Self::PrintedPublicZone,
        Self::GrantedPrinted,
        Self::Flashback,
        Self::GrantedFlashback,
        Self::Escape,
        Self::Evoke,
        Self::Bestow,
        Self::Madness,
        Self::Spectacle,
        Self::Foretell,
        Self::Plot,
        Self::Disguise,
        Self::Warp,
        Self::AlternativeFixedMana,
        Self::WebSlinging,
        Self::GraveyardDiscard,
        Self::GraveyardPaid,
        Self::JumpStart,
        Self::Aftermath,
        Self::Harmonize,
        Self::Offering,
        Self::Sneak,
        Self::WithoutManaCost,
        Self::LibraryTopLife,
        Self::Overload,
        Self::GrantedOverload,
        Self::Cleave,
        Self::GrantedCleave,
        Self::Awaken,
        Self::GrantedAwaken,
    ];

    fn alias(self) -> &'static str {
        match self {
            Self::Printed => "printed",
            Self::PrintedPublicZone => "printed_public_zone",
            Self::GrantedPrinted => "granted_printed",
            Self::Flashback => "flashback",
            Self::GrantedFlashback => "granted_flashback",
            Self::Escape => "escape",
            Self::Evoke => "evoke",
            Self::Bestow => "bestow",
            Self::Madness => "madness",
            Self::Spectacle => "spectacle",
            Self::Foretell => "foretell",
            Self::Plot => "plot",
            Self::Disguise => "disguise",
            Self::Warp => "warp",
            Self::AlternativeFixedMana => "alternative_fixed_mana",
            Self::WebSlinging => "web_slinging",
            Self::GraveyardDiscard => "graveyard_discard",
            Self::GraveyardPaid => "graveyard_paid",
            Self::JumpStart => "jump_start",
            Self::Aftermath => "aftermath",
            Self::Harmonize => "harmonize",
            Self::Offering => "offering",
            Self::Sneak => "sneak",
            Self::WithoutManaCost => "without_mana_cost",
            Self::LibraryTopLife => "library_top_life",
            Self::Overload => "overload",
            Self::GrantedOverload => "granted_overload",
            Self::Cleave => "cleave",
            Self::GrantedCleave => "granted_cleave",
            Self::Awaken => "awaken",
            Self::GrantedAwaken => "granted_awaken",
        }
    }

    pub fn slot(self) -> Option<ChoiceSlot> {
        (self != Self::Printed).then(|| ChoiceSlot {
            id: CAST_METHOD_SLOT.into(),
            min: 0,
            max: 1,
            options: vec![ChoiceValue::Option {
                id: self.alias().into(),
            }],
        })
    }
}

/// Decode the issued route for clients and authoritative offer consumption.
pub fn offered_cast_route(offer: &Offer) -> Option<OfferedCastRoute> {
    if !matches!(offer.action, Action::Cast { .. }) {
        return None;
    }
    let Some(slot) = offer
        .choices
        .iter()
        .find(|slot| slot.id == CAST_METHOD_SLOT)
    else {
        return Some(OfferedCastRoute::Printed);
    };
    let [ChoiceValue::Option { id }] = slot.options.as_slice() else {
        return None;
    };
    OfferedCastRoute::ALL_NON_PRINTED
        .into_iter()
        .find(|route| route.alias() == id)
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum OriginAuthority {
    Ordinary,
    Commander(CommanderDesignationId),
    PrintedPublicZone,
    Flashback,
    Escape,
    AlternateCost,
    GrantedExile(PlayPermissionId),
    GrantedGraveyard,
    GrantedFreeCast(Option<CommanderDesignationId>),
    ResolutionFreeCast(Option<CommanderDesignationId>),
    Prepared { hybrid: Option<ManaColor> },
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct CastPath<'a> {
    pub method: CastMethod,
    pub authority: OriginAuthority,
    pub base: ManaCost,
    pub alternate_ability: Option<&'a str>,
    pub face: FaceState,
}

impl CastPath<'_> {
    pub fn prepared(self) -> bool {
        matches!(self.authority, OriginAuthority::Prepared { .. })
    }

    pub fn prepared_hybrid(self) -> Option<ManaColor> {
        match self.authority {
            OriginAuthority::Prepared { hybrid } => hybrid,
            _ => None,
        }
    }

    pub fn offered_route(self) -> OfferedCastRoute {
        match (self.method, self.authority) {
            (CastMethod::Flashback, _) => OfferedCastRoute::Flashback,
            (CastMethod::GrantedFlashback, _) => OfferedCastRoute::GrantedFlashback,
            (CastMethod::Escape, _) => OfferedCastRoute::Escape,
            (CastMethod::Evoke, _) => OfferedCastRoute::Evoke,
            (CastMethod::Bestow, _) => OfferedCastRoute::Bestow,
            (CastMethod::Madness, _) => OfferedCastRoute::Madness,
            (CastMethod::Spectacle, _) => OfferedCastRoute::Spectacle,
            (CastMethod::Foretell, _) => OfferedCastRoute::Foretell,
            (CastMethod::Plot, _) => OfferedCastRoute::Plot,
            (CastMethod::Disguise, _) => OfferedCastRoute::Disguise,
            (CastMethod::Warp, _) => OfferedCastRoute::Warp,
            (CastMethod::AlternativeFixedMana, _) => OfferedCastRoute::AlternativeFixedMana,
            (CastMethod::WebSlinging, _) => OfferedCastRoute::WebSlinging,
            (CastMethod::GraveyardDiscard, _) => OfferedCastRoute::GraveyardDiscard,
            (CastMethod::GraveyardPaid, _) => OfferedCastRoute::GraveyardPaid,
            (CastMethod::JumpStart, _) => OfferedCastRoute::JumpStart,
            (CastMethod::Aftermath, _) => OfferedCastRoute::Aftermath,
            (CastMethod::Harmonize, _) => OfferedCastRoute::Harmonize,
            (CastMethod::Offering, _) => OfferedCastRoute::Offering,
            (CastMethod::Sneak, _) => OfferedCastRoute::Sneak,
            (CastMethod::WithoutManaCost, _) => OfferedCastRoute::WithoutManaCost,
            (CastMethod::LibraryTopLife, _) => OfferedCastRoute::LibraryTopLife,
            (CastMethod::Overload, OriginAuthority::GrantedExile(_)) => {
                OfferedCastRoute::GrantedOverload
            }
            (CastMethod::Overload, _) => OfferedCastRoute::Overload,
            (CastMethod::Cleave, OriginAuthority::GrantedExile(_)) => {
                OfferedCastRoute::GrantedCleave
            }
            (CastMethod::Cleave, _) => OfferedCastRoute::Cleave,
            (CastMethod::Awaken, OriginAuthority::GrantedExile(_)) => OfferedCastRoute::GrantedAwaken,
            (CastMethod::Awaken, _) => OfferedCastRoute::Awaken,
            (CastMethod::Printed, OriginAuthority::PrintedPublicZone) => {
                OfferedCastRoute::PrintedPublicZone
            }
            (CastMethod::Printed, OriginAuthority::GrantedExile(_)) => {
                OfferedCastRoute::GrantedPrinted
            }
            (CastMethod::Printed, _) => OfferedCastRoute::Printed,
        }
    }

    pub fn commander(self) -> Option<CommanderDesignationId> {
        match self.authority {
            OriginAuthority::Commander(id) => Some(id),
            OriginAuthority::GrantedFreeCast(id) | OriginAuthority::ResolutionFreeCast(id) => id,
            _ => None,
        }
    }

    pub fn permission(self) -> Option<PlayPermissionId> {
        match self.authority {
            OriginAuthority::GrantedExile(id) => Some(id),
            _ => None,
        }
    }
}

