//! Host adapters implementing `ActionsTargetsHost`, `ActionsPaymentHost`, and
//! `ActionsCastingHost` for [`ActionsAdapter<C>`] where `C: ActionsHostCallbacks`.
//!
//! Uses a lexical [`ScopedTargetsAdapter`] inside `declaration_offer` instead of
//! any `thread_local!` global state.

use std::collections::{BTreeMap, BTreeSet};
use std::sync::Arc;

use np_card_program::artifacts::activation::ActivationSpec;
use np_card_program::artifacts::activation_requirements::{
    ActivationRequirements, SourceCounterCost,
};
use np_card_program::artifacts::cast_permissions::CastMethod;
use np_card_program::artifacts::continuous::GrantedAbility;
use np_card_program::artifacts::cost::{CostPaymentModifier, CostSlotId, CostSpec, ObjectCost};
use np_card_program::artifacts::object_predicate::{
    CombatStateFilter, DamageHistoryFilter, StackItemFilter,
};
use np_card_program::artifacts::quantity::{PublicCondition, QueryQuantity};
use np_card_program::artifacts::{
    AbilityDefinition, AbilityId, AbilityKind, ActivationResult, CardDefinition, CardFaceRef,
    CardType, CounterKind, ManaBundle, ManaColor, ManaCost, ManaOutput, ManaSpendRestriction,
    ObjectPredicate, TargetGroup, TargetRequirement,
};
use np_game_state::object_forms::RoomDoorTransition;
use np_rules_actions_casting::host as ch;
use np_rules_actions_payment::host as ph;
use np_rules_actions_targets::host as th;
use np_rules_combat as combat;
use np_rules_events_core as ev_core;
use np_rules_events_domains as ev_domains;
use np_rules_events_occurrences as ev_occ;
use np_rules_events_zones as ev_zones;
use np_rules_events_zones::events::zone::ZoneProposalExt as _;
use np_rules_layers::{self as layers, CharacteristicRead, MatchContext, ReadStage};
use np_rules_state::{
    StateCountersExt2 as _, StateExt as _, StateManaExt as _, StateManaPureExt as _,
    StateObjectFormsExt as _, StateObjectFormsPureExt as _, StateObjectsExt as _,
    StateObjectsPureExt as _, StatePlayPermissionsExt as _, StatePlayPermissionsPureExt as _,
    StatePlayerCountersExt as _, StatePureExt as _, StateRngExt as _,
};
use np_rules_state_data::artifacts::activation_requirements::PaidCounterCost;
use np_rules_state_data::artifacts::cost::{
    CostDeclaration, DeclaredAddon, ModeId, PaidCostReceipt, PaidObjectCost, PrintedSymbolPayment,
};
use np_rules_state_data::artifacts::static_payment::StaticCastPaymentSource;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::events::{
    DepartureCause, DepartureReceipt, Event, EventError, EventId, EventKind, PaidDepartureKind,
    ZoneArrival, ZoneOptions, ZoneProposal,
};
use np_rules_state_data::layers::CharacteristicFacts;
use np_rules_state_data::scheduler::child_cast::{ChildMana, ChildQuote};
use np_rules_state_data::scheduler::StackEntry;
use np_rules_state_data::state::{
    Card, ConsumedPlayPermission, ExileDesignationKind, FaceState, ManaPool, ManaSourceLot,
    ObjectRef, PlayPermissionId, Player, PlayerCounterName, ReversibleManaStamp, RoomDoor,
    SeatId, SpentManaPortion, StackId, State, Zone,
};
use np_rules_state_data::wire::{
    ChoiceSlot, ChoiceValue, Error, ErrorCode, ManaModeId, Offer, Selection, Target,
};

use crate::actions::{self, ActionOutcome, PriorityContext, TargetContext};
use crate::{ActionsAdapter, ActionsHostCallbacks};

type ZoneDraft = ev_zones::events::zone::ZoneDraft;
type ZoneProgress = ev_zones::events::zone::ZoneProgress;
type DepartureDemand = ev_zones::events::DepartureDemand;
type PaidCounterRemoval = ev_domains::counters::PaidCounterRemoval;
type ResolvedCounterLeg = ev_domains::counters::ResolvedCounterLeg;
type PreparedCounters = ev_domains::counters::PreparedCounters;
type CounterDirection = ev_domains::counters::CounterDirection;
type ManaProductionProposal = ev_domains::mana_production::ManaProductionProposal;
type ManaLotSpec = ev_domains::mana_production::ManaLotSpec;

#[derive(Clone, Copy)]
struct DeclarationPaymentOverride<'a> {
    scope: np_rules_actions_payment::resources::SpendScope,
    funding: &'a [np_rules_actions_payment::funding::FundingGroup],
}

struct ScopedTargetsAdapter<'a, C> {
    cb: &'a ActionsAdapter<C>,
    override_ctx: DeclarationPaymentOverride<'a>,
}

// ---------------------------------------------------------------------------
// Lossless type conversion helpers between the three independent crates
// ---------------------------------------------------------------------------

#[inline]
pub fn t_prio_to_rt(ctx: np_rules_actions_targets::actions::PriorityContext) -> PriorityContext {
    PriorityContext {
        is_active_player: ctx.is_active_player,
        in_main_phase: ctx.in_main_phase,
        stack_is_empty: ctx.stack_is_empty,
    }
}

#[inline]
pub fn rt_prio_to_p(ctx: PriorityContext) -> ph::PriorityContext {
    ph::PriorityContext {
        is_active_player: ctx.is_active_player,
        in_main_phase: ctx.in_main_phase,
        stack_is_empty: ctx.stack_is_empty,
    }
}

#[inline]
pub fn p_prio_to_rt(ctx: ph::PriorityContext) -> PriorityContext {
    PriorityContext {
        is_active_player: ctx.is_active_player,
        in_main_phase: ctx.in_main_phase,
        stack_is_empty: ctx.stack_is_empty,
    }
}

#[inline]
pub fn rt_prio_to_c(ctx: PriorityContext) -> ch::PriorityContext {
    ch::PriorityContext {
        is_active_player: ctx.is_active_player,
        in_main_phase: ctx.in_main_phase,
        stack_is_empty: ctx.stack_is_empty,
    }
}

#[inline]
pub fn c_prio_to_rt(ctx: ch::PriorityContext) -> PriorityContext {
    PriorityContext {
        is_active_player: ctx.is_active_player,
        in_main_phase: ctx.in_main_phase,
        stack_is_empty: ctx.stack_is_empty,
    }
}

#[inline]
pub fn rt_tctx_to_p(ctx: TargetContext) -> ph::TargetContext {
    ph::TargetContext {
        actor: ctx.actor,
        source: ctx.source,
        source_stack: ctx.source_stack,
    }
}

#[inline]
pub fn p_tctx_to_rt(ctx: ph::TargetContext) -> TargetContext {
    TargetContext {
        actor: ctx.actor,
        source: ctx.source,
        source_stack: ctx.source_stack,
    }
}

#[inline]
pub fn rt_tctx_to_c(ctx: TargetContext) -> ch::TargetContext {
    ch::TargetContext {
        actor: ctx.actor,
        source: ctx.source,
        source_stack: ctx.source_stack,
    }
}

#[inline]
pub fn c_tctx_to_rt(ctx: ch::TargetContext) -> TargetContext {
    TargetContext {
        actor: ctx.actor,
        source: ctx.source,
        source_stack: ctx.source_stack,
    }
}

#[inline]
pub fn p_domain_to_t(
    domain: np_rules_actions_payment::payment::QuotedSlotDomain,
) -> np_rules_actions_targets::actions::payment::QuotedSlotDomain {
    match domain {
        np_rules_actions_payment::payment::QuotedSlotDomain::Unchanged => {
            np_rules_actions_targets::actions::payment::QuotedSlotDomain::Unchanged
        }
        np_rules_actions_payment::payment::QuotedSlotDomain::Inactive => {
            np_rules_actions_targets::actions::payment::QuotedSlotDomain::Inactive
        }
        np_rules_actions_payment::payment::QuotedSlotDomain::Constrained { min, max, options } => {
            np_rules_actions_targets::actions::payment::QuotedSlotDomain::Constrained {
                min,
                max,
                options,
            }
        }
    }
}

#[inline]
pub fn t_domain_to_p(
    domain: np_rules_actions_targets::actions::payment::QuotedSlotDomain,
) -> np_rules_actions_payment::payment::QuotedSlotDomain {
    match domain {
        np_rules_actions_targets::actions::payment::QuotedSlotDomain::Unchanged => {
            np_rules_actions_payment::payment::QuotedSlotDomain::Unchanged
        }
        np_rules_actions_targets::actions::payment::QuotedSlotDomain::Inactive => {
            np_rules_actions_payment::payment::QuotedSlotDomain::Inactive
        }
        np_rules_actions_targets::actions::payment::QuotedSlotDomain::Constrained {
            min,
            max,
            options,
        } => np_rules_actions_payment::payment::QuotedSlotDomain::Constrained {
            min,
            max,
            options,
        },
    }
}

#[inline]
pub fn p_update_to_t(
    u: np_rules_actions_payment::payment::QuoteDomainUpdate,
) -> np_rules_actions_targets::actions::payment::QuoteDomainUpdate {
    np_rules_actions_targets::actions::payment::QuoteDomainUpdate {
        slot: u.slot,
        domain: p_domain_to_t(u.domain),
    }
}

#[inline]
pub fn t_update_to_p(
    u: np_rules_actions_targets::actions::payment::QuoteDomainUpdate,
) -> np_rules_actions_payment::payment::QuoteDomainUpdate {
    np_rules_actions_payment::payment::QuoteDomainUpdate {
        slot: u.slot,
        domain: t_domain_to_p(u.domain),
    }
}

#[inline]
pub fn p_quote_to_t(
    q: np_rules_actions_payment::payment::PaymentQuote,
) -> np_rules_actions_targets::actions::payment::PaymentQuote {
    np_rules_actions_targets::actions::payment::PaymentQuote {
        next: q.next,
        can_finish: q.can_finish,
        price: q.price,
        updates: q.updates.into_iter().map(p_update_to_t).collect(),
    }
}

#[inline]
pub fn p_domain_to_c(
    domain: np_rules_actions_payment::payment::QuotedSlotDomain,
) -> ch::QuotedSlotDomain {
    match domain {
        np_rules_actions_payment::payment::QuotedSlotDomain::Unchanged => {
            ch::QuotedSlotDomain::Unchanged
        }
        np_rules_actions_payment::payment::QuotedSlotDomain::Inactive => {
            ch::QuotedSlotDomain::Inactive
        }
        np_rules_actions_payment::payment::QuotedSlotDomain::Constrained { min, max, options } => {
            ch::QuotedSlotDomain::Constrained { min, max, options }
        }
    }
}

#[inline]
pub fn c_domain_to_p(
    domain: ch::QuotedSlotDomain,
) -> np_rules_actions_payment::payment::QuotedSlotDomain {
    match domain {
        ch::QuotedSlotDomain::Unchanged => {
            np_rules_actions_payment::payment::QuotedSlotDomain::Unchanged
        }
        ch::QuotedSlotDomain::Inactive => {
            np_rules_actions_payment::payment::QuotedSlotDomain::Inactive
        }
        ch::QuotedSlotDomain::Constrained { min, max, options } => {
            np_rules_actions_payment::payment::QuotedSlotDomain::Constrained { min, max, options }
        }
    }
}

#[inline]
pub fn p_update_to_c(
    u: np_rules_actions_payment::payment::QuoteDomainUpdate,
) -> ch::QuoteDomainUpdate {
    ch::QuoteDomainUpdate {
        slot: u.slot,
        domain: p_domain_to_c(u.domain),
    }
}

#[inline]
pub fn c_update_to_p(
    u: ch::QuoteDomainUpdate,
) -> np_rules_actions_payment::payment::QuoteDomainUpdate {
    np_rules_actions_payment::payment::QuoteDomainUpdate {
        slot: u.slot,
        domain: c_domain_to_p(u.domain),
    }
}

#[inline]
pub fn p_quote_to_c(q: np_rules_actions_payment::payment::PaymentQuote) -> ch::PaymentQuote {
    ch::PaymentQuote {
        next: q.next,
        can_finish: q.can_finish,
        price: q.price,
        updates: q.updates.into_iter().map(p_update_to_c).collect(),
    }
}

#[inline]
pub fn c_quote_to_p(q: ch::PaymentQuote) -> np_rules_actions_payment::payment::PaymentQuote {
    np_rules_actions_payment::payment::PaymentQuote {
        next: q.next,
        can_finish: q.can_finish,
        price: q.price,
        updates: q.updates.into_iter().map(c_update_to_p).collect(),
    }
}

#[inline]
pub fn p_price_to_t(
    price: np_rules_actions_payment::payment::Price,
) -> np_rules_actions_targets::actions::payment::Price {
    np_rules_actions_targets::actions::payment::Price {
        generic: price.generic,
        fixed: price.fixed,
        snow: price.snow,
    }
}

#[inline]
pub fn t_price_to_p(
    price: np_rules_actions_targets::actions::payment::Price,
) -> np_rules_actions_payment::payment::Price {
    np_rules_actions_payment::payment::Price {
        generic: price.generic,
        fixed: price.fixed,
        snow: price.snow,
    }
}

#[inline]
pub fn p_price_to_c(price: np_rules_actions_payment::payment::Price) -> ch::Price {
    ch::Price {
        generic: price.generic,
        fixed: price.fixed,
        snow: price.snow,
    }
}

#[inline]
pub fn c_price_to_p(price: ch::Price) -> np_rules_actions_payment::payment::Price {
    np_rules_actions_payment::payment::Price {
        generic: price.generic,
        fixed: price.fixed,
        snow: price.snow,
    }
}

#[inline]
pub fn p_lot_to_c(lot: np_rules_actions_payment::events::ManaLotSpec) -> ch::ManaLotSpec {
    ch::ManaLotSpec {
        provider: lot.provider,
        ability: lot.ability,
        bundle: lot.bundle,
        restriction: lot.restriction,
        snow: lot.snow,
        treasure: lot.treasure,
    }
}

#[inline]
pub fn c_lot_to_p(lot: ch::ManaLotSpec) -> np_rules_actions_payment::events::ManaLotSpec {
    np_rules_actions_payment::events::ManaLotSpec {
        provider: lot.provider,
        ability: lot.ability,
        bundle: lot.bundle,
        restriction: lot.restriction,
        snow: lot.snow,
        treasure: lot.treasure,
    }
}

#[inline]
pub fn rt_lot_to_p(lot: ManaLotSpec) -> np_rules_actions_payment::events::ManaLotSpec {
    np_rules_actions_payment::events::ManaLotSpec {
        provider: lot.provider,
        ability: lot.ability,
        bundle: lot.bundle,
        restriction: lot.restriction,
        snow: lot.snow,
        treasure: lot.treasure,
    }
}

#[inline]
pub fn p_step_to_c(step: &np_rules_actions_payment::funding::FundingStep) -> ch::FundingStep {
    ch::FundingStep {
        source: step.source,
        ability: step.ability.clone(),
        mode: step.mode,
        input: step.input,
        restriction: step.restriction.clone(),
        bundle: step.bundle,
        quoted_lots: step
            .quoted_lots
            .as_ref()
            .map(|lots| lots.iter().cloned().map(p_lot_to_c).collect()),
        self_damage: step.self_damage,
    }
}

#[inline]
pub fn c_step_to_p(step: &ch::FundingStep) -> np_rules_actions_payment::funding::FundingStep {
    np_rules_actions_payment::funding::FundingStep {
        source: step.source,
        ability: step.ability.clone(),
        mode: step.mode,
        input: step.input,
        restriction: step.restriction.clone(),
        bundle: step.bundle,
        quoted_lots: step
            .quoted_lots
            .as_ref()
            .map(|lots| lots.iter().cloned().map(c_lot_to_p).collect()),
        self_damage: step.self_damage,
    }
}

#[inline]
pub fn p_group_to_c(g: &np_rules_actions_payment::funding::FundingGroup) -> ch::FundingGroup {
    ch::FundingGroup {
        source: g.source,
        modes: g.modes.iter().map(p_step_to_c).collect(),
    }
}

#[inline]
pub fn c_group_to_p(g: &ch::FundingGroup) -> np_rules_actions_payment::funding::FundingGroup {
    np_rules_actions_payment::funding::FundingGroup {
        source: g.source,
        modes: g.modes.iter().map(c_step_to_p).collect(),
    }
}

#[inline]
pub fn c_groups_to_p(
    groups: &[ch::FundingGroup],
) -> Vec<np_rules_actions_payment::funding::FundingGroup> {
    groups.iter().map(c_group_to_p).collect()
}

#[inline]
pub fn p_groups_to_c(
    groups: &[np_rules_actions_payment::funding::FundingGroup],
) -> Vec<ch::FundingGroup> {
    groups.iter().map(p_group_to_c).collect()
}

#[inline]
pub fn c_spend_ctx_to_p(
    ctx: ch::SpendContext,
) -> np_rules_actions_payment::resources::SpendContext {
    use np_rules_actions_payment::resources::{
        CreatureTypes, SpellSpendIdentity as PIdentity, SpendContext as PSpendContext,
        SpendPurpose as PPurpose,
    };
    let purpose = match ctx.purpose {
        ch::SpendPurpose::SpecialAction => PPurpose::SpecialAction,
        ch::SpendPurpose::Spell => PPurpose::Spell,
        ch::SpendPurpose::ActivatedAbility => PPurpose::ActivatedAbility,
        ch::SpendPurpose::ResolutionPayment => PPurpose::ResolutionPayment,
    };
    let spell_identity = ctx.spell_identity.map(|id| PIdentity {
        legendary: id.legendary,
        has_devoid: id.has_devoid,
        owned_by_caster: id.owned_by_caster,
        facedown: id.facedown,
        mana_value: id.mana_value,
        printed_x: id.printed_x,
        own_commander: id.own_commander,
    });
    PSpendContext {
        purpose,
        card_types: ctx.card_types,
        colors: ctx.colors,
        origin_zone: ctx
            .origin_zone
            .map(np_rules_actions_payment::resources::zone_bit),
        requires_snow: ctx.requires_snow,
        is_kicked: ctx.is_kicked,
        spell_identity,
        face_up_creature: ctx.face_up_creature,
        is_equip_ability: ctx.is_equip,
        ability_source_colors_known: ctx.ability_source_colors_known,
        has_equipment_subtype: ctx.has_equipment_subtype,
        creature_types: CreatureTypes::from_bits(ctx.creature_types),
        subtype_count: ctx.subtype_count,
        subtype_hashes: ctx.subtypes_raw,
    }
}

#[inline]
pub fn p_spend_ctx_to_c(
    ctx: np_rules_actions_payment::resources::SpendContext,
) -> ch::SpendContext {
    use np_rules_actions_payment::resources::SpendPurpose as PPurpose;
    let purpose = match ctx.purpose {
        PPurpose::SpecialAction => ch::SpendPurpose::SpecialAction,
        PPurpose::Spell => ch::SpendPurpose::Spell,
        PPurpose::ActivatedAbility => ch::SpendPurpose::ActivatedAbility,
        PPurpose::ResolutionPayment => ch::SpendPurpose::ResolutionPayment,
    };
    let origin_zone = ctx.origin_zone.and_then(|bit| match bit {
        x if x == 1 << 0 => Some(Zone::Library),
        x if x == 1 << 1 => Some(Zone::Hand),
        x if x == 1 << 2 => Some(Zone::Battlefield),
        x if x == 1 << 3 => Some(Zone::Graveyard),
        x if x == 1 << 4 => Some(Zone::Exile),
        x if x == 1 << 5 => Some(Zone::Command),
        x if x == 1 << 6 => Some(Zone::Stack),
        x if x == 1 << 7 => Some(Zone::Outside),
        _ => None,
    });
    let spell_identity = ctx.spell_identity.map(|id| ch::SpellSpendIdentity {
        legendary: id.legendary,
        has_devoid: id.has_devoid,
        owned_by_caster: id.owned_by_caster,
        facedown: id.facedown,
        mana_value: id.mana_value,
        printed_x: id.printed_x,
        own_commander: id.own_commander,
    });
    ch::SpendContext {
        purpose,
        card_types: ctx.card_types,
        colors: ctx.colors,
        origin_zone,
        requires_snow: ctx.requires_snow,
        is_kicked: ctx.is_kicked,
        spell_identity,
        face_up_creature: ctx.face_up_creature,
        is_equip: ctx.is_equip_ability,
        ability_source_colors_known: ctx.ability_source_colors_known,
        has_equipment_subtype: ctx.has_equipment_subtype,
        creature_types: ctx.creature_types.bits(),
        subtypes_raw: ctx.subtype_hashes,
        subtype_count: ctx.subtype_count,
    }
}

#[inline]
pub fn c_scope_to_p(scope: ch::SpendScope) -> np_rules_actions_payment::resources::SpendScope {
    match scope {
        ch::SpendScope::CreatureSpell => np_rules_actions_payment::resources::SpendScope::CreatureSpell,
        ch::SpendScope::Other => np_rules_actions_payment::resources::SpendScope::Other,
        ch::SpendScope::Context(ctx) => {
            np_rules_actions_payment::resources::SpendScope::Context(c_spend_ctx_to_p(ctx))
        }
        ch::SpendScope::ExiledSpellAnyColor(ctx) => {
            np_rules_actions_payment::resources::SpendScope::ExiledSpellAnyColor(c_spend_ctx_to_p(ctx))
        }
        ch::SpendScope::ExiledSpellAnyType(ctx) => {
            np_rules_actions_payment::resources::SpendScope::ExiledSpellAnyType(c_spend_ctx_to_p(ctx))
        }
    }
}

#[inline]
pub fn p_scope_to_c(scope: np_rules_actions_payment::resources::SpendScope) -> ch::SpendScope {
    match scope {
        np_rules_actions_payment::resources::SpendScope::CreatureSpell => ch::SpendScope::CreatureSpell,
        np_rules_actions_payment::resources::SpendScope::Other => ch::SpendScope::Other,
        np_rules_actions_payment::resources::SpendScope::Context(ctx) => {
            ch::SpendScope::Context(p_spend_ctx_to_c(ctx))
        }
        np_rules_actions_payment::resources::SpendScope::ExiledSpellAnyColor(ctx) => {
            ch::SpendScope::ExiledSpellAnyColor(p_spend_ctx_to_c(ctx))
        }
        np_rules_actions_payment::resources::SpendScope::ExiledSpellAnyType(ctx) => {
            ch::SpendScope::ExiledSpellAnyType(p_spend_ctx_to_c(ctx))
        }
    }
}

#[inline]
pub fn c_plan_to_p(plan: ch::PaymentPlan) -> np_rules_actions_payment::payment::PaymentPlan {
    np_rules_actions_payment::payment::PaymentPlan {
        scope: c_scope_to_p(plan.scope),
        steps: plan.steps.iter().map(c_step_to_p).collect(),
        remaining: plan.remaining,
        spent: plan.spent,
        restricted_spent: plan.restricted_spent,
        snow_unrestricted: plan.snow_unrestricted,
        snow_creature_only: plan.snow_creature_only,
    }
}

#[inline]
pub fn p_plan_to_c(plan: np_rules_actions_payment::payment::PaymentPlan) -> ch::PaymentPlan {
    ch::PaymentPlan {
        scope: p_scope_to_c(plan.scope),
        steps: plan.steps.iter().map(p_step_to_c).collect(),
        remaining: plan.remaining,
        spent: plan.spent,
        restricted_spent: plan.restricted_spent,
        snow_unrestricted: plan.snow_unrestricted,
        snow_creature_only: plan.snow_creature_only,
    }
}

#[inline]
pub fn c_origin_to_p(
    auth: np_rules_actions_casting::cast_paths::OriginAuthority,
) -> ph::OriginAuthority {
    use np_rules_actions_casting::cast_paths::OriginAuthority as CA;
    match auth {
        CA::Ordinary => ph::OriginAuthority::Ordinary,
        CA::Commander(id) => ph::OriginAuthority::Commander(id),
        CA::PrintedPublicZone => ph::OriginAuthority::PrintedPublicZone,
        CA::Flashback => ph::OriginAuthority::Flashback,
        CA::Escape => ph::OriginAuthority::Escape,
        CA::AlternateCost => ph::OriginAuthority::AlternateCost,
        CA::GrantedExile(id) => ph::OriginAuthority::GrantedExile(id),
        CA::GrantedGraveyard => ph::OriginAuthority::GrantedGraveyard,
        CA::GrantedFreeCast(id) => ph::OriginAuthority::GrantedFreeCast(id),
        CA::ResolutionFreeCast(id) => ph::OriginAuthority::ResolutionFreeCast(id),
        CA::Prepared { hybrid } => ph::OriginAuthority::Prepared { hybrid },
    }
}

#[inline]
pub fn p_origin_to_c(
    auth: ph::OriginAuthority,
) -> np_rules_actions_casting::cast_paths::OriginAuthority {
    use np_rules_actions_casting::cast_paths::OriginAuthority as CA;
    match auth {
        ph::OriginAuthority::Ordinary => CA::Ordinary,
        ph::OriginAuthority::Commander(id) => CA::Commander(id),
        ph::OriginAuthority::PrintedPublicZone => CA::PrintedPublicZone,
        ph::OriginAuthority::Flashback => CA::Flashback,
        ph::OriginAuthority::Escape => CA::Escape,
        ph::OriginAuthority::AlternateCost => CA::AlternateCost,
        ph::OriginAuthority::GrantedExile(id) => CA::GrantedExile(id),
        ph::OriginAuthority::GrantedGraveyard => CA::GrantedGraveyard,
        ph::OriginAuthority::GrantedFreeCast(id) => CA::GrantedFreeCast(id),
        ph::OriginAuthority::ResolutionFreeCast(id) => CA::ResolutionFreeCast(id),
        ph::OriginAuthority::Prepared { hybrid } => CA::Prepared { hybrid },
    }
}

#[inline]
pub fn c_path_to_p(path: np_rules_actions_casting::cast_paths::CastPath<'_>) -> ph::CastPath {
    ph::CastPath {
        method: path.method,
        authority: c_origin_to_p(path.authority),
        base: path.base,
        alternate_ability: path.alternate_ability.map(str::to_owned),
        face: path.face,
    }
}

#[inline]
pub fn p_route_to_c(
    route: ph::OfferedCastRoute,
) -> np_rules_actions_casting::cast_paths::OfferedCastRoute {
    use np_rules_actions_casting::cast_paths::OfferedCastRoute as CR;
    match route {
        ph::OfferedCastRoute::Printed => CR::Printed,
        ph::OfferedCastRoute::PrintedPublicZone => CR::PrintedPublicZone,
        ph::OfferedCastRoute::GrantedPrinted => CR::GrantedPrinted,
        ph::OfferedCastRoute::Flashback => CR::Flashback,
        ph::OfferedCastRoute::GrantedFlashback => CR::GrantedFlashback,
        ph::OfferedCastRoute::Escape => CR::Escape,
        ph::OfferedCastRoute::Evoke => CR::Evoke,
        ph::OfferedCastRoute::Bestow => CR::Bestow,
        ph::OfferedCastRoute::Madness => CR::Madness,
        ph::OfferedCastRoute::Spectacle => CR::Spectacle,
        ph::OfferedCastRoute::Foretell => CR::Foretell,
        ph::OfferedCastRoute::Plot => CR::Plot,
        ph::OfferedCastRoute::Disguise => CR::Disguise,
        ph::OfferedCastRoute::Warp => CR::Warp,
        ph::OfferedCastRoute::AlternativeFixedMana => CR::AlternativeFixedMana,
        ph::OfferedCastRoute::WebSlinging => CR::WebSlinging,
        ph::OfferedCastRoute::GraveyardDiscard => CR::GraveyardDiscard,
        ph::OfferedCastRoute::GraveyardPaid => CR::GraveyardPaid,
        ph::OfferedCastRoute::JumpStart => CR::JumpStart,
        ph::OfferedCastRoute::Aftermath => CR::Aftermath,
        ph::OfferedCastRoute::Harmonize => CR::Harmonize,
        ph::OfferedCastRoute::Offering => CR::Offering,
        ph::OfferedCastRoute::Sneak => CR::Sneak,
        ph::OfferedCastRoute::WithoutManaCost => CR::WithoutManaCost,
        ph::OfferedCastRoute::LibraryTopLife => CR::LibraryTopLife,
        ph::OfferedCastRoute::Overload => CR::Overload,
        ph::OfferedCastRoute::GrantedOverload => CR::GrantedOverload,
        ph::OfferedCastRoute::Cleave => CR::Cleave,
        ph::OfferedCastRoute::GrantedCleave => CR::GrantedCleave,
        ph::OfferedCastRoute::Awaken => CR::Awaken,
        ph::OfferedCastRoute::GrantedAwaken => CR::GrantedAwaken,
    }
}

#[inline]
pub fn c_route_to_p(
    route: np_rules_actions_casting::cast_paths::OfferedCastRoute,
) -> ph::OfferedCastRoute {
    use np_rules_actions_casting::cast_paths::OfferedCastRoute as CR;
    match route {
        CR::Printed => ph::OfferedCastRoute::Printed,
        CR::PrintedPublicZone => ph::OfferedCastRoute::PrintedPublicZone,
        CR::GrantedPrinted => ph::OfferedCastRoute::GrantedPrinted,
        CR::Flashback => ph::OfferedCastRoute::Flashback,
        CR::GrantedFlashback => ph::OfferedCastRoute::GrantedFlashback,
        CR::Escape => ph::OfferedCastRoute::Escape,
        CR::Evoke => ph::OfferedCastRoute::Evoke,
        CR::Bestow => ph::OfferedCastRoute::Bestow,
        CR::Madness => ph::OfferedCastRoute::Madness,
        CR::Spectacle => ph::OfferedCastRoute::Spectacle,
        CR::Foretell => ph::OfferedCastRoute::Foretell,
        CR::Plot => ph::OfferedCastRoute::Plot,
        CR::Disguise => ph::OfferedCastRoute::Disguise,
        CR::Warp => ph::OfferedCastRoute::Warp,
        CR::AlternativeFixedMana => ph::OfferedCastRoute::AlternativeFixedMana,
        CR::WebSlinging => ph::OfferedCastRoute::WebSlinging,
        CR::GraveyardDiscard => ph::OfferedCastRoute::GraveyardDiscard,
        CR::GraveyardPaid => ph::OfferedCastRoute::GraveyardPaid,
        CR::JumpStart => ph::OfferedCastRoute::JumpStart,
        CR::Aftermath => ph::OfferedCastRoute::Aftermath,
        CR::Harmonize => ph::OfferedCastRoute::Harmonize,
        CR::Offering => ph::OfferedCastRoute::Offering,
        CR::Sneak => ph::OfferedCastRoute::Sneak,
        CR::WithoutManaCost => ph::OfferedCastRoute::WithoutManaCost,
        CR::LibraryTopLife => ph::OfferedCastRoute::LibraryTopLife,
        CR::Overload => ph::OfferedCastRoute::Overload,
        CR::GrantedOverload => ph::OfferedCastRoute::GrantedOverload,
        CR::Cleave => ph::OfferedCastRoute::Cleave,
        CR::GrantedCleave => ph::OfferedCastRoute::GrantedCleave,
        CR::Awaken => ph::OfferedCastRoute::Awaken,
        CR::GrantedAwaken => ph::OfferedCastRoute::GrantedAwaken,
    }
}

#[inline]
pub fn p_cast_quote_to_c<'a>(
    q: np_rules_actions_payment::cast_costs::CastQuote<'a>,
    printed: &'a CardDefinition,
) -> ch::CastQuote<'a> {
    let alternate_ability = q.path.alternate_ability.as_deref().and_then(|id| {
        printed
            .abilities
            .iter()
            .find(|ab| ab.id == id)
            .map(|ab| ab.id.as_str())
            .or_else(|| {
                printed.secondary_face.as_ref().and_then(|f| {
                    f.abilities
                        .iter()
                        .find(|ab| ab.id == id)
                        .map(|ab| ab.id.as_str())
                })
            })
    });
    ch::CastQuote {
        ability: q.ability,
        price: p_price_to_c(q.price),
        before_reduction: p_price_to_c(q.before_reduction),
        reduction: q.reduction,
        minimum_mana_floor: q.minimum_mana_floor,
        spend_scope: p_scope_to_c(q.spend_scope),
        default_destination: q.default_destination,
        path: np_rules_actions_casting::cast_paths::CastPath {
            method: q.path.method,
            authority: p_origin_to_c(q.path.authority),
            base: q.path.base,
            alternate_ability,
            face: q.path.face,
        },
        printed_symbol: q.printed_symbol,
        offering: q.offering.map(|o| ch::OfferingChoice {
            subject: o.subject,
            credit: o.credit,
        }),
        harmonize: q
            .harmonize
            .map(|h| np_rules_actions_casting::harmonize::Choice {
                subject: h.subject,
                power: h.power,
            }),
        colored_life_sources: q.colored_life_sources,
        static_payments: q.static_payments,
    }
}

#[inline]
pub fn c_cast_quote_to_p<'a>(
    q: &ch::CastQuote<'a>,
) -> np_rules_actions_payment::cast_costs::CastQuote<'a> {
    np_rules_actions_payment::cast_costs::CastQuote {
        ability: q.ability.clone(),
        price: c_price_to_p(q.price),
        before_reduction: c_price_to_p(q.before_reduction),
        reduction: q.reduction,
        minimum_mana_floor: q.minimum_mana_floor,
        spend_scope: c_scope_to_p(q.spend_scope),
        default_destination: q.default_destination,
        path: c_path_to_p(q.path),
        printed_symbol: q.printed_symbol,
        offering: q
            .offering
            .map(|o| np_rules_actions_payment::offering::Choice {
                subject: o.subject,
                credit: o.credit,
            }),
        harmonize: q.harmonize.map(|h| ph::HarmonizeChoice {
            subject: h.subject,
            power: h.power,
        }),
        colored_life_sources: q.colored_life_sources.clone(),
        static_payments: q.static_payments.clone(),
    }
}

#[inline]
pub fn c_terms_to_t(
    terms: ch::DeclarationTerms,
) -> np_rules_actions_targets::actions::declaration::Terms {
    np_rules_actions_targets::actions::declaration::Terms {
        announced_x: terms.announced_x,
        kicker_paid: terms.kicker_paid,
        entwine_paid: terms.entwine_paid,
        addon: terms.addon,
    }
}

#[inline]
pub fn t_terms_to_c(
    terms: np_rules_actions_targets::actions::declaration::Terms,
) -> ch::DeclarationTerms {
    ch::DeclarationTerms {
        announced_x: terms.announced_x,
        kicker_paid: terms.kicker_paid,
        entwine_paid: terms.entwine_paid,
        addon: terms.addon,
    }
}

#[inline]
pub fn p_cast_quote_to_t<'a>(
    quote: &'a np_rules_actions_payment::cast_costs::CastQuote<'_>,
    funding: &'a np_rules_actions_targets::host::DeclarationFunding,
) -> np_rules_actions_targets::actions::declaration::CastQuote<'a> {
    np_rules_actions_targets::actions::declaration::CastQuote {
        ability: quote.ability.as_ref(),
        method: quote.path.method,
        before_reduction: p_price_to_t(quote.before_reduction),
        price: p_price_to_t(quote.price),
        reduction: quote.reduction,
        offering_credit: quote.offering.map(|o| o.credit),
        minimum_mana_floor: quote.minimum_mana_floor,
        colored_life_sources: &quote.colored_life_sources,
        printed_symbol: quote.printed_symbol.and_then(|s| match s {
            PrintedSymbolPayment::Mana { color } => Some(color),
            _ => None,
        }),
        funding,
    }
}

pub fn checked_price_with_life_reductions(
    terms: np_rules_actions_targets::actions::declaration::Terms,
    quote: &np_rules_actions_payment::cast_costs::CastQuote<'_>,
    extra_mana: &[ManaCost],
    discount: &np_rules_actions_payment::host::AdditionalCastDiscount,
    reductions: [i64; 5],
) -> Result<np_rules_actions_payment::payment::Price, Error> {
    let funding = np_rules_actions_targets::host::DeclarationFunding {
        upper_generic_capacity: 0,
        available_funding_ids: BTreeSet::new(),
    };
    let t_quote = p_cast_quote_to_t(quote, &funding);
    let t_discount = np_rules_actions_targets::actions::declaration::AdditionalCastDiscount {
        generic_reduction: discount.generic_reduction,
        colored_reduction: discount.colored_reduction,
    };
    terms
        .checked_price_with_life_reductions(&t_quote, extra_mana, &t_discount, reductions)
        .map(t_price_to_p)
}

pub fn checked_discounted_price_with_extra_mana(
    terms: np_rules_actions_targets::actions::declaration::Terms,
    quote: &np_rules_actions_payment::cast_costs::CastQuote<'_>,
    extra_mana: &[ManaCost],
    discount: &np_rules_actions_payment::host::AdditionalCastDiscount,
) -> Result<np_rules_actions_payment::payment::Price, Error> {
    checked_price_with_life_reductions(terms, quote, extra_mana, discount, [0; 5])
}

pub fn raw_price_with_extra_mana(
    terms: np_rules_actions_targets::actions::declaration::Terms,
    quote: &np_rules_actions_payment::cast_costs::CastQuote<'_>,
    extra_mana: &[ManaCost],
) -> Result<np_rules_actions_payment::payment::Price, Error> {
    let funding = np_rules_actions_targets::host::DeclarationFunding {
        upper_generic_capacity: 0,
        available_funding_ids: BTreeSet::new(),
    };
    let t_quote = p_cast_quote_to_t(quote, &funding);
    terms
        .raw_price_with_extra_mana(&t_quote, extra_mana)
        .map(t_price_to_p)
}

#[inline]
pub fn t_terms_to_p(
    terms: np_rules_actions_targets::actions::declaration::Terms,
) -> np_rules_actions_payment::declaration_shims::Terms {
    np_rules_actions_payment::declaration_shims::Terms {
        announced_x: terms.announced_x,
        kicker_paid: terms.kicker_paid,
        entwine_paid: terms.entwine_paid,
        addon: terms.addon,
    }
}

#[inline]
pub fn p_demand_to_rt(d: np_rules_actions_payment::events::DepartureDemand) -> DepartureDemand {
    DepartureDemand {
        effective: d.effective,
        offering_cost: d.offering_cost,
        damage: d.damage,
        attachments: d.attachments,
        attack_declaration: d.attack_declaration,
        quantities: d.quantities,
        counters: d.counters,
        modified: d.modified,
        attacking: d.attacking,
    }
}

#[inline]
pub fn c_demand_to_rt(d: ch::DepartureDemand) -> DepartureDemand {
    DepartureDemand {
        effective: d.effective,
        offering_cost: d.offering_cost,
        damage: d.damage,
        attachments: d.attachments,
        attack_declaration: d.attack_declaration,
        quantities: d.quantities,
        counters: d.counters,
        modified: d.modified,
        attacking: d.attacking,
    }
}

#[inline]
pub fn rt_draft_to_c(draft: ZoneDraft) -> ch::ZoneDraft {
    ch::ZoneDraft {
        token: 0u64,
        failed_land: None,
        consumed_permission: None,
        payload: Some(Arc::new(draft)),
    }
}

#[inline]
pub fn c_draft_to_rt(draft: ch::ZoneDraft) -> Result<ZoneDraft, Error> {
    let payload = draft.payload.ok_or_else(|| {
        Error::new(ErrorCode::InvalidState, "ZoneDraft opaque payload missing")
    })?;
    payload
        .downcast::<ZoneDraft>()
        .map(|b| (*b).clone())
        .map_err(|_| Error::new(ErrorCode::InvalidState, "ZoneDraft payload type mismatch"))
}

#[inline]
pub fn t_draft_to_rt(draft: th::ZoneDraft) -> Result<ZoneDraft, Error> {
    let payload = draft.payload.ok_or_else(|| {
        Error::new(
            ErrorCode::InvalidState,
            "Targets ZoneDraft opaque payload missing",
        )
    })?;
    payload
        .downcast::<ZoneDraft>()
        .map(|b| (*b).clone())
        .map_err(|_| {
            Error::new(
                ErrorCode::InvalidState,
                "Targets ZoneDraft payload type mismatch",
            )
        })
}

#[inline]
pub fn c_progress_to_rt(progress: ch::ZoneProgress) -> Result<ZoneProgress, Error> {
    match progress {
        ch::ZoneProgress::Complete(draft) => Ok(ZoneProgress::Complete(c_draft_to_rt(draft)?)),
        ch::ZoneProgress::Awaiting(cont) => Ok(ZoneProgress::Awaiting(cont)),
    }
}

#[inline]
pub fn rt_progress_to_c(progress: ZoneProgress) -> ch::ZoneProgress {
    match progress {
        ZoneProgress::Complete(draft) => ch::ZoneProgress::Complete(rt_draft_to_c(draft)),
        ZoneProgress::Awaiting(cont) => ch::ZoneProgress::Awaiting(cont),
    }
}

#[inline]
pub fn p_counter_dir_to_rt(
    d: np_rules_actions_payment::events::CounterDirection,
) -> CounterDirection {
    match d {
        np_rules_actions_payment::events::CounterDirection::Place => CounterDirection::Place,
        np_rules_actions_payment::events::CounterDirection::Remove => CounterDirection::Remove,
        np_rules_actions_payment::events::CounterDirection::PayRemoval => {
            CounterDirection::PayRemoval
        }
    }
}

#[inline]
pub fn c_counter_dir_to_rt(d: ch::CounterDirection) -> CounterDirection {
    match d {
        ch::CounterDirection::Add | ch::CounterDirection::Place => CounterDirection::Place,
        ch::CounterDirection::Remove => CounterDirection::Remove,
    }
}

#[inline]
pub fn p_buyback_to_t<'a>(
    b: np_rules_actions_payment::cast_costs::BuybackPrice<'a>,
) -> np_rules_actions_targets::actions::declaration::BuybackPrice<'a> {
    np_rules_actions_targets::actions::declaration::BuybackPrice {
        mana: b.mana,
        graveyard_resolution: b.graveyard_resolution,
        additional: b.additional,
    }
}

#[inline]
pub fn t_buyback_to_p<'a>(
    b: np_rules_actions_targets::actions::declaration::BuybackPrice<'a>,
) -> np_rules_actions_payment::cast_costs::BuybackPrice<'a> {
    np_rules_actions_payment::cast_costs::BuybackPrice {
        mana: b.mana,
        graveyard_resolution: b.graveyard_resolution,
        additional: b.additional,
    }
}

#[inline]
pub fn p_buyback_to_c<'a>(
    b: np_rules_actions_payment::cast_costs::BuybackPrice<'a>,
) -> ch::BuybackPrice<'a> {
    ch::BuybackPrice {
        mana: b.mana,
        graveyard_resolution: b.graveyard_resolution,
        additional: b.additional,
    }
}

#[inline]
pub fn c_buyback_to_p<'a>(
    b: ch::BuybackPrice<'a>,
) -> np_rules_actions_payment::cast_costs::BuybackPrice<'a> {
    np_rules_actions_payment::cast_costs::BuybackPrice {
        mana: b.mana,
        graveyard_resolution: b.graveyard_resolution,
        additional: b.additional,
    }
}

#[inline]
pub fn p_ward_to_c(
    w: np_rules_actions_payment::resolution_payment::PreparedWard,
) -> ch::PreparedWard {
    ch::PreparedWard {
        source: w.source,
        controller: w.controller,
        card: w.card,
        cost: w.cost,
    }
}

#[inline]
pub fn c_decl_slot_to_t(
    slot: ch::DeclarationSlot,
) -> np_rules_actions_targets::actions::grouped_targets::DeclarationSlot {
    use np_rules_actions_targets::actions::grouped_targets::DeclarationSlot as TD;
    match slot {
        ch::DeclarationSlot::Mode => TD::Mode,
        ch::DeclarationSlot::X => TD::X,
        ch::DeclarationSlot::TargetGroup(g) => TD::TargetGroup(g),
        ch::DeclarationSlot::DamageShare { group, occurrence } => {
            TD::DamageShare { group, occurrence }
        }
        ch::DeclarationSlot::Addon(s) => TD::Addon(s),
        ch::DeclarationSlot::PriceOption => TD::PriceOption,
    }
}

#[inline]
pub fn t_decl_slot_to_c(
    slot: np_rules_actions_targets::actions::grouped_targets::DeclarationSlot,
) -> ch::DeclarationSlot {
    use np_rules_actions_targets::actions::grouped_targets::DeclarationSlot as TD;
    match slot {
        TD::Mode => ch::DeclarationSlot::Mode,
        TD::X => ch::DeclarationSlot::X,
        TD::TargetGroup(g) => ch::DeclarationSlot::TargetGroup(g),
        TD::DamageShare { group, occurrence } => {
            ch::DeclarationSlot::DamageShare { group, occurrence }
        }
        TD::Addon(s) => ch::DeclarationSlot::Addon(s),
        TD::PriceOption => ch::DeclarationSlot::PriceOption,
    }
}

#[inline]
pub fn t_escape_to_c(
    e: np_rules_actions_targets::actions::EscapeSlotOffer,
) -> ch::EscapeSlotOffer {
    match e {
        np_rules_actions_targets::actions::EscapeSlotOffer::NotEscape => {
            ch::EscapeSlotOffer::NotEscape
        }
        np_rules_actions_targets::actions::EscapeSlotOffer::Unpayable => {
            ch::EscapeSlotOffer::Unpayable
        }
        np_rules_actions_targets::actions::EscapeSlotOffer::Slot(s) => ch::EscapeSlotOffer::Slot(s),
    }
}

#[inline]
pub fn rt_stage_from_t(stage: th::ReadStage) -> ReadStage {
    match stage {
        th::ReadStage::StablePublic => ReadStage::StablePublic,
        th::ReadStage::Complete => ReadStage::Complete,
    }
}

#[inline]
pub fn rt_stage_from_p(stage: ph::ReadStage) -> ReadStage {
    match stage {
        ph::ReadStage::StablePublic => ReadStage::StablePublic,
        ph::ReadStage::Complete => ReadStage::Complete,
    }
}

#[inline]
pub fn rt_stage_from_c(stage: ch::ReadStage) -> ReadStage {
    match stage {
        ch::ReadStage::StablePublic => ReadStage::StablePublic,
        ch::ReadStage::Complete => ReadStage::Complete,
    }
}

#[inline]
pub fn p_ward_cost_from_t(
    cost: np_rules_actions_targets::actions::targets::WardCost,
) -> ph::WardCost {
    use np_rules_actions_targets::actions::targets::WardCost as TW;
    match cost {
        TW::Mana(m) => ph::WardCost::Mana(m),
        TW::PayLife(n) => ph::WardCost::PayLife(n),
        TW::CollectEvidence(n) => ph::WardCost::CollectEvidence(n),
        TW::DiscardOrGeneric(n) => ph::WardCost::DiscardOrGeneric(n),
        TW::Discard(n) => ph::WardCost::Discard(n),
        TW::DiscardRandom => ph::WardCost::DiscardRandom,
        TW::SacrificePermanent => ph::WardCost::SacrificePermanent,
        TW::Sacrifice(s) => ph::WardCost::Sacrifice(s),
    }
}

#[inline]
pub fn rt_outcome_to_c<C: ActionsHostCallbacks>(
    cb: &C,
    o: ActionOutcome<C::ProvisionalCast>,
) -> ch::ActionOutcome {
    ch::ActionOutcome {
        stack: o.stack,
        provisional_cast: o.provisional_cast.map(|p| {
            let (id, placement) = cb.scheduler_provisional_ids(&p);
            ch::ProvisionalCast {
                id,
                placement,
                raw: Some(Arc::new(p)),
            }
        }),
        events: o.events,
        paid_cost: o.paid_cost,
        pending_land: o.pending_land,
        note: o.note,
        wards: o.wards.into_iter().map(p_ward_to_c).collect(),
    }
}

#[inline]
pub fn rt_outcome_to_t<P>(o: ActionOutcome<P>) -> np_rules_actions_targets::actions::ActionOutcome {
    np_rules_actions_targets::actions::ActionOutcome {
        stack: o.stack,
        provisional_cast: None,
        events: o.events,
        paid_cost: o.paid_cost,
        note: o.note,
    }
}

// ---------------------------------------------------------------------------
// Shared TargetsAdapter helper — eliminates `thread_local!` global state
// ---------------------------------------------------------------------------

fn colored_life_payable_impl<C: ActionsHostCallbacks>(
    adapter: &ActionsAdapter<C>,
    override_ctx: Option<DeclarationPaymentOverride<'_>>,
    state: &State,
    catalog: &Catalog,
    player: &Player,
    sources: &[np_rules_state_data::actions::colored_life::Authority],
    raw: np_rules_actions_targets::actions::payment::Price,
    reduction: i64,
    minimum_mana_floor: u16,
    other_life: u32,
    kicker_paid: bool,
) -> Result<bool, Error> {
    let dummy_ability = AbilityDefinition {
        id: String::new(),
        kind: AbilityKind::Spell,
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
    let p_quote = np_rules_actions_payment::cast_costs::CastQuote {
        ability: std::borrow::Cow::Owned(dummy_ability),
        price: t_price_to_p(raw),
        before_reduction: t_price_to_p(raw),
        reduction,
        minimum_mana_floor,
        spend_scope: override_ctx.map_or(
            np_rules_actions_payment::resources::SpendScope::Other,
            |ctx| ctx.scope,
        ),
        default_destination: Zone::Graveyard,
        path: ph::CastPath {
            method: CastMethod::Printed,
            authority: ph::OriginAuthority::Ordinary,
            base: ManaCost {
                generic: 0,
                colored: [0; 6],
            },
            alternate_ability: None,
            face: FaceState::Front,
        },
        printed_symbol: None,
        offering: None,
        harmonize: None,
        colored_life_sources: sources.to_vec(),
        static_payments: Vec::new(),
    };
    let owned_funding;
    let (scope, funding): (_, &[_]) = match override_ctx {
        Some(ctx) => (ctx.scope.with_kicked(kicker_paid), ctx.funding),
        None => {
            owned_funding =
                np_rules_actions_payment::funding::discover(adapter, state, catalog, player)?;
            (
                np_rules_actions_payment::resources::SpendScope::Other.with_kicked(kicker_paid),
                owned_funding.as_slice(),
            )
        }
    };
    np_rules_actions_payment::colored_life::payable(
        adapter,
        state,
        catalog,
        player.id,
        &p_quote,
        t_price_to_p(raw),
        other_life,
        |candidate| {
            Ok(np_rules_actions_payment::payment::PaymentWindow::for_player(
                state,
                player,
                catalog,
                scope,
                candidate.spending_demand(scope),
                funding,
                None,
                catalog.schema_version() == 1,
            )?
            .payable())
        },
    )
}

fn spell_payment_slots_impl<C: ActionsHostCallbacks>(
    adapter: &ActionsAdapter<C>,
    override_ctx: Option<DeclarationPaymentOverride<'_>>,
    state: &State,
    player: &Player,
    catalog: &Catalog,
    price: np_rules_actions_targets::actions::payment::Price,
    kicker_paid: bool,
) -> Result<(bool, Vec<ChoiceSlot>), Error> {
    let owned_funding;
    let (scope, funding): (_, &[_]) = match override_ctx {
        Some(ctx) => (ctx.scope.with_kicked(kicker_paid), ctx.funding),
        None => {
            owned_funding =
                np_rules_actions_payment::funding::discover(adapter, state, catalog, player)?;
            (
                np_rules_actions_payment::resources::SpendScope::Other.with_kicked(kicker_paid),
                owned_funding.as_slice(),
            )
        }
    };
    let window = np_rules_actions_payment::payment::PaymentWindow::for_player(
        state,
        player,
        catalog,
        scope,
        t_price_to_p(price).spending_demand(scope),
        funding,
        None,
        catalog.schema_version() == 1,
    )?;
    Ok((window.payable(), window.slots()?))
}

// ---------------------------------------------------------------------------
// 1. ActionsTargetsHost for ActionsAdapter<C> and ScopedTargetsAdapter<'_, C>
// ---------------------------------------------------------------------------

trait TargetsInner<C: ActionsHostCallbacks> {
    fn target_adapter(&self) -> &ActionsAdapter<C>;
    fn target_cb(&self) -> &C { &self.target_adapter().0 }
    fn target_ov(&self) -> Option<DeclarationPaymentOverride<'_>>;
}

impl<C: ActionsHostCallbacks> TargetsInner<C> for ActionsAdapter<C> {
    #[inline]
    fn target_adapter(&self) -> &ActionsAdapter<C> {
        self
    }
    #[inline]
    fn target_ov(&self) -> Option<DeclarationPaymentOverride<'_>> {
        None
    }
}

impl<C: ActionsHostCallbacks> TargetsInner<C> for ScopedTargetsAdapter<'_, C> {
    #[inline]
    fn target_adapter(&self) -> &ActionsAdapter<C> {
        self.cb
    }
    #[inline]
    fn target_ov(&self) -> Option<DeclarationPaymentOverride<'_>> {
        Some(self.override_ctx)
    }
}

macro_rules! impl_actions_targets_host {
    ($ty:ty) => {
        impl<C: ActionsHostCallbacks> th::ActionsTargetsHost for $ty {
            fn current_characteristics(&self, state: &State, catalog: &Catalog, object: ObjectRef) -> Result<Option<CharacteristicFacts>, Error> {
                layers::current_characteristics(<Self as TargetsInner<C>>::target_cb(self).layer_host(), state, catalog, object)
            }

            fn effective_creature(&self, state: &State, catalog: &Catalog, object: ObjectRef) -> Result<Option<th::EffectiveCreature>, Error> {
                Ok(layers::effective_creature(<Self as TargetsInner<C>>::target_cb(self).layer_host(), state, catalog, object)?.map(|c| th::EffectiveCreature {
                    power: c.power,
                    toughness: c.toughness,
                    keywords: c.keywords,
                }))
            }

            fn active_source_abilities(&self, state: &State, catalog: &Catalog, object: ObjectRef) -> Result<Option<th::ActiveAbilities>, Error> {
                let read = CharacteristicRead::new(<Self as TargetsInner<C>>::target_cb(self).layer_host(), state, catalog);
                Ok(layers::active_source_abilities(&read, object)?.map(|active| th::ActiveAbilities {
                    registry_owner: active.registry_owner.id.clone(),
                    programs: active.programs.iter().cloned().collect(),
                }))
            }

            fn active_ward_abilities(&self, state: &State, catalog: &Catalog, object: ObjectRef) -> Result<Vec<GrantedAbility>, Error> {
                let read = CharacteristicRead::new(<Self as TargetsInner<C>>::target_cb(self).layer_host(), state, catalog);
                layers::active_ward_abilities(&read, object)
            }

            fn has_active_activated_tap_ability(&self, state: &State, catalog: &Catalog, object: ObjectRef, facts: &CharacteristicFacts) -> Result<bool, Error> {
                let read = CharacteristicRead::new(<Self as TargetsInner<C>>::target_cb(self).layer_host(), state, catalog);
                layers::has_active_activated_tap_ability(&read, object, facts)
            }

            fn ability_available(&self, state: &State, catalog: &Catalog, source: ObjectRef, ability: &str) -> Result<bool, Error> {
                let read = CharacteristicRead::new(<Self as TargetsInner<C>>::target_cb(self).layer_host(), state, catalog);
                read.ability_available(source, ability)
            }

            fn public_condition_holds(&self, state: &State, catalog: &Catalog, condition: &PublicCondition, ctx: th::MatchContext, subject: Option<ObjectRef>) -> Result<bool, Error> {
                layers::public_condition_holds(<Self as TargetsInner<C>>::target_cb(self).layer_host(), state, catalog, condition, MatchContext { controller: ctx.controller, source: ctx.source }, subject)
            }

            fn read_quantity_wide(&self, state: &State, catalog: &Catalog, quantity: &QueryQuantity, ctx: th::MatchContext, stage: th::ReadStage) -> Result<Option<i64>, Error> {
                layers::read_quantity_wide(<Self as TargetsInner<C>>::target_cb(self).layer_host(), state, catalog, quantity, MatchContext { controller: ctx.controller, source: ctx.source }, rt_stage_from_t(stage))
            }

            fn share_creature_type(&self, left: &CharacteristicFacts, right: &CharacteristicFacts) -> bool {
                layers::share_creature_type(left, right)
            }

            fn matches_predicate(&self, facts: &CharacteristicFacts, predicate: &ObjectPredicate, ctx: th::MatchContext) -> bool {
                layers::matches(facts, predicate, MatchContext { controller: ctx.controller, source: ctx.source })
            }

            fn matches_live_combat_state(&self, state: &State, card: &Card, filter: CombatStateFilter, ctx: th::MatchContext) -> bool {
                layers::predicates::matches_live_combat_state(<Self as TargetsInner<C>>::target_cb(self).layer_host(), state, card, filter, MatchContext { controller: ctx.controller, source: ctx.source })
            }

            fn matches_with_source_power(&self, facts: &CharacteristicFacts, predicate: &ObjectPredicate, ctx: th::MatchContext, source_power: Option<i32>) -> bool {
                layers::predicates::matches_with_source_power(facts, predicate, MatchContext { controller: ctx.controller, source: ctx.source }, source_power)
            }

            fn attachment_flags(&self, state: &State, catalog: &Catalog, card: &Card) -> (bool, bool, bool) {
                layers::predicates::attachment_flags(<Self as TargetsInner<C>>::target_cb(self).layer_host(), state, catalog, card)
            }

            fn has_other_aura(&self, state: &State, catalog: &Catalog, card: &Card, source: Option<ObjectRef>) -> Result<bool, Error> {
                layers::predicates::has_other_aura(<Self as TargetsInner<C>>::target_cb(self).layer_host(), state, catalog, card, source)
            }

            fn target_facts(&self, state: &State, catalog: &Catalog, object: ObjectRef) -> Result<Option<CharacteristicFacts>, Error> {
                let read = CharacteristicRead::new(<Self as TargetsInner<C>>::target_cb(self).layer_host(), state, catalog);
                Ok(read.target_facts(object)?.map(|arc| (*arc).clone()))
            }

            fn hexproof_from_blocks(&self, colors: &[ManaColor], controller: SeatId, actor: SeatId, source_facts: Option<&CharacteristicFacts>) -> Result<bool, Error> {
                let prot = source_facts.map(combat::combat::protection::ProtectionSource::from_facts);
                combat::combat::protection::hexproof_from_blocks(colors, controller, actor, prot)
            }

            fn blocked_by_target_prohibitions(&self, state: &State, catalog: &Catalog, actor: SeatId, source: Option<ObjectRef>, source_stack: Option<StackId>, target_ref: ObjectRef, target_controller: SeatId, target_zone: Zone, target_facts: &CharacteristicFacts) -> Result<bool, Error> {
                let cb = <Self as TargetsInner<C>>::target_cb(self);
                let Ok(target_card) = state.object(target_ref) else { return Ok(false); };
                let source_facts = match source {
                    Some(s) => layers::current_characteristics(cb.layer_host(), state, catalog, s)?,
                    None => None,
                };
                let _ = (target_controller, target_zone);
                cb.blocked_by_target_prohibitions(
                    state, catalog, actor, source, source_stack, target_card, target_facts, source_facts.as_ref(),
                )
            }

            fn counter_subject_is_live(&self, state: &State, object: ObjectRef) -> bool {
                state
                    .object(object)
                    .is_ok_and(|card| state.counter_subject_is_live(card, CounterKind::Time))
            }

            fn zone_proposal_for_object(&self, state: &State, object: ObjectRef, destination: Zone, cause: Option<EventId>) -> Result<ZoneProposal, Error> {
                let _ = cause;
                ZoneProposal::for_object(state, object, destination, None).map_err(Error::from)
            }

            fn prepare_and_consume_play_permission(&self, state: &mut State, actor: SeatId, object: ObjectRef, id: PlayPermissionId) -> Result<ConsumedPlayPermission, Error> {
                let prepared = state.prepare_play_permission(actor, object, id)?;
                state.consume_play_permission(prepared).map_err(Error::from)
            }

            fn validate_life_payment_receipt(&self, receipt: &PaidCostReceipt, cost: Option<&CostSpec>) -> Result<u32, Error> {
                <Self as TargetsInner<C>>::target_cb(self).validate_life_payment_receipt(receipt, cost)
            }

            fn mentor_eligible_target(&self, catalog: &Catalog, state: &State, declaration: EventId, attacker: ObjectRef, target: ObjectRef) -> Result<bool, Error> {
                combat::combat::mentor_eligible_target(<Self as TargetsInner<C>>::target_cb(self).combat_host(), catalog, state, declaration, attacker, target).map_err(Error::from)
            }

            fn departure(&self, state: &State, reference: ObjectRef) -> Option<DepartureReceipt> {
                <Self as TargetsInner<C>>::target_cb(self).events_departure(state, reference).cloned()
            }

            fn event_at<'a>(&self, state: &'a State, id: EventId) -> Option<&'a Event> {
                ev_core::history::event_at(state, id)
            }

            fn event_time(&self, state: &State, id: EventId) -> Option<u64> {
                ev_core::event_time(state, id).map(|t| t.revision)
            }

            fn has_event_time(&self, state: &State) -> bool {
                ev_core::has_event_time(state)
            }

            fn attack_target_limit(&self, state: &State, controller: SeatId, cause: EventId) -> Result<u16, Error> {
                ev_domains::mana_production::attack_target_limit(state, controller, cause)
            }

            fn self_entry_mana_spent(&self, state: &State, entering: ObjectRef, cause: EventId) -> Result<u32, EventError> {
                ev_occ::occurrences::self_entry_mana_spent(state, entering, cause)
            }

            fn life_loss_event_seat(&self, kind: &EventKind) -> Option<SeatId> {
                np_rules_actions_casting::cast_paths::life_loss_event_seat(kind)
            }

            fn can_pay_life_with_catalog(&self, state: &State, catalog: &Catalog, seat: SeatId, amount: u32) -> Result<bool, EventError> {
                ev_domains::life::can_pay_life_with_catalog(state, catalog, <Self as TargetsInner<C>>::target_cb(self).events_domains_host(), seat, amount)
            }

            fn pay_life_with_event(&self, state: &mut State, catalog: &Catalog, seat: SeatId, amount: u32, cause: Option<EventId>, source: Option<ObjectRef>) -> Result<Option<EventId>, EventError> {
                let _ = source;
                ev_domains::life::pay_life_with_event(state, catalog, <Self as TargetsInner<C>>::target_cb(self).events_domains_host(), seat, amount, None, cause)
            }

            fn counter_name(&self, kind: CounterKind) -> &'static str {
                ev_zones::events::counter_name(kind)
            }

            fn commit_counter_payment(&self, state: &mut State, removal: &th::PaidCounterRemoval) -> Result<th::CounterPaymentReceipt, Error> {
                let rt_removal = PaidCounterRemoval {
                    payer: removal.payer,
                    ability: removal.ability.clone(),
                    slot: removal.slot,
                    subject: removal.subject,
                    counter: removal.counter,
                    amount: removal.amount,
                };
                let prepared = ev_domains::counters::prepare_selected_counter_payment(state, &rt_removal, false)?;
                let committed = ev_domains::counters::commit_counters(state, <Self as TargetsInner<C>>::target_cb(self).events_domains_host(), prepared)?;
                let event = committed.first().map(|c| c.event).ok_or_else(|| {
                    Error::new(ErrorCode::InvalidState, "Counter payment emitted no event")
                })?;
                Ok(th::CounterPaymentReceipt { event })
            }

            fn commit_zone_change(&self, state: &mut State, catalog: &Catalog, draft: th::ZoneDraft) -> Result<Vec<ZoneArrival>, Error> {
                let rt_draft = t_draft_to_rt(draft)?;
                ev_zones::events::zone::commit_zone_change(<Self as TargetsInner<C>>::target_cb(self).events_zones_host(), state, catalog, rt_draft).map_err(Error::from)
            }

            fn commit_permitted_zone_change(&self, state: &mut State, catalog: &Catalog, draft: th::ZoneDraft, consumed: ConsumedPlayPermission) -> Result<Vec<ZoneArrival>, Error> {
                let rt_draft = t_draft_to_rt(draft)?;
                ev_zones::events::zone::commit_permitted_zone_change(<Self as TargetsInner<C>>::target_cb(self).events_zones_host(), state, catalog, rt_draft, consumed).map_err(Error::from)
            }

            fn move_zones_for_cost(&self, state: &mut State, catalog: &Catalog, proposals: Vec<(ZoneProposal, DepartureCause, th::DepartureDemand)>) -> Result<Vec<ZoneArrival>, Error> {
                let converted = proposals.into_iter().map(|(p, c, _)| (p, c, DepartureDemand::default())).collect();
                ev_zones::events::zone::move_zones_for_cost(<Self as TargetsInner<C>>::target_cb(self).events_zones_host(), state, catalog, converted).map_err(Error::from)
            }

            fn current_object_attachment(&self, state: &State, attachment: ObjectRef) -> Result<Option<th::AttachmentLink>, Error> {
                Ok(combat::attachments::current_object_attachment(state, attachment)?.map(|l| th::AttachmentLink {
                    attachment: l.source,
                    recipient: l.recipient,
                }))
            }

            fn can_activate_equip_at_instant(&self, state: &State, controller: SeatId, static_permissions: &[th::StaticPermissionSource]) -> bool {
                let mapped: Vec<ch::StaticPermissionSource> = static_permissions.iter().map(|s| ch::StaticPermissionSource {
                    source: s.source,
                    controller: s.controller,
                    permission: np_card_program::permission_spec::static_permissions::StaticActionPermission::ActivateEquipAtInstant,
                }).collect();
                <Self as TargetsInner<C>>::target_cb(self).effects_can_activate_equip_at_instant(state, controller, &mapped)
            }

            fn active_player(&self, state: &State) -> SeatId {
                <Self as TargetsInner<C>>::target_cb(self).scheduler_active_player(state)
            }

            fn announced_x(&self, catalog: &Catalog, state: &State, entry: &StackEntry) -> Option<u32> {
                <Self as TargetsInner<C>>::target_cb(self).scheduler_announced_x(catalog, state, entry)
            }

            fn validate_locked_allocation(&self, targets: &[Target], minimum: usize, maximum: usize, quantity: th::QuantityRule, selected: &[th::AllocatedTarget], completeness: th::ReplyCompleteness) -> Result<th::AllocationProgress, Error> {
                <Self as TargetsInner<C>>::target_cb(self).scheduler_validate_locked_allocation(targets, minimum, maximum, quantity, selected, completeness)
            }

            fn splice_body<'a>(&self, card: &'a CardDefinition) -> Option<&'a AbilityDefinition> {
                np_rules_actions_payment::splice::splice_body(card)
            }

            fn printed_symbol_life_cost(&self, symbol: Option<ManaColor>) -> u32 {
                let payment = symbol.map(|color| PrintedSymbolPayment::Mana { color });
                np_rules_actions_payment::printed_symbol::life_cost(payment)
            }

            fn is_colored_life_slot(&self, slot: &str) -> bool {
                np_rules_actions_payment::colored_life::is_slot(slot)
            }

            fn colored_life_slots(&self, state: &State, catalog: &Catalog, actor: SeatId, sources: &[np_rules_state_data::actions::colored_life::Authority]) -> Result<Vec<ChoiceSlot>, Error> {
                if sources.is_empty() || !ev_domains::life::can_pay_life_with_catalog(state, catalog, <Self as TargetsInner<C>>::target_cb(self).events_domains_host(), actor, 2).map_err(Error::from)? {
                    return Ok(Vec::new());
                }
                Ok(sources.iter().enumerate().map(|(index, authority)| ChoiceSlot {
                    id: format!("colored_life_{index}"),
                    min: 0,
                    max: 1,
                    options: vec![ChoiceValue::CostObject { object: authority.source }],
                }).collect())
            }

            fn colored_life_payable(
                &self,
                state: &State,
                catalog: &Catalog,
                player: &Player,
                sources: &[np_rules_state_data::actions::colored_life::Authority],
                raw: np_rules_actions_targets::actions::payment::Price,
                reduction: i64,
                minimum_mana_floor: u16,
                other_life: u32,
                kicker_paid: bool,
            ) -> Result<bool, Error> {
                colored_life_payable_impl(
                    <Self as TargetsInner<C>>::target_adapter(self),
                    <Self as TargetsInner<C>>::target_ov(self),
                    state, catalog, player, sources, raw, reduction, minimum_mana_floor, other_life, kicker_paid,
                )
            }

            fn colored_life_optimistic_price(
                &self,
                sources: &[np_rules_state_data::actions::colored_life::Authority],
                raw: np_rules_actions_targets::actions::payment::Price,
                reduction: i64,
                minimum_mana_floor: u16,
            ) -> np_rules_actions_targets::actions::payment::Price {
                let mut counts = [0i64; 5];
                for authority in sources {
                    counts[authority.color.index()] = counts[authority.color.index()].saturating_add(1);
                }
                let mut p = t_price_to_p(raw).adjust_colors(counts.map(|c| -c));
                let cur_gen = i64::try_from(p.advice().1).unwrap_or(i64::MAX);
                p = p.reduce_generic(reduction.max(0).min(cur_gen));
                let (colored, generic) = p.advice();
                let total = colored.into_iter().map(i64::from).fold(i64::try_from(generic).unwrap_or(i64::MAX), i64::saturating_add);
                p_price_to_t(p.add_generic(i64::from(minimum_mana_floor).saturating_sub(total).max(0)))
            }

            fn spell_payment_slots(&self, state: &State, player: &Player, catalog: &Catalog, price: np_rules_actions_targets::actions::payment::Price, kicker_paid: bool) -> Result<(bool, Vec<ChoiceSlot>), Error> {
                spell_payment_slots_impl(
                    <Self as TargetsInner<C>>::target_adapter(self),
                    <Self as TargetsInner<C>>::target_ov(self),
                    state, player, catalog, price, kicker_paid,
                )
            }

            fn escape_candidate_is_valid(&self, state: &State, actor: SeatId, source: ObjectRef, candidate: ObjectRef) -> bool {
                np_rules_actions_payment::cast_costs::escape_candidate_is_valid(state, actor, source, candidate)
            }

            fn validate_escape_graveyard_cost(&self, state: &State, actor: SeatId, source: ObjectRef, required: u16, chosen: &[ObjectRef]) -> Result<(), Error> {
                np_rules_actions_payment::cast_costs::validate_escape_graveyard_cost(state, actor, source, required, chosen)
            }

            fn squad_discard_slot(&self, state: &State, catalog: &Catalog, actor: SeatId, source: ObjectRef, slot: CostSlotId) -> Result<ChoiceSlot, Error> {
                let adapter = <Self as TargetsInner<C>>::target_adapter(self);
                let frame = np_rules_actions_payment::layers::CharacteristicRead::new(adapter, state, catalog);
                np_rules_actions_payment::object_payment::squad_discard_slot(&frame, actor, source, slot)
            }

            fn hybrid_colors_for_cost(&self, cost: Option<&CostSpec>) -> Option<Vec<ManaColor>> {
                np_rules_actions_casting::prepared_cast::hybrid_colors(cost).map(|s| s.to_vec())
            }

            fn has_sacrifice_or_mana_alternative(&self, cost: &CostSpec) -> bool {
                np_rules_actions_payment::object_payment::sacrifice_or_mana(cost).is_some()
            }

            fn is_sibling_quote_slot(&self, slot: &str) -> bool {
                slot == np_rules_actions_casting::activation::OUTPUT_SLOT
                    || slot == np_rules_actions_casting::activation::WATERBEND_SLOT
                    || np_rules_actions_casting::activation::is_storage_slot(slot)
                    || np_rules_actions_casting::activation::is_crew_slot(slot)
                    || np_rules_actions_casting::activation::is_saddle_slot(slot)
            }

            fn is_sibling_declaration_slot(&self, slot: &str) -> bool {
                np_rules_actions_casting::activation::is_crew_slot(slot)
                    || np_rules_actions_casting::activation::is_saddle_slot(slot)
            }

            fn is_sibling_modifier_slot(&self, slot: &str) -> bool {
                np_rules_actions_payment::object_payment::is_modifier_slot(slot)
            }

            fn is_sibling_object_payment_slot(&self, slot: &str) -> bool {
                np_rules_actions_payment::object_payment::is_slot(slot)
            }

            fn is_storage_slot(&self, slot: &str) -> bool {
                np_rules_actions_casting::activation::is_storage_slot(slot)
            }

            fn is_waterbend_slot(&self, slot: &str) -> bool {
                slot == np_rules_actions_casting::activation::WATERBEND_SLOT
            }

            fn priority_offers(&self, state: &State, catalog: &Catalog, actor: &SeatId, context: np_rules_actions_targets::actions::PriorityContext) -> Result<Vec<Offer>, Error> {
                let adapter = <Self as TargetsInner<C>>::target_adapter(self);
                actions::priority_offers(adapter, state, catalog, actor, t_prio_to_rt(context))
            }

            fn play_land(&self, state: &mut State, catalog: &Catalog, actor: SeatId, context: np_rules_actions_targets::actions::PriorityContext, source: ObjectRef) -> Result<np_rules_actions_targets::actions::ActionOutcome, Error> {
                let adapter = <Self as TargetsInner<C>>::target_adapter(self);
                actions::play_land(adapter, state, catalog, actor, t_prio_to_rt(context), source).map(rt_outcome_to_t)
            }

            fn cast(&self, state: &mut State, catalog: &Catalog, actor: SeatId, context: np_rules_actions_targets::actions::PriorityContext, source: ObjectRef, ability: &AbilityId, offer: &Offer, selection: &Selection) -> Result<np_rules_actions_targets::actions::ActionOutcome, Error> {
                let adapter = <Self as TargetsInner<C>>::target_adapter(self);
                actions::cast(adapter, state, catalog, actor, t_prio_to_rt(context), source, ability, offer, selection, None).map(rt_outcome_to_t)
            }

            fn apply_sibling_priority_offer(&self, state: &mut State, catalog: &Catalog, actor: &SeatId, context: np_rules_actions_targets::actions::PriorityContext, offer: &Offer, selection: &Selection) -> Result<np_rules_actions_targets::actions::ActionOutcome, Error> {
                let adapter = <Self as TargetsInner<C>>::target_adapter(self);
                actions::apply_priority_offer(adapter, state, catalog, actor, t_prio_to_rt(context), offer, selection).map(rt_outcome_to_t)
            }

            fn quote_payment_for_window(&self, state: &State, catalog: &Catalog, actor: &SeatId, context: np_rules_actions_targets::actions::PriorityContext, offer: &Offer, prefix: &Selection) -> Result<np_rules_actions_targets::actions::payment::PaymentQuote, Error> {
                let adapter = <Self as TargetsInner<C>>::target_adapter(self);
                actions::quote_payment_for_window(adapter, state, catalog, actor, t_prio_to_rt(context), offer, prefix, None).map(p_quote_to_t)
            }

            fn offer_advice(&self, state: &State, catalog: &Catalog, actor: SeatId, context: np_rules_actions_targets::actions::PriorityContext, offer: &Offer) -> Result<Option<np_rules_actions_targets::actions::ActionAdvice>, Error> {
                let adapter = <Self as TargetsInner<C>>::target_adapter(self);
                actions::offer_advice(adapter, state, catalog, actor, t_prio_to_rt(context), offer)
            }
        }
    };
}

impl_actions_targets_host!(ActionsAdapter<C>);
impl_actions_targets_host!(ScopedTargetsAdapter<'_, C>);

// ---------------------------------------------------------------------------
// 2. ActionsPaymentHost for ActionsAdapter<C>
// ---------------------------------------------------------------------------

impl<C: ActionsHostCallbacks> ph::ActionsPaymentHost for ActionsAdapter<C> {
    fn current_characteristics(&self, state: &State, catalog: &Catalog, object: ObjectRef) -> Result<Option<CharacteristicFacts>, Error> {
        layers::current_characteristics(self.0.layer_host(), state, catalog, object)
    }

    fn prospective_disguise_facts(&self, state: &State, catalog: &Catalog, subject: ph::CastingSubject) -> Result<CharacteristicFacts, Error> {
        layers::prospective_disguise_facts(self.0.layer_host(), state, catalog, layers::CastingSubject {
            source: subject.source, actor: subject.actor, origin: subject.origin,
        })
    }

    fn casting_characteristics_for_method(&self, state: &State, catalog: &Catalog, subject: ph::CastingSubject, face: FaceState, bestow: bool) -> Result<CharacteristicFacts, Error> {
        layers::casting_characteristics_for_method(self.0.layer_host(), state, catalog, layers::CastingSubject {
            source: subject.source, actor: subject.actor, origin: subject.origin,
        }, face, bestow)
    }

    fn active_source_abilities(&self, state: &State, catalog: &Catalog, source: ObjectRef) -> Result<Option<ph::ActiveAbilities>, Error> {
        let read = CharacteristicRead::new(self.0.layer_host(), state, catalog);
        Ok(layers::active_source_abilities(&read, source)?.map(|active| ph::ActiveAbilities {
            registry_owner: active.registry_owner.id.clone(),
            programs: active.programs.iter().cloned().collect(),
        }))
    }

    fn component_ability_active(&self, state: &State, _catalog: &Catalog, card: &Card, owner: &CardDefinition, ability_id: &str) -> bool {
        layers::component_ability_active(self.0.layer_host(), state, card, owner, ability_id)
    }

    fn current_fixed_mana_cost(&self, state: &State, catalog: &Catalog, card: &Card) -> Result<Option<ManaCost>, Error> {
        layers::current_fixed_mana_cost(self.0.layer_host(), state, catalog, card)
    }

    fn matches_with_state(&self, state: &State, catalog: &Catalog, card: &Card, facts: &CharacteristicFacts, query: &ObjectPredicate, context: ph::MatchContext) -> bool {
        layers::predicates::matches_with_state(self.0.layer_host(), state, catalog, card, facts, query, MatchContext { controller: context.controller, source: context.source })
    }

    fn matches_facts(&self, facts: &CharacteristicFacts, query: &ObjectPredicate, context: ph::MatchContext) -> bool {
        layers::matches(facts, query, MatchContext { controller: context.controller, source: context.source })
    }

    fn ability_available(&self, state: &State, catalog: &Catalog, source: ObjectRef, ability_id: &str) -> Result<bool, Error> {
        CharacteristicRead::new(self.0.layer_host(), state, catalog).ability_available(source, ability_id)
    }

    fn offered_cast_route(&self, offer: &Offer) -> Option<ph::OfferedCastRoute> {
        np_rules_actions_casting::cast_paths::offered_cast_route(offer).map(c_route_to_p)
    }

    fn current_turn_events(&self, state: &State) -> Result<Vec<Event>, Error> {
        self.0.scheduler_current_turn_events(state)
    }

    fn mana_value_of(&self, state: &State, catalog: &Catalog, object: ObjectRef) -> Result<Option<u32>, Error> {
        Ok(layers::current_characteristics(self.0.layer_host(), state, catalog, object)?.and_then(|f| f.mana_value))
    }

    fn public_condition_holds(&self, state: &State, catalog: &Catalog, condition: &PublicCondition, context: ph::MatchContext, recipient: Option<ObjectRef>) -> Result<bool, Error> {
        layers::public_condition_holds(self.0.layer_host(), state, catalog, condition, MatchContext { controller: context.controller, source: context.source }, recipient)
    }

    fn public_effect_condition_holds(&self, state: &State, catalog: &Catalog, condition: &PublicCondition, context: ph::MatchContext, recipient: Option<ObjectRef>) -> Result<bool, Error> {
        layers::public_condition_holds(self.0.layer_host(), state, catalog, condition, MatchContext { controller: context.controller, source: context.source }, recipient)
    }

    fn read_quantity_wide(&self, state: &State, catalog: &Catalog, quantity: &QueryQuantity, context: ph::MatchContext, stage: ph::ReadStage) -> Result<Option<i64>, Error> {
        layers::read_quantity_wide(self.0.layer_host(), state, catalog, quantity, MatchContext { controller: context.controller, source: context.source }, rt_stage_from_p(stage))
    }

    fn turn_events_count(&self, state: &State, catalog: &Catalog) -> usize {
        let _ = catalog;
        np_rules_actions_casting::cast_paths::current_turn_events(state).count()
    }

    fn can_pay_life_with_catalog(&self, state: &State, catalog: &Catalog, seat: SeatId, amount: u32) -> Result<bool, EventError> {
        ev_domains::life::can_pay_life_with_catalog(state, catalog, self.0.events_domains_host(), seat, amount)
    }

    fn pay_life_with_event(&self, state: &mut State, catalog: &Catalog, seat: SeatId, amount: u32, source: Option<np_rules_state_data::events::DamageSource>, cause: Option<EventId>) -> Result<Option<EventId>, EventError> {
        ev_domains::life::pay_life_with_event(state, catalog, self.0.events_domains_host(), seat, amount, source, cause)
    }

    fn pay_activation_life(&self, state: &mut State, catalog: &Catalog, payer: SeatId, source: ObjectRef, ability: &str, amount: u32) -> Result<EventId, EventError> {
        ev_domains::life::pay_activation_life(state, catalog, self.0.events_domains_host(), payer, source, ability, amount)
    }

    fn pay_selected_tap(&self, state: &mut State, catalog: &Catalog, object: ObjectRef, payer: SeatId, ability: &str, slot: CostSlotId, occurrence: u16) -> Result<EventId, EventError> {
        ev_domains::tap::pay_selected_tap(state, catalog, self.0.events_domains_host(), object, payer, ability, slot, occurrence)
    }

    fn validate_selected_tap_payment(&self, state: &State, event: EventId, object: ObjectRef, payer: SeatId, ability: &str, slot: CostSlotId, occurrence: u16) -> Result<(), EventError> {
        ev_domains::tap::validate_selected_tap_payment(state, event, object, payer, ability, slot, occurrence)
    }

    fn move_zones_for_cost(&self, state: &mut State, catalog: &Catalog, costs: Vec<(ZoneProposal, DepartureCause, np_rules_actions_payment::events::DepartureDemand)>) -> Result<Vec<ZoneArrival>, EventError> {
        let converted = costs.into_iter().map(|(p, c, d)| (p, c, p_demand_to_rt(d))).collect();
        ev_zones::events::zone::move_zones_for_cost(self.0.events_zones_host(), state, catalog, converted)
    }

    fn emit_caused(&self, state: &mut State, cause: EventId, kind: EventKind) -> Result<EventId, EventError> {
        ev_core::emit_caused(state, cause, kind)
    }

    fn publish_effect_discard(&self, state: &mut State, catalog: &Catalog, actor: SeatId, owner: SeatId, arrivals: &[ZoneArrival], cause: Option<EventId>) -> Result<Option<EventId>, EventError> {
        self.0.events_publish_effect_discard(state, catalog, actor, owner, arrivals, cause)
    }

    fn publish_hand_disclosure(&self, state: &mut State, cause: Option<EventId>, kind: EventKind) -> Result<EventId, EventError> {
        self.0.events_publish_hand_disclosure(state, cause, kind)
    }

    fn revealed_payment_commit(&self, state: &mut State, catalog: &Catalog, owner: SeatId, source: ObjectRef, ability: &str, slot: CostSlotId, object: ObjectRef, require_colorless: bool) -> Result<EventId, Error> {
        ev_core::revealed_payment::commit(self.0.events_core_host(), state, catalog, owner, source, ability, slot, object, require_colorless)
    }

    fn paid_selected_departure<'a>(&self, state: &'a State, reference: ObjectRef, event: EventId, payer: SeatId, ability: &str, slot: CostSlotId, occurrence: u16, kind: PaidDepartureKind) -> Result<&'a DepartureReceipt, EventError> {
        self.0.events_paid_selected_departure(state, reference, event, payer, ability, slot, occurrence, kind)
    }

    fn prepare_resolved_counters_with_actor(&self, state: &State, legs: Vec<np_rules_actions_payment::events::ResolvedCounterLeg>, actor: Option<SeatId>) -> Result<ph::PreparedCountersOpaque, EventError> {
        let rt_legs = legs.into_iter().map(|l| ResolvedCounterLeg {
            object: l.object, counter: l.counter, direction: p_counter_dir_to_rt(l.direction), amount: l.amount, cause: l.cause,
        }).collect();
        let prepared = ev_domains::counters::prepare_resolved_counters_with_actor(state, rt_legs, actor)?;
        Ok(ph::PreparedCountersOpaque { payload: Vec::new(), handle: Some(Arc::new(prepared)) })
    }

    fn prepare_selected_counter_payment(&self, state: &State, paid: &np_rules_actions_payment::events::PaidCounterRemoval, include_suspended_exile: bool) -> Result<ph::PreparedCountersOpaque, EventError> {
        let rt_paid = PaidCounterRemoval {
            payer: paid.payer, ability: paid.ability.clone(), slot: paid.slot, subject: paid.subject, counter: paid.counter, amount: paid.amount,
        };
        let prepared = ev_domains::counters::prepare_selected_counter_payment(state, &rt_paid, include_suspended_exile)?;
        Ok(ph::PreparedCountersOpaque { payload: Vec::new(), handle: Some(Arc::new(prepared)) })
    }

    fn commit_counters_with_catalog(&self, state: &mut State, catalog: &Catalog, prepared: ph::PreparedCountersOpaque) -> Result<Vec<ph::CounterReceiptOpaque>, EventError> {
        let handle = prepared.handle.ok_or(EventError::Invalid("PreparedCountersOpaque handle missing"))?;
        let arc = handle
            .downcast::<PreparedCounters>()
            .map_err(|_| EventError::Invalid("PreparedCounters handle type mismatch"))?;
        let rt_prepared = Arc::try_unwrap(arc)
            .map_err(|_| EventError::Invalid("PreparedCounters handle still shared"))?;
        let committed = ev_domains::counters::commit_counters_with_catalog(state, catalog, self.0.events_domains_host(), rt_prepared)?;
        Ok(committed.into_iter().map(|c| ph::CounterReceiptOpaque { event: c.event }).collect())
    }

    fn damage_source_for_resolution(&self, state: &State, catalog: &Catalog, reference: ObjectRef, sealed: Option<np_rules_state_data::events::DamageSource>) -> Result<Option<np_rules_state_data::events::DamageSource>, EventError> {
        ev_occ::occurrences::damage_source_for_resolution(self.0.events_occurrences_host(), state, catalog, reference, sealed)
    }

    fn mana_modes(&self, state: &State, catalog: &Catalog, actor: SeatId, source: ObjectRef, output: &ManaOutput) -> Result<Vec<(ManaModeId, ManaBundle)>, Error> {
        ev_domains::mana_production::mana_modes(state, catalog, self.0.events_domains_host(), actor, source, output)
    }

    fn quote_mana_lots(&self, state: &State, catalog: &Catalog, proposal: &np_rules_actions_payment::events::ManaProductionProposal) -> Result<Vec<np_rules_actions_payment::events::ManaLotSpec>, EventError> {
        let rt_prop = ManaProductionProposal {
            actor: proposal.actor,
            source: proposal.source,
            ability: proposal.ability.clone(),
            paid_tap: proposal.paid_tap,
            replaced_bundle: proposal.replaced_bundle,
            input_spent: proposal.input_spent,
            restriction: proposal.restriction.clone(),
        };
        Ok(ev_domains::mana_production::prepare_mana_production(state, catalog, self.0.events_domains_host(), &rt_prop, &BTreeSet::new())?.lots().iter().cloned().map(rt_lot_to_p).collect())
    }

    fn random_below(&self, state: &mut State, stream: Option<&str>, upper: u64) -> Result<u64, Error> {
        state.random_below(stream, upper).map_err(Error::from)
    }

    fn opponent_colorless_land_count(&self, state: &State, catalog: &Catalog, actor: SeatId) -> Result<u32, Error> {
        ev_domains::mana_potential::opponent_colorless_land_count(state, catalog, self.0.events_domains_host(), actor)
    }

    fn cast_has_printed_x(&self, catalog: &Catalog, ability: &str) -> bool {
        ev_occ::occurrences::cast_has_printed_x(catalog, ability)
    }

    fn is_paid_sacrifice_mana_output(&self, output: &ManaOutput) -> bool {
        ev_domains::scalar_mana::is_paid_sacrifice_mana_output(output)
    }

    fn beginning_combat_receipt(&self, state: &State) -> Option<EventId> {
        combat::combat::beginning_combat_receipt(state)
    }

    fn declaration_id(&self, state: &State) -> Option<EventId> {
        combat::combat::declaration_id(state)
    }

    fn ninjutsu_return_candidates(&self, catalog: &Catalog, state: &State, actor: SeatId) -> Result<Vec<ph::NinjutsuReturnCandidate>, Error> {
        Ok(combat::combat::ninjutsu_return_candidates(self.0.combat_host(), catalog, state, actor)?.into_iter().map(|c| ph::NinjutsuReturnCandidate {
            attacker: c.attacker, payer: c.payer, combat: c.combat, recipient: c.recipient,
        }).collect())
    }

    fn commit_attacking_entry(&self, state: &mut State, catalog: &Catalog, entering: ph::EnteringAttack) -> Result<Option<EventId>, Error> {
        let aim = match entering.aim {
            ph::EntryAim::Chosen(r) => combat::combat::EntryAim::Chosen(r),
            ph::EntryAim::FromPaidAttacker(p) => combat::combat::EntryAim::FromPaidAttacker(combat::combat::PaidUnblockedDeparture {
                attacker: p.attacker, combat: p.combat, aim: p.aim, cause: p.cause,
            }),
        };
        combat::combat::commit_attacking_entry(self.0.combat_host(), state, catalog, combat::combat::EnteringAttack {
            controller: entering.controller, arrival: entering.arrival, arrival_event: entering.arrival_event, combat: entering.combat, aim,
        })
    }

    fn apply_room_unlock_cost_modifiers(&self, state: &State, catalog: &Catalog, actor: SeatId, source: ObjectRef, base: ManaCost) -> Result<ManaCost, Error> {
        np_rules_actions_casting::activation::apply_room_unlock_cost_modifiers(self, state, catalog, actor, source, base)
    }

    fn unlock_room_door(&self, state: &mut State, object: ObjectRef, actor: SeatId, door: RoomDoor) -> Result<RoomDoorTransition, Error> {
        state.unlock_room_door(object, actor, door).map_err(Error::from)
    }

    fn publish_room_unlocked(&self, state: &mut State, catalog: &Catalog, cause: Option<EventId>, source: ObjectRef, door: RoomDoor, became_fully_unlocked: bool) -> Result<(), Error> {
        ev_occ::occurrences::publish_room_unlocked(self.0.events_occurrences_host(), state, catalog, cause, source, door, became_fully_unlocked).map_err(Error::from)
    }

    fn move_zone_for_cost(&self, state: &mut State, catalog: &Catalog, proposal: ZoneProposal, cause: DepartureCause, demand: np_rules_actions_payment::events::DepartureDemand) -> Result<ZoneArrival, Error> {
        let rt_demand = p_demand_to_rt(demand);
        ev_zones::events::zone::move_zone_for_cost(self.0.events_zones_host(), state, catalog, proposal, cause, rt_demand).map_err(Error::from)
    }

    fn prepare_zone_with_options(&self, state: &State, catalog: &Catalog, proposals: Vec<ZoneProposal>, options: ZoneOptions) -> Result<ph::ZoneProgress, Error> {
        match ev_zones::events::zone::prepare_zone_with_options(self.0.events_zones_host(), state, catalog, proposals, options)? {
            ZoneProgress::Complete(draft) => Ok(ph::ZoneProgress::Complete(ph::ZoneDraft {
                token: 0,
                payload: Some(Arc::new(draft)),
            })),
            ZoneProgress::Awaiting(cont) => Ok(ph::ZoneProgress::Awaiting(cont)),
        }
    }

    fn commit_zone_change_with_demands(&self, state: &mut State, catalog: &Catalog, draft: ph::ZoneDraft, demands: BTreeMap<ObjectRef, np_rules_actions_payment::events::DepartureDemand>) -> Result<Vec<ZoneArrival>, Error> {
        let payload = draft.payload.ok_or_else(|| {
            Error::new(ErrorCode::InvalidState, "Payment ZoneDraft opaque payload missing")
        })?;
        let rt_draft = payload.downcast::<ZoneDraft>().map(|b| (*b).clone())
            .map_err(|_| Error::new(ErrorCode::InvalidState, "Payment ZoneDraft payload type mismatch"))?;
        let rt_demands = demands.into_iter().map(|(k, v)| (k, p_demand_to_rt(v))).collect();
        ev_zones::events::zone::commit_zone_change_with_demands(self.0.events_zones_host(), state, catalog, rt_draft, rt_demands).map_err(Error::from)
    }

    fn effect_cause(&self, entry: &StackEntry) -> Option<EventId> {
        self.0.effects_cause(entry)
    }

    fn payment_modifiers(&self, state: &State, actor: SeatId, authored: Option<&CostSpec>) -> Vec<CostPaymentModifier> {
        self.0.effects_payment_modifiers(state, actor, authored)
    }

    fn active_static_payment_grants(&self, state: &State, catalog: &Catalog, actor: SeatId, card: &Card, face: FaceState, method: CastMethod) -> Result<Vec<StaticCastPaymentSource>, Error> {
        self.0.effects_active_static_payment_grants(state, catalog, actor, card, face, method)
    }

    fn controller_at_payment(&self, state: &State, at: EventId, source: ObjectRef) -> Option<SeatId> {
        self.0.effects_controller_at_payment(state, at, source)
    }

    fn eligible_restricted_mana(&self, state: &State, seat: SeatId, permits: &dyn Fn(&ManaSpendRestriction) -> bool) -> Result<(ManaPool, ManaPool), Error> {
        state.eligible_restricted_mana(self.0.state_host(), seat, permits).map_err(Error::from)
    }

    fn snow_pool(&self, state: &State, seat: SeatId, allow_creature_only: bool) -> Result<ManaPool, Error> {
        state.snow_pool(self.0.state_host(), seat, allow_creature_only).map_err(Error::from)
    }

    fn next_spell_cost_reduction(&self, state: &State, actor: SeatId, facts: &CharacteristicFacts, face_down: bool) -> i64 {
        state.next_spell_cost_reduction(self.0.state_host(), actor, facts, face_down)
    }

    fn activation_available_in(&self, state: &State, catalog: &Catalog, player: &Player, card: &Card, spec: &ActivationSpec, ability: &AbilityId, context: Option<ph::PriorityContext>) -> Result<bool, Error> {
        np_rules_actions_casting::activation::available(self, state, catalog, player, card, spec, ability, context.map(|c| ch::PriorityContext { is_active_player: c.is_active_player, in_main_phase: c.in_main_phase, stack_is_empty: c.stack_is_empty }))
    }

    fn activation_commit_payment(&self, state: &mut State, catalog: &Catalog, actor: SeatId, plan: np_rules_actions_payment::payment::PaymentPlan) -> Result<ManaBundle, Error> {
        np_rules_actions_casting::activation::commit_payment(self, state, catalog, actor, p_plan_to_c(plan))
    }

    fn synthesized_intrinsic_mana_abilities(&self, state: &State, catalog: &Catalog, card: &Card) -> Result<Vec<AbilityDefinition>, Error> {
        let frame = ch::CharacteristicRead::with_host(state, catalog, self);
        np_rules_actions_casting::activation::synthesized_intrinsic_mana_abilities(self, &frame, card)
    }

    fn synthesized_intrinsic_mana_ability(&self, state: &State, catalog: &Catalog, card: &Card, ability_id: &str) -> Result<Option<AbilityDefinition>, Error> {
        let frame = ch::CharacteristicRead::with_host(state, catalog, self);
        np_rules_actions_casting::activation::synthesized_intrinsic_mana_ability(self, &frame, card, ability_id)
    }

    fn cast_paths_for_window(&self, state: &State, catalog: &Catalog, player: &Player, context: ph::PriorityContext, card: &Card, definition: &CardDefinition, resolving: Option<ChildMana>) -> Result<Vec<ph::CastPath>, Error> {
        let c_ctx = ch::PriorityContext { is_active_player: context.is_active_player, in_main_phase: context.in_main_phase, stack_is_empty: context.stack_is_empty };
        Ok(np_rules_actions_casting::cast_paths::paths_for_window(self, state, catalog, player, c_ctx, card, definition, resolving)?.into_iter().map(c_path_to_p).collect())
    }

    fn cast_source_paths(&self, state: &State, catalog: &Catalog, player: &Player, context: ph::PriorityContext, card: &Card, definition: &CardDefinition) -> Result<Vec<ph::CastPath>, Error> {
        let c_ctx = ch::PriorityContext { is_active_player: context.is_active_player, in_main_phase: context.in_main_phase, stack_is_empty: context.stack_is_empty };
        Ok(np_rules_actions_casting::cast_paths::source_paths(self, state, catalog, player, c_ctx, card, definition)?.into_iter().map(c_path_to_p).collect())
    }

    fn commander_flashback_reduction(&self, state: &State, catalog: &Catalog, actor: SeatId) -> Result<u32, Error> {
        np_rules_actions_casting::commander_flashback::reduction(self, state, catalog, actor)
    }

    fn disguise_spell_program(&self) -> AbilityDefinition {
        np_rules_actions_casting::disguise::spell_program().clone()
    }

    fn harmonize_choices(&self, state: &State, catalog: &Catalog, actor: SeatId, source: ObjectRef, ability: &AbilityDefinition) -> Result<Vec<ph::HarmonizeChoice>, Error> {
        Ok(np_rules_actions_casting::harmonize::choices(self, state, catalog, actor, source, ability)?.into_iter().map(|c| ph::HarmonizeChoice { subject: c.subject, power: c.power }).collect())
    }

    fn harmonize_matches_offer(&self, offer: &Offer, choice: Option<ph::HarmonizeChoice>) -> bool {
        np_rules_actions_casting::harmonize::matches_offer(offer, choice.map(|c| np_rules_actions_casting::harmonize::Choice { subject: c.subject, power: c.power }))
    }

    fn harmonize_priced_spell(&self, definition: &CardDefinition, ability: &AbilityDefinition, tap: bool) -> Result<AbilityDefinition, Error> {
        np_rules_actions_casting::harmonize::priced_spell(definition, ability, tap).map(std::borrow::Cow::into_owned)
    }

    fn prepared_cast_matches_offer(&self, offer: &Offer, color: Option<ManaColor>) -> bool {
        np_rules_actions_casting::prepared_cast::matches_offer(offer, color)
    }

    fn sneak_in_window(&self, state: &State, actor: SeatId) -> bool {
        np_rules_actions_casting::sneak::in_window(self, state, actor)
    }

    fn bound_ability_body(&self, ability: &AbilityDefinition, paid: Option<&PaidCostReceipt>) -> Result<ph::OwnedBoundAbilityBody, Error> {
        let body = np_rules_actions_targets::actions::modal_targets::bound_ability_body(ability, paid)?;
        Ok(ph::OwnedBoundAbilityBody {
            targets: body.targets.to_vec(),
            target_groups: body.target_groups.to_vec(),
            instructions: body.instructions.to_vec(),
            mode: body.mode,
        })
    }

    fn bound_mode_parts_for_entry(&self, ability: &AbilityDefinition, entry: &StackEntry) -> Result<Vec<ph::OwnedBoundAbilityBody>, Error> {
        Ok(np_rules_actions_targets::actions::modal_targets::bound_mode_parts_for_entry(ability, entry)?.into_iter().map(|body| ph::OwnedBoundAbilityBody {
            targets: body.targets.to_vec(),
            target_groups: body.target_groups.to_vec(),
            instructions: body.instructions.to_vec(),
            mode: body.mode,
        }).collect())
    }

    fn collect_ward_trigger_candidates(&self, state: &State, catalog: &Catalog, actor: SeatId, targets: &[Target]) -> Result<Vec<ph::WardTriggerCandidate>, Error> {
        Ok(np_rules_actions_targets::actions::targets::collect_ward_trigger_candidates(self, state, catalog, actor, targets)?.into_iter().map(|c| ph::WardTriggerCandidate {
            permanent: c.permanent,
            controller: c.controller,
            cost: p_ward_cost_from_t(c.cost),
        }).collect())
    }

    fn legal_target_candidates(&self, state: &State, catalog: &Catalog, context: ph::TargetContext, requirement: &TargetRequirement) -> Result<Vec<Target>, Error> {
        np_rules_actions_targets::actions::targets::legal_target_candidates(self, state, catalog, np_rules_actions_targets::actions::targets::TargetContext { actor: context.actor, source: context.source, source_stack: context.source_stack }, requirement)
    }

    fn stack_item_targets_match(&self, state: &State, catalog: &Catalog, context: ph::TargetContext, entry: &StackEntry, filter: StackItemFilter) -> Result<bool, Error> {
        let frame = th::CharacteristicRead::new(state, catalog, self);
        np_rules_actions_targets::actions::targets::stack_item_targets_match(&frame, np_rules_actions_targets::actions::targets::TargetContext { actor: context.actor, source: context.source, source_stack: context.source_stack }, entry, filter)
    }

    fn target_is_legal(&self, state: &State, catalog: &Catalog, context: ph::TargetContext, requirement: &TargetRequirement, target: &Target) -> Result<bool, Error> {
        np_rules_actions_targets::actions::targets::target_is_legal(self, state, catalog, np_rules_actions_targets::actions::targets::TargetContext { actor: context.actor, source: context.source, source_stack: context.source_stack }, requirement, target)
    }

    fn matches_damage_history_before(&self, state: &State, target: ObjectRef, actor: SeatId, filter: &DamageHistoryFilter, before: Option<EventId>) -> bool {
        np_rules_actions_targets::actions::targets::matches_damage_history_before(state, target, actor, *filter, before)
    }
}

// ---------------------------------------------------------------------------
// 3. ActionsCastingHost for ActionsAdapter<C>
// ---------------------------------------------------------------------------

impl<C: ActionsHostCallbacks> ch::ActionsCastingHost for ActionsAdapter<C> {
    fn current_characteristics(&self, state: &State, catalog: &Catalog, object: ObjectRef) -> Result<Option<CharacteristicFacts>, Error> {
        layers::current_characteristics(self.0.layer_host(), state, catalog, object)
    }

    fn casting_characteristics_for_bestow(&self, state: &State, catalog: &Catalog, subject: ch::CastingSubject) -> Result<CharacteristicFacts, Error> {
        layers::casting_characteristics_for_method(self.0.layer_host(), state, catalog, layers::CastingSubject {
            source: subject.source, actor: subject.actor, origin: subject.origin,
        }, FaceState::Front, true)
    }

    fn active_source_abilities(&self, state: &State, catalog: &Catalog, object: ObjectRef) -> Result<Option<ch::ActiveAbilities>, Error> {
        let read = CharacteristicRead::new(self.0.layer_host(), state, catalog);
        Ok(layers::active_source_abilities(&read, object)?.map(|active| ch::ActiveAbilities {
            registry_owner: active.registry_owner.id.clone(),
            programs: active.programs.iter().cloned().collect(),
        }))
    }

    fn effective_creature(&self, state: &State, catalog: &Catalog, object: ObjectRef) -> Result<Option<ch::EffectiveCreature>, Error> {
        Ok(layers::effective_creature(self.0.layer_host(), state, catalog, object)?.map(|c| ch::EffectiveCreature {
            power: c.power, toughness: c.toughness, keywords: c.keywords,
        }))
    }

    fn public_condition_holds(&self, state: &State, catalog: &Catalog, condition: &PublicCondition, ctx: ch::MatchContext, subject: Option<ObjectRef>) -> Result<bool, Error> {
        layers::public_condition_holds(self.0.layer_host(), state, catalog, condition, MatchContext { controller: ctx.controller, source: ctx.source }, subject)
    }

    fn component_ability_active(&self, state: &State, catalog: &Catalog, object: ObjectRef, ability_id: &str) -> Result<bool, Error> {
        let card = state.object(object)?;
        let read = CharacteristicRead::new(self.0.layer_host(), state, catalog);
        let Some(active) = layers::active_source_abilities(&read, object)? else {
            return Ok(false);
        };
        Ok(layers::component_ability_active(self.0.layer_host(), state, card, active.registry_owner, ability_id))
    }

    fn event_time(&self, state: &State, id: EventId) -> Option<ch::EventTimeStamp> {
        ev_core::event_time(state, id).map(|t| ch::EventTimeStamp {
            revision: t.revision,
            turn_sequence: t.turn_sequence,
            active_player: t.active_player,
            phase: match t.phase {
                ev_core::EventTimePhase::Setup => ch::EventTimePhase::Setup,
                ev_core::EventTimePhase::Beginning => ch::EventTimePhase::Beginning,
                ev_core::EventTimePhase::PrecombatMain
                | ev_core::EventTimePhase::PostcombatMain => ch::EventTimePhase::Main,
                ev_core::EventTimePhase::Combat => ch::EventTimePhase::Combat,
                ev_core::EventTimePhase::Ending => ch::EventTimePhase::Ending,
            },
            step: t.step,
            step_occurrence: t.step_occurrence,
        })
    }

    fn has_event_time(&self, state: &State) -> bool {
        ev_core::has_event_time(state)
    }

    fn emit_event(&self, state: &mut State, kind: EventKind) -> Result<EventId, Error> {
        ev_core::emit(state, kind).map_err(Error::from)
    }

    fn emit_caused(&self, state: &mut State, cause: EventId, kind: EventKind) -> Result<EventId, Error> {
        ev_core::emit_caused(state, cause, kind).map_err(Error::from)
    }

    fn can_pay_life_with_catalog(&self, state: &State, catalog: &Catalog, seat: SeatId, amount: u32) -> Result<bool, Error> {
        ev_domains::life::can_pay_life_with_catalog(state, catalog, self.0.events_domains_host(), seat, amount).map_err(Error::from)
    }

    fn pay_life_with_event(&self, state: &mut State, catalog: &Catalog, seat: SeatId, amount: u32, source: Option<np_rules_state_data::events::DamageSource>, cause: Option<EventId>) -> Result<Option<EventId>, Error> {
        ev_domains::life::pay_life_with_event(state, catalog, self.0.events_domains_host(), seat, amount, source, cause).map_err(Error::from)
    }

    fn historical_battlefield_control(&self, state: &State, event: EventId, object: ObjectRef, controller: SeatId) -> bool {
        ev_core::historical_battlefield_control(state, event, object, controller)
    }

    fn paid_selected_departure(&self, state: &State, object: ObjectRef, event: EventId, payer: SeatId, ability: &str, slot: CostSlotId, occurrence: u16, kind: PaidDepartureKind) -> Result<DepartureReceipt, Error> {
        self.0.events_paid_selected_departure(state, object, event, payer, ability, slot, occurrence, kind).cloned().map_err(Error::from)
    }

    fn paid_departure(&self, state: &State, object: ObjectRef, event: EventId, payer: SeatId, ability: &str, slot: CostSlotId, kind: PaidDepartureKind) -> Result<DepartureReceipt, Error> {
        self.0.events_paid_departure(state, object, event, payer, ability, slot, kind).cloned().map_err(Error::from)
    }

    fn validate_selected_tap_payment(&self, state: &State, event: EventId, object: ObjectRef, payer: SeatId, ability: &str, slot: CostSlotId, occurrence: u16) -> Result<(), Error> {
        ev_domains::tap::validate_selected_tap_payment(state, event, object, payer, ability, slot, occurrence).map_err(Error::from)
    }

    fn publish_room_unlocked(&self, state: &mut State, catalog: &Catalog, cause: Option<EventId>, source: ObjectRef, door: RoomDoor, became_fully_unlocked: bool) -> Result<(), Error> {
        ev_occ::occurrences::publish_room_unlocked(self.0.events_occurrences_host(), state, catalog, cause, source, door, became_fully_unlocked).map_err(Error::from)
    }

    fn publish_hand_disclosure(&self, state: &mut State, cause: Option<EventId>, kind: EventKind) -> Result<EventId, Error> {
        self.0.events_publish_hand_disclosure(state, cause, kind).map_err(Error::from)
    }

    fn publish_hand_exile_action(&self, state: &mut State, movement: EventId, kind: EventKind) -> Result<EventId, Error> {
        ev_core::publish_hand_exile_action(self.0.events_core_host(), state, movement, kind).map_err(Error::from)
    }

    fn commit_hand_special_exile(&self, state: &mut State, catalog: &Catalog, actor: SeatId, source: ObjectRef, kind: ExileDesignationKind) -> Result<ZoneArrival, Error> {
        ev_zones::events::zone::commit_hand_special_exile(self.0.events_zones_host(), state, catalog, actor, source, kind).map_err(Error::from)
    }

    fn prepare_zone_change(&self, state: &State, catalog: &Catalog, proposals: Vec<ZoneProposal>) -> Result<ch::ZoneProgress, Error> {
        Ok(rt_progress_to_c(ev_zones::events::zone::prepare_zone_change(self.0.events_zones_host(), state, catalog, proposals)?))
    }

    fn prepare_zone_with_options(&self, state: &State, catalog: &Catalog, proposals: Vec<ZoneProposal>, options: ZoneOptions) -> Result<ch::ZoneProgress, Error> {
        Ok(rt_progress_to_c(ev_zones::events::zone::prepare_zone_with_options(self.0.events_zones_host(), state, catalog, proposals, options)?))
    }

    fn commit_zone_change_with_demands(&self, state: &mut State, catalog: &Catalog, draft: ch::ZoneDraft, demands: BTreeMap<ObjectRef, ch::DepartureDemand>) -> Result<Vec<ZoneArrival>, Error> {
        let rt_draft = c_draft_to_rt(draft)?;
        let rt_demands = demands.into_iter().map(|(k, v)| (k, c_demand_to_rt(v))).collect();
        ev_zones::events::zone::commit_zone_change_with_demands(self.0.events_zones_host(), state, catalog, rt_draft, rt_demands).map_err(Error::from)
    }

    fn commit_permitted_draft(&self, state: &mut State, catalog: &Catalog, actor: SeatId, source: ObjectRef, permission: Option<PlayPermissionId>, ready: ch::ZoneDraft, destination: Zone, count_error: &str, mismatch_error: &str) -> Result<(ZoneArrival, Option<ConsumedPlayPermission>), Error> {
        let rt_draft = c_draft_to_rt(ready)?;
        actions::commit_permitted_draft(self, state, catalog, actor, source, permission, rt_draft, destination, count_error, mismatch_error)
    }

    fn move_zone_for_cost(&self, state: &mut State, catalog: &Catalog, proposal: ZoneProposal, cause: DepartureCause, demand: ch::DepartureDemand) -> Result<ZoneArrival, Error> {
        let mut arrivals = ev_zones::events::zone::move_zones_for_cost(self.0.events_zones_host(), state, catalog, vec![(proposal, cause, c_demand_to_rt(demand))])?;
        arrivals.pop().ok_or_else(|| Error::new(ErrorCode::InvalidState, "move_zone_for_cost returned no arrival"))
    }

    fn is_blocking_step_ready(&self, state: &State) -> bool {
        combat::combat::is_blocking_step_ready(self.0.combat_host(), state)
    }

    fn beginning_combat_receipt(&self, state: &State) -> Option<EventId> {
        combat::combat::beginning_combat_receipt(state)
    }

    fn declaration_id(&self, state: &State) -> Option<EventId> {
        combat::combat::declaration_id(state)
    }

    fn ninjutsu_return_candidates(&self, catalog: &Catalog, state: &State, actor: SeatId) -> Result<Vec<ch::NinjutsuReturnCandidate>, Error> {
        Ok(combat::combat::ninjutsu_return_candidates(self.0.combat_host(), catalog, state, actor)?.into_iter().map(|c| ch::NinjutsuReturnCandidate {
            attacker: c.attacker, payer: c.payer, combat: c.combat, recipient: c.recipient,
        }).collect())
    }

    fn ninjutsu_available(&self, state: &State, catalog: &Catalog, actor: SeatId, spec: &ActivationSpec) -> Result<bool, Error> {
        np_rules_actions_payment::ninjutsu::ninjutsu_available(self, state, catalog, actor, spec)
    }

    fn ninjutsu_offer_return_slot(&self, state: &State, catalog: &Catalog, actor: SeatId, spec: &ActivationSpec) -> Result<Option<ChoiceSlot>, Error> {
        np_rules_actions_payment::ninjutsu::offer_return_slot(self, state, catalog, actor, spec)
    }

    fn commit_ninjutsu_costs(&self, state: &mut State, catalog: &Catalog, actor: SeatId, source: ObjectRef, ability: &AbilityDefinition, spec: &ActivationSpec, selection: &Selection) -> Result<Option<PaidObjectCost>, Error> {
        np_rules_actions_payment::ninjutsu::commit_ninjutsu_costs(self, state, catalog, actor, source, ability, spec, selection)
    }

    fn commit_attacking_entry(&self, state: &mut State, catalog: &Catalog, entering: ch::EnteringAttack) -> Result<Option<EventId>, Error> {
        let aim = match entering.aim {
            ch::EntryAim::Chosen(r) => combat::combat::EntryAim::Chosen(r),
            ch::EntryAim::FromPaidAttacker(p) => combat::combat::EntryAim::FromPaidAttacker(combat::combat::PaidUnblockedDeparture {
                attacker: p.attacker, combat: p.combat, aim: p.aim, cause: p.cause,
            }),
        };
        combat::combat::commit_attacking_entry(self.0.combat_host(), state, catalog, combat::combat::EnteringAttack {
            controller: entering.controller,
            arrival: entering.arrival,
            arrival_event: entering.arrival_event,
            combat: entering.combat,
            aim,
        }).map_err(Error::from)
    }

    fn can_play_land_from_own_graveyard(&self, state: &State, catalog: &Catalog, actor: SeatId, source: ObjectRef, permissions: &[ch::StaticPermissionSource]) -> bool {
        self.0.effects_can_play_land_from_own_graveyard(state, catalog, actor, source, permissions)
    }

    fn can_play_forest_from_own_graveyard(&self, state: &State, catalog: &Catalog, actor: SeatId, source: ObjectRef) -> Result<bool, Error> {
        self.0.effects_can_play_forest_from_own_graveyard(state, catalog, actor, source)
    }

    fn has_battlefield_top_library_land_action_permission(&self, state: &State, catalog: &Catalog, actor: SeatId) -> Result<bool, Error> {
        self.0.effects_has_battlefield_top_library_land_action_permission(state, catalog, actor)
    }

    fn may_play_own_discarded_land(&self, state: &State, printed: &CardDefinition, actor: SeatId, source: ObjectRef) -> bool {
        self.0.effects_may_play_own_discarded_land(state, printed, actor, source)
    }

    fn suspend_hand_timing(&self, catalog: &Catalog, state: &State, actor: SeatId, source: ObjectRef) -> Result<bool, Error> {
        self.0.scheduler_suspend_hand_timing(catalog, state, actor, source)
    }

    fn suspend_finish_exile(&self, catalog: &Catalog, state: &mut State, actor: SeatId, exile: ObjectRef, event: EventId) -> Result<(), Error> {
        self.0.scheduler_suspend_finish_exile(catalog, state, actor, exile, event)
    }

    fn suspend_valid_live_count(&self, state: &State, object: ObjectRef) -> bool {
        self.0.scheduler_suspend_valid_live_count(state, object)
    }

    fn unlock_room_door(&self, state: &mut State, object: ObjectRef, actor: SeatId, door: RoomDoor) -> Result<RoomDoorTransition, Error> {
        state.unlock_room_door(object, actor, door).map_err(Error::from)
    }

    fn create_copy_of_object(&self, state: &mut State, catalog: &Catalog, owner: SeatId, controller: SeatId, source: ObjectRef, destination: Zone, tapped: bool, additional_type: Option<CardType>) -> Result<ObjectRef, Error> {
        state.create_copy_of_object(self.0.state_host(), catalog, owner, controller, source, destination, tapped, additional_type).map_err(Error::from)
    }

    fn install_declared_back_face(&self, state: &mut State, catalog: &Catalog, arrival: ObjectRef, destination: Zone) -> Result<(), Error> {
        state.install_declared_back_face(self.0.state_host(), catalog, arrival, destination).map_err(Error::from)
    }

    fn paid_prepared_inset<'a>(&self, state: &State, catalog: &'a Catalog, actor: SeatId, source: ObjectRef) -> Option<&'a np_card_program::artifacts::CardFaceDefinition> {
        np_rules_state::StatePreparationExt::paid_prepared_inset(state, catalog, actor, source)
    }

    fn spend_land_play(&self, state: &mut State, seat: SeatId) -> Result<(), Error> {
        state.spend_land_play(seat).map_err(Error::from)
    }

    fn clear_mana_reversibility(&self, state: &mut State, seat: SeatId) -> Result<(), Error> {
        state.clear_mana_reversibility(seat).map_err(Error::from)
    }

    fn consume_temporary_cast_timing(&self, state: &mut State, actor: SeatId, definition: &CardDefinition) -> bool {
        state.consume_temporary_cast_timing(actor, definition)
    }

    fn record_hand_special_exile_action(&self, state: &mut State, actor: SeatId, object: ObjectRef, event: EventId) -> Result<(), Error> {
        state.record_hand_special_exile_action(actor, object, event).map_err(Error::from)
    }

    fn discover_funding(&self, state: &State, catalog: &Catalog, player: &Player) -> Result<Vec<ch::FundingGroup>, Error> {
        Ok(p_groups_to_c(&np_rules_actions_payment::funding::discover(self, state, catalog, player)?))
    }

    fn payment_window_payable(&self, window: &ch::PaymentWindow<'_>) -> bool {
        let groups = c_groups_to_p(window.sources);
        let scope = c_scope_to_p(window.scope);
        let Ok(mut w) = np_rules_actions_payment::payment::PaymentWindow::for_player(
            window.state, window.player, window.catalog, scope,
            c_price_to_p(window.price).spending_demand(scope), &groups, window.excluded_source, window.legacy,
        ) else { return false };
        if !window.waterbend.is_empty() {
            let Ok(next) = w.with_waterbend(&window.waterbend) else { return false };
            w = next;
        }
        w.payable()
    }

    fn payment_window_slots(&self, window: &ch::PaymentWindow<'_>) -> Result<Vec<ChoiceSlot>, Error> {
        let groups = c_groups_to_p(window.sources);
        let scope = c_scope_to_p(window.scope);
        let mut w = np_rules_actions_payment::payment::PaymentWindow::for_player(
            window.state, window.player, window.catalog, scope,
            c_price_to_p(window.price).spending_demand(scope), &groups, window.excluded_source, window.legacy,
        )?;
        if !window.waterbend.is_empty() {
            w = w.with_waterbend(&window.waterbend)?;
        }
        w.slots()
    }

    fn payment_window_quote(&self, window: &ch::PaymentWindow<'_>, prefix: &Selection, offered: &[ChoiceSlot], required: Vec<ChoiceSlot>, can_finish: bool) -> Result<ch::PaymentQuote, Error> {
        let groups = c_groups_to_p(window.sources);
        let scope = c_scope_to_p(window.scope);
        let mut w = np_rules_actions_payment::payment::PaymentWindow::for_player(
            window.state, window.player, window.catalog, scope,
            c_price_to_p(window.price).spending_demand(scope), &groups, window.excluded_source, window.legacy,
        )?;
        if !window.waterbend.is_empty() {
            w = w.with_waterbend(&window.waterbend)?;
        }
        w.quote(prefix, offered, required, can_finish).map(p_quote_to_c)
    }

    fn payment_window_plan(&self, window: &ch::PaymentWindow<'_>, selection: &Selection) -> Result<ch::PaymentPlan, Error> {
        let groups = c_groups_to_p(window.sources);
        let scope = c_scope_to_p(window.scope);
        let mut w = np_rules_actions_payment::payment::PaymentWindow::for_player(
            window.state, window.player, window.catalog, scope,
            c_price_to_p(window.price).spending_demand(scope), &groups, window.excluded_source, window.legacy,
        )?;
        if !window.waterbend.is_empty() {
            w = w.with_waterbend(&window.waterbend)?;
        }
        w.plan(selection).map(p_plan_to_c)
    }

    fn spend_scope_permits(&self, scope: ch::SpendScope, restriction: &ManaSpendRestriction) -> bool {
        c_scope_to_p(scope).permits_restriction(restriction)
    }

    fn quote_payment_modifiers(&self, state: &State, actor: SeatId, quote: &ch::CastQuote<'_>) -> Vec<CostPaymentModifier> {
        c_cast_quote_to_p(quote).payment_modifiers(self, state, actor)
    }

    fn apply_room_unlock_cost_modifiers(&self, state: &State, catalog: &Catalog, actor: SeatId, source: ObjectRef, base: ManaCost) -> Result<ManaCost, Error> {
        np_rules_actions_casting::activation::apply_room_unlock_cost_modifiers(self, state, catalog, actor, source, base)
    }

    fn commit_payment(&self, state: &mut State, catalog: &Catalog, actor: SeatId, plan: ch::PaymentPlan) -> Result<(), Error> {
        np_rules_actions_casting::activation::commit_payment(self, state, catalog, actor, plan).map(|_| ())
    }

    fn commit_payment_with_receipt(&self, state: &mut State, catalog: &Catalog, actor: SeatId, plan: ch::PaymentPlan) -> Result<ch::CommittedPaymentReceipt, Error> {
        let receipt = np_rules_actions_casting::activation::commit_payment_with_receipt(self, state, catalog, actor, plan)?;
        Ok(ch::CommittedPaymentReceipt { amounts: receipt.amounts, sources: receipt.sources })
    }

    fn offer_object_payment_slots(&self, state: &State, catalog: &Catalog, actor: SeatId, source: ObjectRef, spec: &CostSpec) -> Result<Option<Vec<ChoiceSlot>>, Error> {
        let frame = np_rules_actions_payment::layers::CharacteristicRead::new(self, state, catalog);
        np_rules_actions_payment::object_payment::offer_slots(&frame, actor, source, spec)
    }

    fn casting_characteristics(&self, state: &State, catalog: &Catalog, subject: ch::CastingSubject) -> Result<CharacteristicFacts, Error> {
        layers::casting_characteristics(self.0.layer_host(), state, catalog, layers::CastingSubject {
            source: subject.source, actor: subject.actor, origin: subject.origin,
        })
    }

    fn owned_creature_flash(&self, state: &State, catalog: &Catalog, card: &Card) -> Result<bool, Error> {
        layers::owned_creature_flash(self.0.layer_host(), state, catalog, card)
    }

    fn matches_predicate(&self, facts: &CharacteristicFacts, query: &ObjectPredicate, context: ch::MatchContext) -> bool {
        layers::matches(facts, query, MatchContext { controller: context.controller, source: context.source })
    }

    fn is_non_creature_subtype(&self, subtype: &str) -> bool {
        layers::is_non_creature_subtype(subtype)
    }

    fn current_object_attachment(&self, state: &State, source: ObjectRef) -> Result<Option<ch::AttachmentLink>, Error> {
        Ok(combat::attachments::current_object_attachment(state, source)?.map(|l| ch::AttachmentLink {
            source: l.source, recipient: l.recipient, timestamp: l.timestamp, effect: l.effect,
        }))
    }

    fn declared_attacked_players(&self, state: &State) -> Option<BTreeSet<SeatId>> {
        combat::combat::declared_attacked_players(state)
    }

    fn has_battlefield_top_library_spell_permission(&self, state: &State, catalog: &Catalog, actor: SeatId, face: CardFaceRef<'_>) -> Result<bool, Error> {
        self.0.effects_has_battlefield_top_library_spell_permission(state, catalog, actor, face)
    }

    fn has_next_spell_free_cast(&self, state: &State, actor: SeatId, facts: &CharacteristicFacts) -> bool {
        state.has_next_spell_free_cast(self.0.state_host(), actor, facts)
    }

    fn has_live_next_spell_free_grants(&self, state: &State, actor: SeatId) -> bool {
        state.has_live_next_spell_free_grants(actor)
    }

    fn cast_prohibition(&self, world: &ch::CastRuleWorld, caster: SeatId, spell: &ch::SpellQueryView, x_value: Option<u32>, x_unannounced: bool) -> Option<ch::CastProhibitionReason> {
        self.0.effects_cast_prohibition(world, caster, spell, x_value, x_unannounced)
    }

    fn cast_timing_query(&self, world: &ch::CastRuleWorld, caster: SeatId, spell: &ch::SpellQueryView) -> bool {
        self.0.effects_cast_timing_query(world, caster, spell)
    }

    fn escape_candidate_is_valid(&self, state: &State, actor: SeatId, source: ObjectRef, candidate: ObjectRef) -> bool {
        np_rules_actions_payment::cast_costs::escape_candidate_is_valid(state, actor, source, candidate)
    }

    fn buyback_price<'a>(&self, version: u16, printed: &'a CardDefinition, face: FaceState) -> Option<ch::BuybackPrice<'a>> {
        np_rules_actions_payment::cast_costs::buyback_price(version, printed, face).map(p_buyback_to_c)
    }

    fn validate_permitted_zone_arrival(&self, state: &State, permission: &ConsumedPlayPermission, arrival: EventId, source: ObjectRef) -> Result<(), Error> {
        ev_zones::events::zone::validate_permitted_zone_arrival(self.0.events_zones_host(), state, permission, arrival, source).map_err(Error::from)
    }

    fn validate_child_cast_receipt(&self, state: &State, catalog: &Catalog, entry: &StackEntry, origin: Zone) -> Result<(), Error> {
        self.0.scheduler_validate_child_cast_receipt(state, catalog, entry, origin)
    }

    fn validate_required_colored_mana(&self, spent: ManaPool, declaration: &CostDeclaration, cost: Option<&CostSpec>) -> Result<(), Error> {
        self.0.validate_required_colored_mana(spent, declaration, cost)
    }

    fn validate_paid_cost_for(&self, receipt: &PaidCostReceipt, cost: Option<&CostSpec>) -> Result<(), Error> {
        self.0.validate_paid_cost_for(receipt, cost)
    }

    fn checked_addon_count(&self, receipt: &PaidCostReceipt, cost: Option<&CostSpec>, slot: CostSlotId) -> Result<u32, Error> {
        self.0.checked_addon_count(receipt, cost, slot)
    }

    fn mana_bundle_before(&self, state: &State, event: EventId, action: Option<EventId>, bundle: ManaBundle) -> ManaBundle {
        ev_domains::mana_production::mana_bundle_before(state, event, action, bundle)
    }

    fn final_mana_sources<'a>(&self, state: &'a State, action: EventId) -> Option<&'a [SpentManaPortion]> {
        ev_domains::mana_production::final_mana_sources(state, action)
    }

    fn mana_was_produced_by_treasure(&self, state: &State, production: EventId, source: ObjectRef) -> Option<bool> {
        ev_domains::mana_production::mana_was_produced_by_treasure(state, production, source)
    }

    fn upkeep_completed(&self, state: &State) -> Option<bool> {
        self.0.scheduler_upkeep_completed(state)
    }

    fn temporary_cast_timing_allows_spell(&self, state: &State, actor: SeatId, definition: &CardDefinition) -> bool {
        state.temporary_cast_timing_allows_spell(actor, definition)
    }

    fn temporary_cast_timing_allows_bestow(&self, state: &State, actor: SeatId) -> bool {
        state.temporary_cast_timing_allows_bestow(actor)
    }

    fn can_pay_escape_graveyard_cost(&self, state: &State, actor: SeatId, source: ObjectRef, count: u16) -> bool {
        np_rules_actions_payment::cast_costs::can_pay_escape_graveyard_cost(state, actor, source, count)
    }

    fn validate_escape_graveyard_cost(&self, state: &State, actor: SeatId, source: ObjectRef, count: u16, exiles: &[ObjectRef]) -> Result<(), Error> {
        np_rules_actions_payment::cast_costs::validate_escape_graveyard_cost(state, actor, source, count, exiles)
    }

    fn validate_offering_receipt(&self, state: &State, entry: &StackEntry, printed: &CardDefinition, ability: &AbilityDefinition, paid: Option<&PaidCostReceipt>, source: ObjectRef, actor: SeatId) -> Result<bool, Error> {
        np_rules_actions_payment::offering::validate_receipt(self, state, entry, printed, ability, paid, source, actor)
    }

    fn quotes_for_window<'a>(&self, state: &State, catalog: &'a Catalog, player: &Player, context: ch::PriorityContext, card: &Card, printed: &'a CardDefinition, targets: &[Target], resolving: Option<ChildMana>) -> Result<Vec<ch::CastQuote<'a>>, Error> {
        let p_ctx = ph::PriorityContext { is_active_player: context.is_active_player, in_main_phase: context.in_main_phase, stack_is_empty: context.stack_is_empty };
        Ok(np_rules_actions_payment::cast_costs::quotes_for_window(self, state, catalog, player, p_ctx, card, printed, targets, resolving)?.into_iter().map(|q| p_cast_quote_to_c(q, printed)).collect())
    }

    fn commit_cast(&self, state: &mut State, catalog: &Catalog, actor: SeatId, context: ch::PriorityContext, source: ObjectRef, ability: &str, offer: &Offer, selection: &Selection, child: Option<&ChildQuote>) -> Result<ch::ActionOutcome, Error> {
        actions::cast(self, state, catalog, actor, c_prio_to_rt(context), source, ability, offer, selection, child)
            .map(|o| rt_outcome_to_c(&self.0, o))
    }

    fn declaration_offer(&self, state: &State, quote: &ch::CastQuote<'_>, player: &Player, catalog: &Catalog, sources: &[ch::FundingGroup], addon_ceiling: Option<u32>, modifier_generic_capacity: i64, allow_kicker: bool, complete: bool) -> Result<Option<ch::DeclarationOffer>, Error> {
        let p_quote = c_cast_quote_to_p(quote);
        let p_sources = c_groups_to_p(sources);
        let p_refs: Vec<_> = p_sources.iter().collect();
        let upper = np_rules_actions_payment::funding::upper_pool(player.mana.map(i64::from), &p_refs)?;
        let t_funding = np_rules_actions_targets::host::DeclarationFunding {
            upper_generic_capacity: upper
                .into_iter()
                .fold(0i64, |sum, v| sum.saturating_add(v))
                .saturating_add(p_quote.reduction.max(0)),
            available_funding_ids: p_sources.iter().map(|g| g.source.id).collect(),
        };
        let t_quote = np_rules_actions_targets::actions::declaration::CastQuote {
            ability: p_quote.ability.as_ref(),
            method: p_quote.path.method,
            before_reduction: p_price_to_t(p_quote.before_reduction),
            price: p_price_to_t(p_quote.price),
            reduction: p_quote.reduction,
            offering_credit: p_quote.offering.map(|o| o.credit),
            minimum_mana_floor: p_quote.minimum_mana_floor,
            colored_life_sources: &p_quote.colored_life_sources,
            printed_symbol: p_quote.printed_symbol.and_then(|s| match s {
                PrintedSymbolPayment::Mana { color } => Some(color),
                _ => None,
            }),
            funding: &t_funding,
        };
        let scoped = ScopedTargetsAdapter {
            cb: self,
            override_ctx: DeclarationPaymentOverride {
                scope: p_quote.spend_scope,
                funding: &p_sources,
            },
        };
        Ok(np_rules_actions_targets::actions::declaration::offer(
            &scoped, state, &t_quote, player, catalog, addon_ceiling, modifier_generic_capacity, allow_kicker, complete,
        )?.map(|o| ch::DeclarationOffer { declaration: o.declaration, payment: o.payment }))
    }

    fn declaration_terms_read(&self, spec: Option<&CostSpec>, selection: &Selection, complete: bool) -> Result<ch::DeclarationTerms, Error> {
        np_rules_actions_targets::actions::declaration::Terms::read(spec, selection, complete).map(t_terms_to_c)
    }

    fn declaration_validate_x_limit(&self, state: &State, spec: Option<&CostSpec>, announced_x: Option<u32>) -> Result<(), Error> {
        np_rules_actions_targets::actions::declaration::validate_x_limit(state, spec, announced_x)
    }

    fn declaration_read_buyback<'a>(&self, price: Option<ch::BuybackPrice<'a>>, selection: &Selection) -> Result<Option<ch::BuybackPrice<'a>>, Error> {
        let mapped = price.map(|b| np_rules_actions_targets::actions::declaration::BuybackPrice {
            mana: b.mana, graveyard_resolution: b.graveyard_resolution, additional: b.additional,
        });
        Ok(np_rules_actions_targets::actions::declaration::read_buyback(mapped, selection)?.map(|b| ch::BuybackPrice {
            mana: b.mana, graveyard_resolution: b.graveyard_resolution, additional: b.additional,
        }))
    }

    fn printed_symbol_branches(&self, cost: Option<&CostSpec>) -> Option<Vec<PrintedSymbolPayment>> {
        np_rules_actions_payment::printed_symbol::branches(cost)
    }

    fn colored_life_plan_read(&self, state: &State, catalog: &Catalog, actor: SeatId, quote: &ch::CastQuote<'_>, selection: &Selection) -> Result<ch::ColoredLifePlan, Error> {
        let p_quote = c_cast_quote_to_p(quote);
        let plan = np_rules_actions_payment::colored_life::Plan::read(self, state, catalog, actor, &p_quote, selection)?;
        Ok(ch::ColoredLifePlan { reductions: plan.reductions() })
    }

    fn spell_cost_blocker(&self, cost: &CostSpec, hybrid: Option<ManaColor>, printed_symbol: bool) -> Result<Option<&'static str>, Error> {
        np_rules_actions_targets::actions::spell_cost_blocker(self, cost, hybrid, printed_symbol)
    }

    fn addon_target_ceiling(&self, frame: &ch::CharacteristicRead<'_>, context: ch::TargetContext, ability: &AbilityDefinition) -> Result<Option<u32>, Error> {
        let t_frame = th::CharacteristicRead::new(frame.state(), frame.catalog(), self);
        np_rules_actions_targets::actions::addon_target_ceiling(&t_frame, np_rules_actions_targets::actions::targets::TargetContext { actor: context.actor, source: context.source, source_stack: context.source_stack }, ability)
    }

    fn sacrifice_or_mana<'a>(&self, spec: &'a CostSpec) -> Option<(&'a ObjectCost, ManaCost)> {
        np_rules_actions_payment::object_payment::sacrifice_or_mana(spec)
    }

    fn sacrifice_or_mana_slot(&self, frame: &ch::CharacteristicRead<'_>, actor: SeatId, source: ObjectRef, cost: &ObjectCost, payable: bool) -> Result<Option<ChoiceSlot>, Error> {
        let p_frame = np_rules_actions_payment::layers::CharacteristicRead::new(self, frame.state(), frame.catalog());
        np_rules_actions_payment::object_payment::sacrifice_or_mana_slot(&p_frame, actor, source, cost, payable)
    }

    fn buyback_object_slots(&self, frame: &ch::CharacteristicRead<'_>, actor: SeatId, source: ObjectRef, price: ch::BuybackPrice<'_>) -> Result<Option<Vec<ChoiceSlot>>, Error> {
        actions::buyback_object_slots(self, frame.state(), frame.catalog(), actor, source, c_buyback_to_p(price))
    }

    fn escape_exile_slot(&self, state: &State, actor: SeatId, source: ObjectRef, card_def: &CardDefinition, spec: Option<&CostSpec>, method: CastMethod) -> Result<ch::EscapeSlotOffer, Error> {
        np_rules_actions_targets::actions::escape_exile_slot(self, state, actor, source, card_def, spec, method).map(t_escape_to_c)
    }

    fn read_modifier_payments(&self, frame: &ch::CharacteristicRead<'_>, actor: SeatId, source: ObjectRef, modifiers: &[CostPaymentModifier], selection: &Selection) -> Result<ch::ModifierPaymentDecl, Error> {
        let plan = actions::read_modifier_payments(self, frame.state(), frame.catalog(), actor, source, modifiers, selection)?;
        Ok(ch::ModifierPaymentDecl {
            convoke: plan.convoke,
            delve: plan.delve,
            improvise: plan.improvise,
            generic_discount: plan.discount.generic_reduction,
            colored_discount: plan.discount.colored_reduction,
        })
    }

    fn reserve_modifier_objects(&self, funding: &[ch::FundingGroup], payments: &ch::ModifierPaymentDecl) -> Vec<ch::FundingGroup> {
        if payments.convoke.is_empty() && payments.delve.is_empty() && payments.improvise.is_empty() {
            return funding.to_vec();
        }
        let spent: BTreeSet<_> = payments.improvise.iter().chain(&payments.delve).copied()
            .chain(payments.convoke.iter().map(|(s, _)| *s))
            .map(|s| s.id).collect();
        funding.iter().filter(|g| !spent.contains(&g.source.id)).cloned().collect()
    }

    fn maximum_affordable(&self, high: u32, fits: &mut dyn FnMut(u32) -> Result<bool, Error>) -> Result<u32, Error> {
        np_rules_actions_targets::actions::declaration::maximum_affordable(high, fits)
    }

    fn declaration_slot(&self, slot: &str) -> Option<ch::DeclarationSlot> {
        np_rules_actions_targets::actions::grouped_targets::declaration_slot(slot).map(t_decl_slot_to_c)
    }

    fn offer_object_slots(&self, frame: &ch::CharacteristicRead<'_>, actor: SeatId, source: ObjectRef, spec: &CostSpec) -> Result<Option<Vec<ChoiceSlot>>, Error> {
        let p_frame = np_rules_actions_payment::layers::CharacteristicRead::new(self, frame.state(), frame.catalog());
        np_rules_actions_payment::object_payment::offer_slots(&p_frame, actor, source, spec)
    }

    fn funding_upper_pool(&self, base: [i64; 6], groups: &[ch::FundingGroup]) -> Result<[i64; 6], Error> {
        let p_groups = c_groups_to_p(groups);
        let p_refs: Vec<_> = p_groups.iter().collect();
        np_rules_actions_payment::funding::upper_pool(base.map(|v| v.max(0)), &p_refs)
    }

    fn prepare_ward_triggers(&self, state: &State, catalog: &Catalog, actor: SeatId, targets: &[Target]) -> Result<Vec<ch::PreparedWard>, Error> {
        Ok(np_rules_actions_payment::resolution_payment::prepare_ward_triggers(self, state, catalog, actor, targets)?.into_iter().map(p_ward_to_c).collect())
    }

    fn is_hand_channel_damage_x(&self, ability: &AbilityDefinition) -> bool {
        self.0.effects_is_hand_channel_damage_x(ability)
    }

    fn scalar_mana_is_paid_sacrifice_output(&self, ability: &AbilityDefinition) -> bool {
        match &ability.kind {
            AbilityKind::Activated { activation } => match &activation.result {
                ActivationResult::Mana(output) => {
                    ev_domains::scalar_mana::is_paid_sacrifice_mana_output(output)
                }
                _ => false,
            },
            _ => false,
        }
    }

    fn temporary_activation_def<'a>(&self, catalog: &'a Catalog, ability: &str) -> Option<&'a AbilityDefinition> {
        self.0.effects_temporary_activation_def(catalog, ability)
    }

    fn temporary_activation_active_frame(&self, frame: &ch::CharacteristicRead<'_>, source: ObjectRef) -> Result<Option<AbilityDefinition>, Error> {
        Ok(self.0.effects_temporary_activation_active(frame.state(), frame.catalog(), source)?.into_iter().next().cloned())
    }

    fn scalar_mana_live_amount(&self, state: &State, catalog: &Catalog, actor: SeatId, source: ObjectRef, amount: &np_card_program::artifacts::activation::ScalarManaAmount) -> Result<u32, Error> {
        ev_domains::scalar_mana::live_allocation_amount(state, catalog, self.0.events_domains_host(), actor, source, amount)
    }

    fn scalar_mana_preview_modes(&self, state: &State, catalog: &Catalog, actor: SeatId, chosen: ObjectRef, output: &ManaOutput) -> Result<Vec<(ManaModeId, ManaBundle)>, Error> {
        ev_domains::scalar_mana::preview_paid_sacrifice_mana_modes(state, catalog, self.0.events_domains_host(), actor, chosen, output)
    }

    fn scalar_mana_modes_with_paid(&self, state: &State, catalog: &Catalog, actor: SeatId, source: ObjectRef, ability: &str, output: &ManaOutput, paid: &[PaidObjectCost]) -> Result<Vec<(ManaModeId, ManaBundle)>, Error> {
        ev_domains::scalar_mana::scalar_mana_modes_with_paid(state, catalog, self.0.events_domains_host(), actor, source, ability, output, paid)
    }

    fn max_modifier_generic_discount(&self, slots: &[ChoiceSlot]) -> i64 {
        actions::max_modifier_generic_discount(slots)
    }

    fn spell_cost_blocker_for_method(&self, cost: &CostSpec, hybrid: Option<ManaColor>, printed_symbol: bool, method: CastMethod) -> Result<Option<&'static str>, Error> {
        np_rules_actions_targets::actions::spell_cost_blocker_for_method(self, cost, hybrid, printed_symbol, method)
    }

    fn ability_available(&self, state: &State, catalog: &Catalog, source: ObjectRef, ability: &str) -> Result<bool, Error> {
        CharacteristicRead::new(self.0.layer_host(), state, catalog).ability_available(source, ability)
    }

    fn can_activate_equip_at_instant(&self, state: &State, actor: SeatId, permissions: &[ch::StaticPermissionSource]) -> Result<bool, Error> {
        Ok(self.0.effects_can_activate_equip_at_instant(state, actor, permissions))
    }

    fn effective_tap_mana_multiplier(&self, state: &State, actor: SeatId, is_basic_land: bool, permissions: &[ch::StaticPermissionSource]) -> Result<u32, Error> {
        self.0.effects_effective_tap_mana_multiplier(state, actor, is_basic_land, permissions)
    }

    fn static_mana_spending_modes(&self, state: &State, actor: SeatId, permissions: &[ch::StaticPermissionSource]) -> Result<Vec<np_card_program::permission_spec::static_permissions::StaticManaSpendingMode>, Error> {
        Ok(self.0.effects_static_mana_spending_modes(state, actor, permissions))
    }

    fn can_activate_controlled_creature_as_haste(&self, state: &State, catalog: &Catalog, actor: SeatId) -> Result<bool, Error> {
        self.0.effects_can_activate_controlled_creature_as_haste(state, catalog, actor)
    }

    fn controlled_planeswalker_loyalty_cap(&self, state: &State, catalog: &Catalog, actor: SeatId) -> Result<u32, Error> {
        self.0.effects_controlled_planeswalker_loyalty_cap(state, catalog, actor)
    }

    fn source_has_self_loyalty_instant(&self, state: &State, catalog: &Catalog, source: ObjectRef) -> Result<bool, Error> {
        self.0.effects_source_has_self_loyalty_instant(state, catalog, source)
    }

    fn validate_life_payment_receipt(&self, receipt: &PaidCostReceipt, cost: Option<&CostSpec>) -> Result<u32, Error> {
        self.0.validate_life_payment_receipt(receipt, cost)
    }

    fn move_zone(&self, state: &mut State, catalog: &Catalog, proposal: ZoneProposal) -> Result<ZoneArrival, Error> {
        ev_zones::events::zone::move_zone(self.0.events_zones_host(), state, catalog, proposal).map_err(Error::from)
    }

    fn pay_power_cost_tap(&self, state: &mut State, catalog: &Catalog, object: ObjectRef, payer: SeatId, ability: &str, permanent: ObjectRef, saddle: bool, occurrence: u16) -> Result<EventId, Error> {
        ev_domains::tap::pay_power_cost_tap(state, catalog, self.0.events_domains_host(), object, payer, ability, permanent, saddle, occurrence).map_err(Error::from)
    }

    fn pay_selected_tap(&self, state: &mut State, catalog: &Catalog, object: ObjectRef, payer: SeatId, ability: &str, slot: CostSlotId, occurrence: u16) -> Result<EventId, Error> {
        ev_domains::tap::pay_selected_tap(state, catalog, self.0.events_domains_host(), object, payer, ability, slot, occurrence).map_err(Error::from)
    }

    fn publish_action_event(&self, state: &mut State, catalog: &Catalog, kind: EventKind) -> Result<EventId, Error> {
        ev_occ::occurrences::publish_action_event(self.0.events_occurrences_host(), state, catalog, kind).map_err(Error::from)
    }

    fn prepare_and_commit_counters(&self, state: &mut State, catalog: Option<&Catalog>, actor: Option<SeatId>, removals: Vec<ch::PaidCounterRemoval>, legs: Vec<ch::ResolvedCounterLeg>) -> Result<Vec<EventId>, Error> {
        let mut events = Vec::new();
        for rem in removals {
            let rt_rem = PaidCounterRemoval {
                payer: rem.payer, ability: rem.ability, slot: rem.slot, subject: rem.subject, counter: rem.counter, amount: rem.amount,
            };
            let prepared = ev_domains::counters::prepare_selected_counter_payment(state, &rt_rem, false)?;
            let committed = if let Some(cat) = catalog {
                ev_domains::counters::commit_counters_with_catalog(state, cat, self.0.events_domains_host(), prepared)?
            } else {
                ev_domains::counters::commit_counters(state, self.0.events_domains_host(), prepared)?
            };
            events.extend(committed.into_iter().map(|c| c.event));
        }
        if !legs.is_empty() {
            let rt_legs = legs.into_iter().map(|l| ResolvedCounterLeg {
                object: l.object, counter: l.counter, direction: c_counter_dir_to_rt(l.direction), amount: l.amount, cause: l.cause,
            }).collect();
            let prepared = ev_domains::counters::prepare_resolved_counters_with_actor(state, rt_legs, actor)?;
            let committed = if let Some(cat) = catalog {
                ev_domains::counters::commit_counters_with_catalog(state, cat, self.0.events_domains_host(), prepared)?
            } else {
                ev_domains::counters::commit_counters(state, self.0.events_domains_host(), prepared)?
            };
            events.extend(committed.into_iter().map(|c| c.event));
        }
        Ok(events)
    }

    fn can_ignore_mana_production(&self, state: &State, catalog: &Catalog, proposal: &ch::ManaProductionProposal) -> Result<bool, Error> {
        let rt_prop = ManaProductionProposal {
            actor: proposal.actor,
            source: proposal.source,
            ability: proposal.ability.clone(),
            paid_tap: proposal.paid_tap,
            replaced_bundle: proposal.replaced_bundle,
            input_spent: proposal.input_spent,
            restriction: proposal.restriction.clone(),
        };
        ev_domains::mana_production::prepare_mana_production(state, catalog, self.0.events_domains_host(), &rt_prop, &BTreeSet::new())
            .map(|p| p.can_ignore_in_priority())
            .map_err(Error::from)
    }

    fn exact_x_destroy_group(&self, ability: &AbilityDefinition) -> bool {
        np_rules_actions_targets::actions::modal_targets::exact_x_destroy_group(ability).is_some()
    }

    fn commit_prepared_mana_step(&self, state: &mut State, catalog: &Catalog, actor: SeatId, step: &ch::FundingStep, input_spent: Option<ManaBundle>, explicit_paid_tap: Option<bool>, paid_objects: &[PaidObjectCost], reversible: Option<ReversibleManaStamp>) -> Result<Vec<EventId>, Error> {
        let p_step = c_step_to_p(step);
        let p_prop = match explicit_paid_tap {
            Some(paid_tap) => p_step.proposal_with_tap(actor, input_spent, paid_tap),
            None => p_step.proposal_for_catalog(self, state, catalog, actor, input_spent)?,
        };
        let proposal = ManaProductionProposal {
            actor: p_prop.actor,
            source: p_prop.source,
            ability: p_prop.ability,
            paid_tap: p_prop.paid_tap,
            replaced_bundle: p_prop.replaced_bundle,
            input_spent: p_prop.input_spent,
            restriction: p_prop.restriction,
        };
        let production = proposal
            .prepare_with_paid(state, catalog, self.0.events_domains_host(), &BTreeSet::new(), paid_objects)
            .map_err(Error::from)?;
        if let Some(quoted) = step.quoted_lots.as_ref() {
            let quoted_rt: Vec<ManaLotSpec> = quoted.iter().map(|l| ManaLotSpec {
                provider: l.provider, ability: l.ability.clone(), bundle: l.bundle,
                restriction: l.restriction.clone(), snow: l.snow, treasure: l.treasure,
            }).collect();
            if quoted_rt.as_slice() != production.lots() {
                return Err(actions::reject(
                    "The funded source's live production differs from the quoted lots",
                ));
            }
        }
        let receipt = ev_domains::mana_production::commit_mana_production_with_undo(state, catalog, self.0.events_domains_host(), production, reversible)
            .map_err(Error::from)?;
        Ok(receipt.tap.into_iter().chain(std::iter::once(receipt.base)).chain(receipt.immediate).collect())
    }

    fn spend_mana(&self, state: &mut State, seat: SeatId, total: ManaPool, creature_only: ManaPool) -> Result<(), Error> {
        state.spend_mana(self.0.state_host(), seat, total, creature_only).map_err(Error::from)
    }

    fn priority_window_clock(&self, state: &State) -> ch::WindowTime {
        self.0.scheduler_priority_window_clock(state)
    }

    fn offer_ability_targets(&self, frame: &ch::CharacteristicRead<'_>, context: ch::TargetContext, ability: &AbilityDefinition) -> Result<Option<Vec<ChoiceSlot>>, Error> {
        let t_frame = th::CharacteristicRead::new(frame.state(), frame.catalog(), self);
        np_rules_actions_targets::actions::modal_targets::offer_ability_targets(&t_frame, np_rules_actions_targets::actions::targets::TargetContext { actor: context.actor, source: context.source, source_stack: context.source_stack }, ability)
    }

    fn declare_ability_targets(&self, state: &State, catalog: &Catalog, frame: &ch::CharacteristicRead<'_>, context: ch::TargetContext, ability: &AbilityDefinition, addons: &[DeclaredAddon], entwine_paid: bool, selection: &Selection) -> Result<(Vec<ModeId>, Vec<Target>, Option<ch::DeclaredTargetGroups>), Error> {
        let mut t_frame = th::CharacteristicRead::new(frame.state(), frame.catalog(), self);
        if let Some(subj) = frame.bestow_announcement() {
            t_frame = t_frame.with_bestow_announcement(subj.source == context.source.unwrap_or(subj.source));
        }
        let (modes, targets, group) = np_rules_actions_targets::actions::modal_targets::declare_ability_targets_with_entwine(
            state, catalog, &t_frame, np_rules_actions_targets::actions::targets::TargetContext { actor: context.actor, source: context.source, source_stack: context.source_stack },
            ability, addons, entwine_paid, selection,
        )?;
        Ok((modes, targets, group.map(|g| ch::DeclaredTargetGroups { groups: g.groups, shares: g.shares })))
    }

    fn entwine_modes_legal(&self, frame: &ch::CharacteristicRead<'_>, context: ch::TargetContext, ability: &AbilityDefinition) -> Result<bool, Error> {
        let t_frame = th::CharacteristicRead::new(frame.state(), frame.catalog(), self);
        np_rules_actions_targets::actions::modal_targets::entwine_modes_legal(&t_frame, np_rules_actions_targets::actions::targets::TargetContext { actor: context.actor, source: context.source, source_stack: context.source_stack }, ability)
    }

    fn record_modes(&self, declaration: &mut CostDeclaration, ability: &AbilityDefinition, modes: Vec<ModeId>) {
        np_rules_actions_targets::actions::modal_targets::record_modes(declaration, ability, modes)
    }

    fn bound_mode_parts<'a>(&self, ability: &'a AbilityDefinition, modes: &[ModeId]) -> Result<Vec<ch::BoundAbilityBody<'a>>, Error> {
        Ok(np_rules_actions_targets::actions::modal_targets::bound_mode_parts(ability, modes)?.into_iter().map(|b| ch::BoundAbilityBody {
            targets: b.targets, target_groups: b.target_groups, instructions: b.instructions, mode: b.mode,
        }).collect())
    }

    fn group_slots(&self, frame: &ch::CharacteristicRead<'_>, context: ch::TargetContext, groups: &[TargetGroup]) -> Result<Option<Vec<ChoiceSlot>>, Error> {
        let t_frame = th::CharacteristicRead::new(frame.state(), frame.catalog(), self);
        np_rules_actions_targets::actions::grouped_targets::group_slots(&t_frame, np_rules_actions_targets::actions::targets::TargetContext { actor: context.actor, source: context.source, source_stack: context.source_stack }, None, groups)
    }

    fn convoke_augment_offer(&self, state: &State, catalog: &Catalog, player: &Player, quote: &ch::CastQuote<'_>, funding: &[ch::FundingGroup], modifier_slots: &[ChoiceSlot], prices: &mut Option<ch::DeclarationOffer>) -> Result<(), Error> {
        let p_quote = c_cast_quote_to_p(quote);
        let p_funding = c_groups_to_p(funding);
        let mut p_prices = prices.take().map(|o| np_rules_actions_payment::declaration_shims::OfferedPrice { declaration: o.declaration, payment: o.payment });
        let res = np_rules_actions_payment::convoke::augment_offer(state, catalog, player, &p_quote, &p_funding, modifier_slots, &mut p_prices);
        *prices = p_prices.map(|o| ch::DeclarationOffer { declaration: o.declaration, payment: o.payment });
        res
    }

    fn offer_splice_slots(&self, frame: &ch::CharacteristicRead<'_>, actor: SeatId, host_source: ObjectRef, host_def: &CardDefinition, face: FaceState) -> Result<ch::SpliceOffer, Error> {
        let p_frame = np_rules_actions_payment::layers::CharacteristicRead::new(self, frame.state(), frame.catalog());
        let offer = np_rules_actions_payment::splice::offer_splice_slots(&p_frame, actor, host_source, host_def, face)?;
        Ok(ch::SpliceOffer { slots: offer.slots, extra_mana: offer.extra_mana })
    }

    fn restrict_affordable_x_targets(&self, frame: &ch::CharacteristicRead<'_>, requirements: &[TargetRequirement], payment: &[ChoiceSlot], choices: &mut [ChoiceSlot]) -> Result<bool, Error> {
        let t_frame = th::CharacteristicRead::new(frame.state(), frame.catalog(), self);
        np_rules_actions_targets::actions::targets::restrict_affordable_x_targets(&t_frame, requirements, payment, choices)
    }

    fn offer_modifier_slots(&self, frame: &ch::CharacteristicRead<'_>, actor: SeatId, source: ObjectRef, modifiers: &[CostPaymentModifier]) -> Result<Vec<ChoiceSlot>, Error> {
        let p_frame = np_rules_actions_payment::layers::CharacteristicRead::new(self, frame.state(), frame.catalog());
        np_rules_actions_payment::object_payment::offer_modifier_slots(&p_frame, actor, source, modifiers)
    }

    fn offer_kicker_object(&self, frame: &ch::CharacteristicRead<'_>, actor: SeatId, source: ObjectRef, cost: &CostSpec) -> Result<Option<ChoiceSlot>, Error> {
        let p_frame = np_rules_actions_payment::layers::CharacteristicRead::new(self, frame.state(), frame.catalog());
        np_rules_actions_payment::object_payment::offer_kicker_object(&p_frame, actor, source, cost)
    }

    fn offer_slots_with_life_origin(&self, frame: &ch::CharacteristicRead<'_>, actor: SeatId, source: ObjectRef, spec: &CostSpec, origin: ch::LifeCostOrigin<'_>) -> Result<Option<Vec<ChoiceSlot>>, Error> {
        let p_frame = np_rules_actions_payment::layers::CharacteristicRead::new(self, frame.state(), frame.catalog());
        let p_origin = match origin {
            ch::LifeCostOrigin::Battlefield => np_rules_actions_payment::object_payment::LifeCostOrigin::Battlefield,
            ch::LifeCostOrigin::FixedAlternate(p) => np_rules_actions_payment::object_payment::LifeCostOrigin::FixedAlternate(p),
            ch::LifeCostOrigin::PaidGraveyard => np_rules_actions_payment::object_payment::LifeCostOrigin::PaidGraveyard,
        };
        np_rules_actions_payment::object_payment::offer_slots_with_life_origin(&p_frame, actor, source, spec, p_origin)
    }

    fn declare_object_payment(&self, frame: &ch::CharacteristicRead<'_>, actor: SeatId, source: ObjectRef, spec: Option<&CostSpec>, selection: &Selection, terms: ch::DeclarationTerms) -> Result<CostDeclaration, Error> {
        let p_frame = np_rules_actions_payment::layers::CharacteristicRead::new(self, frame.state(), frame.catalog());
        np_rules_actions_payment::object_payment::declare(&p_frame, actor, source, spec, selection, t_terms_to_p(c_terms_to_t(terms)))
    }

    fn commit_object_payment(&self, state: &mut State, catalog: &Catalog, actor: SeatId, source: ObjectRef, ability: &AbilityDefinition, declaration: &CostDeclaration, source_demand: ch::DepartureDemand) -> Result<Vec<PaidObjectCost>, Error> {
        let p_demand = np_rules_actions_payment::events::DepartureDemand {
            effective: source_demand.effective,
            offering_cost: source_demand.offering_cost,
            damage: source_demand.damage,
            attachments: source_demand.attachments,
            attack_declaration: source_demand.attack_declaration,
            quantities: source_demand.quantities,
            counters: source_demand.counters,
            modified: source_demand.modified,
            attacking: source_demand.attacking,
        };
        np_rules_actions_payment::object_payment::commit(self, state, catalog, actor, source, ability, declaration, p_demand)
    }

    fn commit_life_payments(&self, state: &mut State, catalog: &Catalog, actor: SeatId, source: ObjectRef, ability: &AbilityDefinition, declaration: &CostDeclaration, cast_arrival: Option<EventId>) -> Result<Option<EventId>, Error> {
        let events = np_rules_actions_payment::object_payment::commit_life_payments(self, state, catalog, actor, source, ability, declaration, cast_arrival)?;
        Ok(events.first().copied())
    }

    fn object_additional_mana(&self, spec: Option<&CostSpec>, selection: &Selection) -> Result<Option<ManaCost>, Error> {
        np_rules_actions_payment::object_payment::additional_mana(spec, selection)
    }

    fn ensure_random_discard_available(&self, state: &State, actor: SeatId, source: ObjectRef, spec: Option<&CostSpec>) -> Result<(), Error> {
        np_rules_actions_payment::object_payment::ensure_random_discard_available(state, actor, source, spec)
    }

    fn crew_contribution(&self, frame: &ch::CharacteristicRead<'_>, object: ObjectRef, facts: &CharacteristicFacts) -> Result<i64, Error> {
        let p_frame = np_rules_actions_payment::layers::CharacteristicRead::new(self, frame.state(), frame.catalog());
        np_rules_actions_payment::object_payment::crew_contribution(&p_frame, object, facts)
    }

    fn crew_power_bonus_for_object(&self, frame: &ch::CharacteristicRead<'_>, object: ObjectRef, is_saddle: bool) -> Result<u32, Error> {
        let p_frame = np_rules_actions_payment::layers::CharacteristicRead::new(self, frame.state(), frame.catalog());
        np_rules_actions_payment::object_payment::crew_power_bonus_for_object(&p_frame, object, is_saddle)
    }

    fn validate_crew_tap(&self, frame: &ch::CharacteristicRead<'_>, actor: SeatId, source: ObjectRef, required_power: u32, creatures: &[ObjectRef]) -> Result<i64, Error> {
        let p_frame = np_rules_actions_payment::layers::CharacteristicRead::new(self, frame.state(), frame.catalog());
        np_rules_actions_payment::object_payment::validate_crew_tap(&p_frame, actor, source, required_power, creatures)
    }

    fn validate_saddle_tap(&self, frame: &ch::CharacteristicRead<'_>, actor: SeatId, source: ObjectRef, required_power: u32, creatures: &[ObjectRef]) -> Result<i64, Error> {
        let p_frame = np_rules_actions_payment::layers::CharacteristicRead::new(self, frame.state(), frame.catalog());
        np_rules_actions_payment::object_payment::validate_saddle_tap(&p_frame, actor, source, required_power, creatures)
    }

    fn activation_rule_blocks(&self, read: &ch::CharacteristicRead<'_>, actor: SeatId, source: ObjectRef, is_mana: bool, is_loyalty: bool, is_cycling: bool) -> Result<bool, Error> {
        let t_read = th::CharacteristicRead::new(read.state(), read.catalog(), self);
        np_rules_actions_targets::actions::activation_requirements::activation_rule_blocks(&t_read, actor, source, is_mana, is_loyalty, is_cycling)
    }

    fn extra_boast_permitted(&self, state: &State, catalog: &Catalog, actor: SeatId, card: &Card, ability: &AbilityId, req: &ActivationRequirements) -> Result<bool, Error> {
        np_rules_actions_targets::actions::activation_requirements::extra_boast_permitted(self, state, catalog, actor, card, ability, req)
    }

    fn activation_requirements_hold(&self, state: &State, catalog: &Catalog, actor: SeatId, source: &Card, req: &ActivationRequirements) -> Result<bool, Error> {
        np_rules_actions_targets::actions::activation_requirements::holds(self, state, catalog, actor, source, req)
    }

    fn activation_limits_permit(&self, state: &State, card: &Card, ability: &AbilityId, req: &ActivationRequirements, ctx: Option<ch::PriorityContext>) -> Result<bool, Error> {
        let t_ctx = ctx.map(|c| np_rules_actions_targets::actions::PriorityContext { is_active_player: c.is_active_player, in_main_phase: c.in_main_phase, stack_is_empty: c.stack_is_empty });
        np_rules_actions_targets::actions::activation_requirements::limits_permit(self, state, card, ability, req, t_ctx)
    }

    fn pay_source_counter(&self, state: &mut State, actor: SeatId, source: ObjectRef, ability: &AbilityId, price: Option<SourceCounterCost>) -> Result<Option<PaidCounterCost>, Error> {
        np_rules_actions_targets::actions::activation_requirements::pay_source_counter(self, state, actor, source, ability, price)
    }

    fn active_granted_abilities(&self, read: &ch::CharacteristicRead<'_>, source: ObjectRef) -> Result<Vec<GrantedAbility>, Error> {
        let rt_read = CharacteristicRead::new(self.0.layer_host(), read.state(), read.catalog());
        layers::active_granted_abilities(&rt_read, source)
    }

    fn active_source_abilities_for_intrinsic_mana<'a>(&self, read: &ch::CharacteristicRead<'a>, source: ObjectRef) -> Result<Option<(&'a CardDefinition, &'a [AbilityDefinition])>, Error> {
        let rt_read = CharacteristicRead::new(self.0.layer_host(), read.state(), read.catalog());
        layers::active_source_abilities_for_intrinsic_mana(&rt_read, source)
    }

    fn select_battlefield(&self, state: &State, catalog: &Catalog, query: &ObjectPredicate, context: ch::MatchContext) -> Result<Vec<ObjectRef>, Error> {
        layers::predicates::select_battlefield(self.0.layer_host(), state, catalog, query, MatchContext { controller: context.controller, source: context.source })
    }

    fn read_quantity_wide(&self, state: &State, catalog: &Catalog, quantity: &QueryQuantity, context: ch::MatchContext, stage: ch::ReadStage) -> Result<Option<i64>, Error> {
        layers::read_quantity_wide(self.0.layer_host(), state, catalog, quantity, MatchContext { controller: context.controller, source: context.source }, rt_stage_from_c(stage))
    }

    fn count_controlled_distinct_basic_land_types(&self, state: &State, catalog: &Catalog, controller: SeatId) -> Result<Option<i64>, Error> {
        layers::count_controlled_distinct_basic_land_types(self.0.layer_host(), state, catalog, controller)
    }

    fn attached_untap_prohibited(&self, state: &State, catalog: &Catalog, object: ObjectRef) -> Result<bool, Error> {
        ev_domains::tap::attached_untap_prohibited(state, catalog, self.0.events_domains_host(), object)
    }

    fn commander_identity_life_due(&self, state: &State, catalog: &Catalog, seat: SeatId) -> Result<u32, Error> {
        ev_core::commander_identity_life_due(state, catalog, seat).map_err(Error::from)
    }

    fn damage_source_for_object(&self, state: &State, catalog: &Catalog, reference: ObjectRef) -> Result<Option<np_rules_state_data::events::DamageSource>, Error> {
        ev_occ::occurrences::damage_source_for_object(self.0.events_occurrences_host(), state, catalog, reference).map_err(Error::from)
    }

    fn mana_modes(&self, state: &State, catalog: &Catalog, actor: SeatId, source: ObjectRef, output: &ManaOutput) -> Result<Vec<(ManaModeId, ManaBundle)>, Error> {
        ev_domains::mana_production::mana_modes(state, catalog, self.0.events_domains_host(), actor, source, output)
    }

    fn move_zones_for_cost(&self, state: &mut State, catalog: &Catalog, costs: Vec<(ZoneProposal, DepartureCause, ch::DepartureDemand)>) -> Result<Vec<ZoneArrival>, Error> {
        let converted = costs.into_iter().map(|(p, c, d)| (p, c, c_demand_to_rt(d))).collect();
        ev_zones::events::zone::move_zones_for_cost(self.0.events_zones_host(), state, catalog, converted).map_err(Error::from)
    }

    fn pay_activation_life(&self, state: &mut State, catalog: &Catalog, payer: SeatId, source: ObjectRef, ability: &str, amount: u32) -> Result<EventId, Error> {
        ev_domains::life::pay_activation_life(state, catalog, self.0.events_domains_host(), payer, source, ability, amount).map_err(Error::from)
    }

    fn pay_temporary_activation_tap(&self, state: &mut State, catalog: &Catalog, object: ObjectRef, payer: SeatId, ability: &str) -> Result<EventId, Error> {
        ev_domains::tap::pay_temporary_activation_tap(state, catalog, self.0.events_domains_host(), object, payer, ability).map_err(Error::from)
    }

    fn publish_effect_discard(&self, state: &mut State, catalog: &Catalog, actor: SeatId, owner: SeatId, arrivals: &[ZoneArrival], cause: Option<EventId>) -> Result<Option<EventId>, Error> {
        self.0.events_publish_effect_discard(state, catalog, actor, owner, arrivals, cause).map_err(Error::from)
    }

    fn publish_exerted(&self, state: &mut State, catalog: &Catalog, permanent: ObjectRef, linked_program: &str) -> Result<Option<EventId>, Error> {
        ev_occ::occurrences::publish_exerted(self.0.events_occurrences_host(), state, catalog, permanent, linked_program).map_err(Error::from)
    }

    fn publish_library_result(&self, state: &mut State, catalog: &Catalog, result: ch::CommittedLibraryAction) -> Result<EventId, Error> {
        self.0.events_publish_library_result(state, catalog, result.actor, result.library_owner, result.kind, result.cause).map_err(Error::from)
    }

    fn set_tapped(&self, state: &mut State, reference: ObjectRef, tapped: bool) -> Result<(), Error> {
        state.set_tapped(self.0.state_host(), reference, tapped).map_err(Error::from)
    }

    fn set_mana(&self, state: &mut State, seat: SeatId, mana: ManaPool) -> Result<(), Error> {
        state.set_mana(self.0.state_host(), seat, mana).map_err(Error::from)
    }

    fn add_mana(&self, state: &mut State, seat: SeatId, bundle: ManaPool) -> Result<ManaPool, Error> {
        state.add_mana(seat, bundle).map_err(Error::from)
    }

    fn debit_mana(&self, state: &mut State, seat: SeatId, total: ManaPool, creature_only: ManaPool, snow_unrestricted: ManaPool, snow_creature_only: ManaPool, collect: bool, permits: &dyn Fn(&ManaSpendRestriction) -> bool) -> Result<Vec<SpentManaPortion>, Error> {
        state.debit_mana(self.0.state_host(), seat, total, creature_only, snow_unrestricted, snow_creature_only, collect, permits).map_err(Error::from)
    }

    fn record_mana_lot(&self, state: &mut State, seat: SeatId, lot: ManaSourceLot) -> Result<(), Error> {
        state.record_mana_lot(seat, lot).map_err(Error::from)
    }

    fn bind_mana_production_events(&self, state: &mut State, seat: SeatId, first_new_lot: usize, events: &[EventId]) -> Result<(), Error> {
        state.bind_mana_production_events(self.0.state_host(), seat, first_new_lot, events).map_err(Error::from)
    }

    fn mark_permanent_activation(&self, state: &mut State, source: ObjectRef) -> Result<(), Error> {
        state.mark_permanent_activation(source).map_err(Error::from)
    }

    fn undo_reversible_mana(&self, state: &mut State, seat: SeatId, source: ObjectRef, expected: &ReversibleManaStamp) -> Result<ManaPool, Error> {
        state.undo_reversible_mana(self.0.state_host(), seat, source, expected).map_err(Error::from)
    }

    fn record_activation_use_with_limit(&self, state: &mut State, reference: ObjectRef, ability: &AbilityId, max_uses: u32) -> Result<(), Error> {
        state.record_activation_use_with_limit(reference, ability, max_uses).map(|_| ()).map_err(Error::from)
    }

    fn record_exhaust_activation(&self, state: &mut State, reference: ObjectRef, ability: &AbilityId) -> Result<(), Error> {
        state.record_exhaust_activation(reference, ability).map_err(Error::from)
    }

    fn remove_player_counters(&self, state: &mut State, seat: SeatId, name: &PlayerCounterName, max_amount: u32) -> Result<u32, Error> {
        state.remove_player_counters(seat, name, max_amount).map_err(Error::from)
    }

    fn exert_permanent(&self, state: &mut State, reference: ObjectRef) -> Result<(), Error> {
        state.exert_permanent(reference).map_err(Error::from)
    }

    fn commit_counters_recording_types(&self, state: &mut State, catalog: Option<&Catalog>, legs: Vec<ch::ResolvedCounterLeg>) -> Result<Vec<EventId>, Error> {
        let rt_legs = legs.into_iter().map(|l| ResolvedCounterLeg {
            object: l.object, counter: l.counter, direction: c_counter_dir_to_rt(l.direction), amount: l.amount, cause: l.cause,
        }).collect();
        let prepared = ev_domains::counters::prepare_resolved_counters(state, rt_legs)?;
        let committed = if let Some(cat) = catalog {
            ev_domains::counters::commit_counters_with_catalog(state, cat, self.0.events_domains_host(), prepared)?
        } else {
            ev_domains::counters::commit_counters(state, self.0.events_domains_host(), prepared)?
        };
        Ok(committed.into_iter().map(|c| c.event).collect())
    }

    fn commit_counters_with_catalog(&self, state: &mut State, catalog: &Catalog, legs: Vec<ch::ResolvedCounterLeg>) -> Result<Vec<EventId>, Error> {
        let rt_legs = legs.into_iter().map(|l| ResolvedCounterLeg {
            object: l.object, counter: l.counter, direction: c_counter_dir_to_rt(l.direction), amount: l.amount, cause: l.cause,
        }).collect();
        let prepared = ev_domains::counters::prepare_resolved_counters(state, rt_legs)?;
        Ok(ev_domains::counters::commit_counters_with_catalog(state, catalog, self.0.events_domains_host(), prepared)?.into_iter().map(|c| c.event).collect())
    }

    fn commit_zone_change(&self, state: &mut State, catalog: &Catalog, draft: ch::ZoneDraft) -> Result<Vec<ZoneArrival>, Error> {
        let rt_draft = c_draft_to_rt(draft)?;
        ev_zones::events::zone::commit_zone_change(self.0.events_zones_host(), state, catalog, rt_draft).map_err(Error::from)
    }
}
