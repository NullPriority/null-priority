//! Native priority legality and commitment for casting, land plays and activations.
//!
//! Thin forwarding shim over `np-rules-host-actions::facade` and the three
//! extracted action crates (`np-rules-actions-targets`, `np-rules-actions-payment`,
//! `np-rules-actions-casting`).

#[allow(unused_imports)]
use crate::game::ext_prelude::*;

pub(crate) mod hosts;
use hosts::RuntimeActionsHost;
use np_rules_host_actions::facade;

pub(crate) use self::rules::ActionRuleModesExt;
pub use super::artifacts::cost::PaidCostReceipt;
pub use np_rules_state_data::actions::StackNote;

pub(crate) mod rules {
    pub use np_rules_actions_targets::actions::rules::*;
}

pub(crate) mod targets {
    use super::{facade, RuntimeActionsHost};
    use crate::game::artifacts::{AbilityDefinition, Catalog, TargetRequirement};
    use crate::game::events::Trigger;
    use crate::game::layers::CharacteristicRead;
    use crate::game::state::State;
    use crate::game::wire::{ChoiceSlot, Error, Selection, Target};
    pub use np_rules_actions_targets::actions::targets::{
        TargetContext, matches_damage_history_before, stack_spell_mana_value, target_index,
    };

    pub fn bind_copy_announced_target(r: &TargetRequirement, x: u32) -> TargetRequirement { facade::targets::bind_copy_announced_target(r, x) }
    pub fn target_is_legal(s: &State, c: &Catalog, ctx: TargetContext, r: &TargetRequirement, t: &Target) -> Result<bool, Error> { facade::targets::target_is_legal(&RuntimeActionsHost, s, c, ctx, r, t) }
    pub(crate) fn count_legal_targets(s: &State, c: &Catalog, ctx: TargetContext, r: &TargetRequirement) -> Result<usize, Error> { facade::targets::count_legal_targets(&RuntimeActionsHost, s, c, ctx, r) }
    pub(crate) fn legal_target_candidates(s: &State, c: &Catalog, ctx: TargetContext, r: &TargetRequirement) -> Result<Vec<Target>, Error> { facade::targets::legal_target_candidates(&RuntimeActionsHost, s, c, ctx, r) }
    pub(crate) fn trigger_target_slots(s: &State, c: &Catalog, t: &Trigger, a: &AbilityDefinition) -> Result<Option<Vec<ChoiceSlot>>, Error> { facade::targets::trigger_target_slots(&RuntimeActionsHost, s, c, t, a) }
    pub(crate) fn announced_targets(s: &State, c: &Catalog, ctx: TargetContext, a: &AbilityDefinition, sel: &Selection) -> Result<Vec<Target>, Error> { facade::targets::announced_targets(&RuntimeActionsHost, s, c, ctx, a, sel) }
    pub(crate) fn quoted_x_slots(f: &CharacteristicRead<'_>, ctx: TargetContext, r: &[TargetRequirement], p: &Selection) -> Result<Option<Vec<ChoiceSlot>>, Error> { facade::targets::quoted_x_slots(&RuntimeActionsHost, f.state(), f.catalog(), ctx, r, p) }
}

pub(crate) mod modal_targets {
    use super::{facade, PaymentQuote, RuntimeActionsHost, TargetContext};
    use crate::game::artifacts::cost::{DeclaredAddon, ModeId};
    use crate::game::artifacts::{AbilityDefinition, Catalog, TargetGroup, TargetRequirement};
    use crate::game::events::Trigger;
    use crate::game::layers::CharacteristicRead;
    use crate::game::state::State;
    use crate::game::wire::{ChoiceSlot, Error, Selection, Target};
    use np_rules_actions_targets::actions::grouped_targets::{GroupAnnouncement, GroupQuote};
    pub use np_rules_actions_targets::actions::modal_targets::{
        BoundAbilityBody, DeclaredTriggerTargets, MODE_SLOT, bound_ability_body,
        bound_mode_parts_for_entry, mode_id, mode_slot_parts, mode_target_index,
        offered_modal_branches, record_modes, validate_reflexive_stack_declaration,
        validate_stack_declaration, validate_stack_declaration_with_x,
    };

    pub(crate) fn announced_trigger_declaration(s: &State, c: &Catalog, t: &Trigger, a: &AbilityDefinition, sel: &Selection) -> Result<DeclaredTriggerTargets, Error> { facade::modal_targets::announced_trigger_declaration(&RuntimeActionsHost, s, c, t, a, sel) }
    pub(crate) fn announced_reflexive_trigger_declaration(s: &State, c: &Catalog, t: &Trigger, tg: &[TargetRequirement], g: &[TargetGroup], sel: &Selection) -> Result<DeclaredTriggerTargets, Error> { facade::modal_targets::announced_reflexive_trigger_declaration(&RuntimeActionsHost, s, c, t, tg, g, sel) }
    pub(crate) fn quote_trigger_targets(s: &State, c: &Catalog, t: &Trigger, a: &AbilityDefinition, p: &Selection) -> Result<PaymentQuote, Error> { facade::modal_targets::quote_trigger_targets(&RuntimeActionsHost, s, c, t, a, p) }
    pub(crate) fn quote_reflexive_trigger_targets(s: &State, c: &Catalog, t: &Trigger, tg: &[TargetRequirement], g: &[TargetGroup], p: &Selection) -> Result<PaymentQuote, Error> { facade::modal_targets::quote_reflexive_trigger_targets(&RuntimeActionsHost, s, c, t, tg, g, p) }
    pub(crate) fn reflexive_trigger_target_slots(s: &State, c: &Catalog, t: &Trigger, tg: &[TargetRequirement], g: &[TargetGroup]) -> Result<Option<Vec<ChoiceSlot>>, Error> { facade::modal_targets::reflexive_trigger_target_slots(&RuntimeActionsHost, s, c, t, tg, g) }
    pub(crate) fn modal_quote(s: &State, c: &Catalog, ctx: TargetContext, a: &AbilityDefinition, p: &Selection) -> Result<GroupQuote, Error> { facade::modal_targets::modal_quote(&RuntimeActionsHost, s, c, ctx, a, p) }
    pub(crate) fn modal_quote_with_entwine(s: &State, c: &Catalog, ctx: TargetContext, a: &AbilityDefinition, e: bool, p: &Selection) -> Result<GroupQuote, Error> { facade::modal_targets::modal_quote_with_entwine(&RuntimeActionsHost, s, c, ctx, a, e, p) }
    #[allow(clippy::too_many_arguments)]
    pub(crate) fn declare_ability_targets_with_entwine(s: &State, c: &Catalog, f: &CharacteristicRead<'_>, ctx: TargetContext, a: &AbilityDefinition, ad: &[DeclaredAddon], e: bool, sel: &Selection) -> Result<(Vec<ModeId>, Vec<Target>, Option<GroupAnnouncement>), Error> { facade::modal_targets::declare_ability_targets_with_entwine(&RuntimeActionsHost, s, c, f.state(), f.catalog(), ctx, a, ad, e, sel) }
}

pub(crate) mod grouped_targets {
    use super::{facade, RuntimeActionsHost, TargetContext};
    use crate::game::artifacts::cost::{CostSlotId, DeclaredAddon};
    use crate::game::artifacts::TargetGroup;
    use crate::game::layers::CharacteristicRead;
    use crate::game::wire::{Error, Selection};
    pub use np_rules_actions_targets::actions::grouped_targets::{
        DeclarationSlot, GroupQuote, addon_slot, bound_group, declaration_slot,
        rebind_copy_groups, target_slot, validate_resolution_shared_types,
    };

    pub(crate) fn addon_target_ceiling(f: &CharacteristicRead<'_>, ctx: TargetContext, g: &[TargetGroup], slot: CostSlotId) -> Result<Option<u32>, Error> { facade::grouped_targets::addon_target_ceiling(&RuntimeActionsHost, f.state(), f.catalog(), ctx, g, slot) }
    pub(crate) fn quote_groups(f: &CharacteristicRead<'_>, ctx: TargetContext, x: Option<u32>, g: &[TargetGroup], ad: &[DeclaredAddon], p: &Selection) -> Result<GroupQuote, Error> { facade::grouped_targets::quote_groups(&RuntimeActionsHost, f.state(), f.catalog(), ctx, x, g, ad, p) }
}

pub(crate) mod declaration {
    use super::{cast_costs::CastQuote, facade, funding::FundingGroup, RuntimeActionsHost};
    use crate::game::artifacts::Catalog;
    use crate::game::state::{Player, State};
    use crate::game::wire::Error;
    pub use np_rules_actions_targets::actions::declaration::{
        BARGAIN_SLOT, BUYBACK_SLOT, ENTWINE_SLOT, KICKER_SLOT, X_SLOT, buyback_slot,
        is_bargain_slot, is_casualty_slot, is_conspire_slot, numeric_slot, offers_paid_kicker,
        read_bargain_sacrifice, read_buyback, validate_x_limit, Terms,
    };

    pub(crate) fn addon_bound(s: &State, q: &CastQuote<'_>, p: &Player, c: &Catalog, f: &[FundingGroup], t: Terms, ceil: Option<u32>) -> Result<u32, Error> { facade::declaration::addon_bound(&RuntimeActionsHost, s, q, p, c, f, t, ceil) }
}

pub(crate) mod activation_requirements {
    pub use np_rules_actions_targets::actions::activation_requirements::*;
}

pub(crate) mod payment {
    pub use np_rules_actions_payment::payment::{
        MANA_SOURCES, PAYMENT, PaymentPlan, PaymentQuote, PaymentWindow, Price, QuoteDomainUpdate,
        QuotedManaPrice, QuotedSlotDomain,
    };
}

pub(crate) mod resources {
    pub use np_rules_actions_payment::resources::{Funds, ScopedSpend, SpendContext, SpendScope};
}

pub(crate) mod convoke { pub use np_rules_actions_payment::convoke::*; }
pub(crate) mod offering { pub use np_rules_actions_payment::offering::*; }

pub(crate) mod colored_life {
    use super::{facade, RuntimeActionsHost};
    use crate::game::artifacts::Catalog;
    use crate::game::events::EventError;
    use crate::game::state::State;
    pub use np_rules_actions_payment::colored_life::{Authority, Plan, is_slot, payable, slots};

    pub(crate) fn validate_history(s: &State, c: &Catalog) -> Result<(), EventError> { facade::colored_life::validate_history(&RuntimeActionsHost, s, c) }
}

pub(crate) mod printed_symbol {
    use super::{facade, RuntimeActionsHost};
    use crate::game::artifacts::cost::PrintedSymbolPayment;
    use crate::game::artifacts::{AbilityId, Catalog};
    use crate::game::events::{EventError, EventId};
    use crate::game::state::{ObjectRef, SeatId, State};
    use crate::game::wire::Error;
    pub use np_rules_actions_payment::printed_symbol::{
        SLOT, branches, life_cost, matches_offer, slot, validate_receipt,
    };

    pub(crate) fn validate_history(s: &State, c: &Catalog) -> Result<(), EventError> { facade::printed_symbol::validate_history(s, c) }
    #[allow(clippy::too_many_arguments)]
    pub(crate) fn commit(s: &mut State, c: &Catalog, a: SeatId, sp: ObjectRef, ab: &AbilityId, ar: EventId, sym: PrintedSymbolPayment) -> Result<(), Error> { facade::printed_symbol::commit(&RuntimeActionsHost, s, c, a, sp, ab, ar, sym) }
}

pub(crate) mod funding {
    use super::{facade, RuntimeActionsHost};
    use crate::game::artifacts::Catalog;
    use crate::game::layers::CharacteristicRead;
    use crate::game::state::{Player, State};
    use crate::game::wire::Error;
    pub use np_rules_actions_payment::funding::{FundingGroup, FundingStep, upper_pool};

    pub(crate) fn discover(s: &State, c: &Catalog, p: &Player) -> Result<Vec<FundingGroup>, Error> { facade::funding::discover(&RuntimeActionsHost, s, c, p) }
    pub(crate) fn discover_in(f: &CharacteristicRead<'_>, p: &Player) -> Result<Vec<FundingGroup>, Error> { facade::funding::discover_in(&RuntimeActionsHost, f.state(), f.catalog(), p) }
}

pub(crate) mod cast_costs {
    use super::{facade, PriorityContext, RuntimeActionsHost};
    use crate::game::artifacts::{CardDefinition, Catalog};
    use crate::game::scheduler::child_cast::ChildMana;
    use crate::game::state::{Card, Player, State};
    use crate::game::wire::{Error, Offer, Target};
    pub use np_rules_actions_payment::cast_costs::{
        BuybackPrice, CastQuote, buyback_price, escape_candidate_is_valid,
        has_commander_flashback, spell_default_destination, validate_escape_graveyard_cost,
    };

    #[allow(clippy::too_many_arguments)]
    pub(crate) fn quotes_for_window<'a>(s: &State, c: &'a Catalog, p: &Player, ctx: PriorityContext, cd: &Card, pr: &'a CardDefinition, t: &[Target], r: Option<ChildMana>) -> Result<Vec<CastQuote<'a>>, Error> { facade::cast_costs::quotes_for_window(&RuntimeActionsHost, s, c, p, ctx, cd, pr, t, r) }
    pub(crate) fn offered_quote<'a>(s: &State, c: &'a Catalog, p: &Player, ctx: PriorityContext, cd: &Card, ab: &str, o: &Offer) -> Result<Option<CastQuote<'a>>, Error> { facade::cast_costs::offered_quote(&RuntimeActionsHost, s, c, p, ctx, cd, ab, o) }
}

pub(crate) mod object_payment {
    use super::{declaration::Terms, facade, RuntimeActionsHost};
    use crate::game::artifacts::cost::{CostDeclaration, CostPaymentModifier, CostSlotId, CostSpec, PaidObjectCost};
    use crate::game::artifacts::{AbilityDefinition, Catalog, ManaColor};
    use crate::game::events::{DepartureDemand, EventId};
    use crate::game::layers::CharacteristicRead;
    use crate::game::state::{ObjectRef, SeatId, State};
    use crate::game::wire::{ChoiceSlot, Error, Selection};
    pub use np_rules_actions_payment::object_payment::{
        CONVOKE_SLOT, DELVE_SLOT, IMPROVISE_SLOT, LifeCostOrigin, ModifierPaymentDeclaration,
        additional_mana, ensure_random_discard_available, is_modifier_slot, is_slot,
        sacrifice_or_mana, slot_name,
    };

    pub(crate) fn offer_slots(f: &CharacteristicRead<'_>, a: SeatId, src: ObjectRef, spec: &CostSpec) -> Result<Option<Vec<ChoiceSlot>>, Error> { facade::object_payment::offer_slots(&RuntimeActionsHost, f.state(), f.catalog(), a, src, spec) }
    pub(crate) fn offer_kicker_object(f: &CharacteristicRead<'_>, a: SeatId, src: ObjectRef, cost: &CostSpec) -> Result<Option<ChoiceSlot>, Error> { facade::object_payment::offer_kicker_object(&RuntimeActionsHost, f.state(), f.catalog(), a, src, cost) }
    pub(crate) fn squad_discard_slot(f: &CharacteristicRead<'_>, a: SeatId, src: ObjectRef, slot: CostSlotId) -> Result<ChoiceSlot, Error> { facade::object_payment::squad_discard_slot(&RuntimeActionsHost, f.state(), f.catalog(), a, src, slot) }
    #[allow(clippy::too_many_arguments)]
    pub(crate) fn declare_modifier_payments(f: &CharacteristicRead<'_>, a: SeatId, src: ObjectRef, m: &[CostPaymentModifier], cv: Vec<(ObjectRef, Option<ManaColor>)>, dv: Vec<ObjectRef>, im: Vec<ObjectRef>) -> Result<ModifierPaymentDeclaration, Error> { facade::object_payment::declare_modifier_payments(&RuntimeActionsHost, f.state(), f.catalog(), a, src, m, cv, dv, im) }
    #[allow(clippy::too_many_arguments)]
    pub(crate) fn declare_with_life_origin(f: &CharacteristicRead<'_>, a: SeatId, src: ObjectRef, spec: Option<&CostSpec>, sel: &Selection, t: Terms, o: LifeCostOrigin<'_>) -> Result<CostDeclaration, Error> { facade::object_payment::declare_with_life_origin(&RuntimeActionsHost, f.state(), f.catalog(), a, src, spec, sel, t, o) }
    #[allow(clippy::too_many_arguments)]
    pub(crate) fn commit(s: &mut State, c: &Catalog, a: SeatId, src: ObjectRef, ab: &AbilityDefinition, d: &CostDeclaration, sd: DepartureDemand) -> Result<Vec<PaidObjectCost>, Error> {
        facade::object_payment::commit(&RuntimeActionsHost, s, c, a, src, ab, d, np_rules_actions_payment::events::DepartureDemand {
            effective: sd.effective, offering_cost: sd.offering_cost, damage: sd.damage, attachments: sd.attachments,
            attack_declaration: sd.attack_declaration, quantities: sd.quantities, counters: sd.counters, modified: sd.modified, attacking: sd.attacking,
        })
    }
    #[allow(clippy::too_many_arguments)]
    pub(crate) fn commit_modifier_payments(s: &mut State, c: &Catalog, a: SeatId, src: ObjectRef, ab: &str, m: &[CostPaymentModifier], ds: CostSlotId, p: &ModifierPaymentDeclaration) -> Result<Vec<PaidObjectCost>, Error> { facade::object_payment::commit_modifier_payments(&RuntimeActionsHost, s, c, a, src, ab, m, ds, p) }
    #[allow(clippy::too_many_arguments)]
    pub(crate) fn commit_life_payments(s: &mut State, c: &Catalog, a: SeatId, src: ObjectRef, ab: &AbilityDefinition, d: &CostDeclaration, ca: Option<EventId>) -> Result<Vec<EventId>, Error> { facade::object_payment::commit_life_payments(&RuntimeActionsHost, s, c, a, src, ab, d, ca) }
    #[cfg(test)]
    pub(crate) fn validate_crew_tap(f: &CharacteristicRead<'_>, a: SeatId, src: ObjectRef, rp: u32, cr: &[ObjectRef]) -> Result<i64, Error> { facade::object_payment::validate_crew_tap(&RuntimeActionsHost, f.state(), f.catalog(), a, src, rp, cr) }
    #[cfg(test)]
    pub(crate) fn validate_saddle_tap(f: &CharacteristicRead<'_>, a: SeatId, src: ObjectRef, rp: u32, cr: &[ObjectRef]) -> Result<i64, Error> { facade::object_payment::validate_saddle_tap(&RuntimeActionsHost, f.state(), f.catalog(), a, src, rp, cr) }
}

pub(crate) mod resolution_payment {
    use super::{facade, PaymentQuote, RuntimeActionsHost};
    use crate::game::artifacts::Catalog;
    use crate::game::state::{SeatId, State};
    use crate::game::wire::{ChoiceSlot, Error, Selection, Target};
    pub use np_rules_actions_payment::resolution_payment::{
        PreparedWard, ResolutionManaRequest, ResolutionPaymentAnswer, WardPaymentAnswer,
        WardPaymentCost, WardPaymentOffer, WardPaymentRequest, WardResolutionOutcome,
    };

    pub(crate) fn resolution_mana_slots(s: &State, c: &Catalog, r: &ResolutionManaRequest) -> Result<Vec<ChoiceSlot>, Error> { facade::resolution_payment::resolution_mana_slots(&RuntimeActionsHost, s, c, r) }
    pub(crate) fn resolution_mana_quote(s: &State, c: &Catalog, r: &ResolutionManaRequest, p: &Selection) -> Result<PaymentQuote, Error> { facade::resolution_payment::resolution_mana_quote(&RuntimeActionsHost, s, c, r, p) }
    pub(crate) fn commit_resolution_mana(s: &mut State, c: &Catalog, r: &ResolutionManaRequest, sel: &Selection) -> Result<ResolutionPaymentAnswer, Error> { facade::resolution_payment::commit_resolution_mana(&RuntimeActionsHost, s, c, r, sel) }
    pub(crate) fn prepare_ward_triggers(s: &State, c: &Catalog, a: SeatId, t: &[Target]) -> Result<Vec<PreparedWard>, Error> { facade::resolution_payment::prepare_ward_triggers(&RuntimeActionsHost, s, c, a, t) }
    pub(crate) fn open_ward_payment(s: &State, c: &Catalog, r: &WardPaymentRequest) -> Result<WardPaymentOffer, Error> { facade::resolution_payment::open_ward_payment(&RuntimeActionsHost, s, c, r) }
    pub(crate) fn quote_ward_payment(s: &State, c: &Catalog, r: &WardPaymentRequest, p: &Selection) -> Result<PaymentQuote, Error> { facade::resolution_payment::quote_ward_payment(&RuntimeActionsHost, s, c, r, p) }
    pub(crate) fn submit_ward_payment(s: &mut State, c: &Catalog, r: &WardPaymentRequest, sel: &Selection) -> Result<WardResolutionOutcome, Error> { facade::resolution_payment::submit_ward_payment(&RuntimeActionsHost, s, c, r, sel) }
}

pub(crate) mod splice {
    use super::{facade, RuntimeActionsHost};
    use crate::game::artifacts::{CardDefinition, Catalog};
    use crate::game::layers::CharacteristicRead;
    use crate::game::state::{FaceState, ObjectRef, SeatId, State};
    use crate::game::wire::{Error, Selection};
    pub use np_rules_actions_payment::splice::{DeclaredSplicePlan as SplicePlan, splice_body, validate_paid_splice};

    #[allow(clippy::too_many_arguments)]
    pub(crate) fn declare_splice(f: &CharacteristicRead<'_>, a: SeatId, hs: ObjectRef, hd: &CardDefinition, face: FaceState, sel: &Selection, done: bool) -> Result<SplicePlan, Error> { facade::splice::declare_splice(&RuntimeActionsHost, f.state(), f.catalog(), a, hs, hd, face, sel, done) }
    pub(crate) fn commit_splice_costs(s: &mut State, c: &Catalog, a: SeatId, hs: ObjectRef, ab: &str, p: &SplicePlan) -> Result<(), Error> { facade::splice::commit_splice_costs(&RuntimeActionsHost, s, c, a, hs, ab, p) }
}

pub(crate) mod activation {
    use super::{ActionOutcome, facade, funding::FundingGroup, payment::PaymentPlan, PaymentQuote, PriorityContext, RuntimeActionsHost};
    use crate::game::artifacts::activation::ActivationSpec;
    use crate::game::artifacts::{AbilityDefinition, AbilityId, Catalog};
    use crate::game::layers::CharacteristicRead;
    use crate::game::state::{Card, ObjectRef, Player, SeatId, State};
    use crate::game::wire::{ChoiceSlot, Error, Offer, Selection};
    use np_rules_actions_casting::activation::CommittedManaPayment;
    pub use np_rules_actions_casting::activation::{
        OUTPUT_SLOT, WATERBEND_SLOT, apply_global_activation_cost_modifiers,
        can_ignore_ordinary_mana, creature_can_attack_or_use_tap, intrinsic_mana_ability_id,
        is_crew_slot, is_saddle_slot, is_storage_slot, is_temporary_black_mana_ability,
        validate_paid_activation_price,
    };

    pub(crate) fn synthesized_intrinsic_mana_abilities(f: &CharacteristicRead<'_>, cd: &Card) -> Result<Vec<AbilityDefinition>, Error> { facade::activation::synthesized_intrinsic_mana_abilities(&RuntimeActionsHost, f.state(), f.catalog(), cd) }
    pub(crate) fn synthesized_intrinsic_mana_ability(f: &CharacteristicRead<'_>, cd: &Card, ab: &str) -> Result<Option<AbilityDefinition>, Error> { facade::activation::synthesized_intrinsic_mana_ability(&RuntimeActionsHost, f.state(), f.catalog(), cd, ab) }
    pub(crate) fn undo_source(s: &State, c: &Catalog, a: SeatId) -> Result<Option<ObjectRef>, Error> { facade::activation::undo_source(&RuntimeActionsHost, s, c, a) }
    pub(crate) fn undo(s: &mut State, c: &Catalog, a: SeatId, src: ObjectRef) -> Result<ActionOutcome, Error> { facade::activation::undo(&RuntimeActionsHost, s, c, a, src) }
    pub(crate) fn available(s: &State, c: &Catalog, p: &Player, cd: &Card, sp: &ActivationSpec, ab: &AbilityId, ctx: Option<PriorityContext>) -> Result<bool, Error> { facade::activation::available(&RuntimeActionsHost, s, c, p, cd, sp, ab, ctx) }
    pub(crate) fn offer_choices(f: &CharacteristicRead<'_>, p: &Player, ctx: PriorityContext, cd: &Card, ab: &AbilityDefinition, fu: &[FundingGroup]) -> Result<Option<Vec<ChoiceSlot>>, Error> { facade::activation::offer_choices(&RuntimeActionsHost, f.state(), f.catalog(), p, ctx, cd, ab, fu) }
    #[allow(clippy::too_many_arguments)]
    pub(crate) fn activate(s: &mut State, c: &Catalog, a: SeatId, ctx: PriorityContext, src: ObjectRef, ab: &AbilityId, sel: &Selection) -> Result<ActionOutcome, Error> { facade::activation::activate(&RuntimeActionsHost, s, c, a, ctx, src, ab, sel) }
    pub(crate) fn commit_payment_with_receipt(s: &mut State, c: &Catalog, a: SeatId, p: PaymentPlan) -> Result<CommittedManaPayment, Error> { facade::activation::commit_payment_with_receipt(&RuntimeActionsHost, s, c, a, p) }
    #[allow(clippy::too_many_arguments)]
    pub(crate) fn quote_stack_payment(s: &State, p: &Player, c: &Catalog, cd: &Card, sp: &ActivationSpec, fu: &[FundingGroup], o: &Offer, px: &Selection, req: Vec<ChoiceSlot>, done: bool) -> Result<PaymentQuote, Error> { facade::activation::quote_stack_payment(&RuntimeActionsHost, s, p, c, cd, sp, fu, o, px, req, done) }
}

pub(crate) mod cast_offers {
    use super::{facade, funding::FundingGroup, PriorityContext, RuntimeActionsHost};
    use crate::game::artifacts::{CardDefinition, Catalog};
    use crate::game::layers::CharacteristicRead;
    use crate::game::scheduler::child_cast::ChildMana;
    use crate::game::state::{Card, Player, State};
    use crate::game::wire::{Error, Offer};

    #[allow(clippy::too_many_arguments)]
    pub(super) fn append_cast_offers(s: &State, c: &Catalog, p: &Player, ctx: PriorityContext, cd: &Card, pr: &CardDefinition, f: &CharacteristicRead<'_>, fu: &[FundingGroup], r: Option<ChildMana>, o: &mut Vec<Offer>) -> Result<(), Error> { facade::cast_offers::append_cast_offers(&RuntimeActionsHost, s, c, p, ctx, cd, pr, f.state(), f.catalog(), fu, r, o) }
}

pub(crate) mod cast_paths {
    use super::{facade, PriorityContext, RuntimeActionsHost};
    use crate::game::artifacts::{AbilityDefinition, CardDefinition, Catalog};
    use crate::game::scheduler::StackEntry;
    use crate::game::state::{Card, SeatId, State, Zone};
    use crate::game::wire::Error;
    pub use np_rules_actions_casting::cast_paths::{
        OfferedCastRoute, OriginAuthority, has_route_bound_life_price, offered_cast_route,
        paid_mana_counter_prohibition, printed_counter_prohibition, sealed_counter_prohibition,
        spell_mana_spent, spell_treasure_mana_spent,
    };

    pub(crate) fn validate_cast_method_receipt(s: &State, c: &Catalog, e: &StackEntry, a: &AbilityDefinition, o: Zone) -> Result<(), Error> { facade::cast_paths::validate_cast_method_receipt(&RuntimeActionsHost, s, c, e, a, o) }
    pub(crate) fn suspend_hand_opportunity(s: &State, c: &Catalog, a: SeatId, ctx: PriorityContext, cd: &Card, d: &CardDefinition) -> Result<bool, Error> { facade::cast_paths::suspend_hand_opportunity(&RuntimeActionsHost, s, c, a, ctx, cd, d) }
}

pub(crate) mod child_cast {
    use super::{ActionOutcome, facade, PriorityContext, RuntimeActionsHost};
    use crate::game::artifacts::Catalog;
    use crate::game::scheduler::child_cast::{ChildMana, ChildQuote};
    use crate::game::state::{ObjectRef, SeatId, State};
    use crate::game::wire::{Error, Offer};
    pub use np_rules_actions_casting::child_cast::{
        Proposal, matches_runestone_symbol, resolution_paid_spell_faces, resolution_spell_faces,
        runestone_symbols, selected, supports_declarations, supports_miracle_declarations,
    };

    pub(crate) fn propose(s: &State, c: &Catalog, a: SeatId, src: ObjectRef, ctx: PriorityContext, lim: u32) -> Result<Option<Proposal>, Error> { facade::child_cast::propose(&RuntimeActionsHost, s, c, a, src, ctx, lim) }
    pub(crate) fn declared_offer(s: &State, c: &Catalog, a: SeatId, src: ObjectRef, ctx: PriorityContext, lim: u32, m: ChildMana) -> Result<Option<Offer>, Error> { facade::child_cast::declared_offer(&RuntimeActionsHost, s, c, a, src, ctx, lim, m) }
    pub(crate) fn commit(s: &mut State, c: &Catalog, a: SeatId, ctx: PriorityContext, p: &Proposal, ch: &ChildQuote) -> Result<ActionOutcome, Error> { facade::child_cast::commit(&RuntimeActionsHost, s, c, a, ctx, p, ch) }
}

pub(crate) mod disguise {
    use super::{facade, RuntimeActionsHost};
    use crate::game::artifacts::Catalog;
    use crate::game::events::EventId;
    use crate::game::state::{ManaPool, ObjectRef, SeatId, State, StateError};
    use crate::game::wire::Error;
    use np_rules_state_data::layers::CharacteristicFacts;
    pub use np_rules_actions_casting::disguise::{PROGRAM, arrival, is_disguised_spell, spell_program, turn_price};

    #[allow(clippy::too_many_arguments)]
    pub(crate) fn validate_turn_receipt(s: &State, c: &Catalog, e: EventId, p: ObjectRef, ctrl: SeatId, f: &CharacteristicFacts, sp: &ManaPool) -> bool { facade::disguise::validate_turn_receipt(&RuntimeActionsHost, s, c, e, p, ctrl, f, sp) }
    pub(crate) fn reveal_current(s: &mut State, seats: Option<&[SeatId]>) -> Result<(), Error> { facade::disguise::reveal_current(&RuntimeActionsHost, s, seats) }
    pub(crate) fn validate_reveals(s: &State, c: &Catalog) -> Result<(), StateError> { facade::disguise::validate_reveals(&RuntimeActionsHost, s, c) }
}

pub(crate) mod exile_for_later {
    use super::{ActionOutcome, facade, funding::FundingGroup, PaymentQuote, PriorityContext, RuntimeActionsHost};
    use crate::game::artifacts::{CardDefinition, Catalog};
    use crate::game::state::{Card, ObjectRef, Player, SeatId, State, StateError};
    use crate::game::wire::{Error, ExileForLaterKind, Offer, Selection};
    pub use np_rules_actions_casting::exile_for_later::validate_suspend_action;

    pub(crate) fn validate_hand_special_exiles(s: &State, c: &Catalog) -> Result<(), StateError> { facade::exile_for_later::validate_hand_special_exiles(&RuntimeActionsHost, s, c) }
    #[allow(clippy::too_many_arguments)]
    pub(super) fn add_offers(s: &State, c: &Catalog, p: &Player, ctx: PriorityContext, cd: &Card, pr: &CardDefinition, fu: &[FundingGroup], o: &mut Vec<Offer>) -> Result<(), Error> { facade::exile_for_later::add_offers(&RuntimeActionsHost, s, c, p, ctx, cd, pr, fu, o) }
    #[allow(clippy::too_many_arguments)]
    pub(super) fn quote(s: &State, c: &Catalog, p: &Player, ctx: PriorityContext, src: ObjectRef, d: ExileForLaterKind, o: &Offer, px: &Selection) -> Result<PaymentQuote, Error> { facade::exile_for_later::quote(&RuntimeActionsHost, s, c, p, ctx, src, d, o, px) }
    #[allow(clippy::too_many_arguments)]
    pub(super) fn commit(s: &mut State, c: &Catalog, a: SeatId, ctx: PriorityContext, src: ObjectRef, d: ExileForLaterKind, sel: &Selection) -> Result<ActionOutcome, Error> { facade::exile_for_later::commit(&RuntimeActionsHost, s, c, a, ctx, src, d, sel) }
}

pub(crate) mod fixed_alternate {
    use super::{cast_costs::CastQuote, facade, RuntimeActionsHost};
    use crate::game::artifacts::cast_permissions::{AlternativeCastCondition, FixedAlternatePayment};
    use crate::game::artifacts::{CardDefinition, Catalog};
    use crate::game::layers::CharacteristicFacts;
    use crate::game::state::{SeatId, State};
    use crate::game::wire::Error;

    pub(super) fn quote_payment<'a>(pr: &'a CardDefinition, q: &CastQuote<'_>) -> Option<&'a FixedAlternatePayment> { facade::fixed_alternate::quote_payment(pr, q) }
    pub(super) fn prepare_land(s: &State, c: &Catalog, a: SeatId, cond: &AlternativeCastCondition) -> Result<Option<CharacteristicFacts>, Error> { facade::fixed_alternate::prepare_land(&RuntimeActionsHost, s, c, a, cond) }
}

pub(crate) mod graveyard_flashback {
    use super::{facade, RuntimeActionsHost};
    use crate::game::artifacts::Catalog;
    use crate::game::events::EventError;
    use crate::game::scheduler::StackEntry;
    use crate::game::state::{ObjectRef, State};
    use crate::game::wire::Error;
    pub use np_rules_actions_casting::graveyard_flashback::disclosed_modes;

    pub(crate) fn validate_history(s: &State, c: &Catalog) -> Result<(), EventError> { facade::graveyard_flashback::validate_history(&RuntimeActionsHost, s, c) }
    pub(crate) fn publish(s: &mut State, c: &Catalog, e: &StackEntry, ch: Option<ObjectRef>) -> Result<bool, Error> { facade::graveyard_flashback::publish(&RuntimeActionsHost, s, c, e, ch) }
    pub(crate) fn expire(s: &mut State) -> Result<(), Error> { facade::graveyard_flashback::expire(&RuntimeActionsHost, s) }
}

pub(crate) mod harmonize {
    use super::{facade, funding::FundingGroup};
    use std::borrow::Cow;
    pub use np_rules_actions_casting::harmonize::{Choice, priced_spell, record_price_lock};

    pub(super) fn funding_for<'a>(g: &'a [FundingGroup], ch: Option<np_rules_actions_payment::host::HarmonizeChoice>) -> Cow<'a, [FundingGroup]> { facade::harmonize::funding_for(g, ch) }
}

pub(crate) mod land_entry {
    use super::{facade, PriorityContext, RuntimeActionsHost};
    use crate::game::artifacts::{CardDefinition, Catalog};
    use crate::game::events::{EventKind, ZoneDraft, ZoneProgress};
    use crate::game::state::{Card, ObjectRef, Player, SeatId, State};
    use crate::game::wire::Error;
    pub use np_rules_actions_casting::land_entry::{LandAnnouncement, PendingLandPlay};

    pub(super) fn prepare_land_play(s: &State, c: &Catalog, a: SeatId, ctx: PriorityContext, src: ObjectRef) -> Result<(LandAnnouncement, ZoneProgress), Error> { facade::land_entry::prepare_land_play(&RuntimeActionsHost, s, c, a, ctx, src) }
    pub(crate) fn commit_land_play(s: &mut State, c: &Catalog, ctx: PriorityContext, ann: LandAnnouncement, r: ZoneDraft) -> Result<EventKind, Error> { facade::land_entry::commit_land_play(&RuntimeActionsHost, s, c, ctx, ann, r) }
    pub(super) fn eligible_land_play_with_catalog(s: &State, c: &Catalog, p: &Player, ctx: PriorityContext, cd: &Card, pr: &CardDefinition) -> Result<Option<LandAnnouncement>, Error> { facade::land_entry::eligible_land_play_with_catalog(&RuntimeActionsHost, s, c, p, ctx, cd, pr) }
}

pub(crate) mod library_top_life {
    use super::{facade, RuntimeActionsHost};
    use crate::game::artifacts::Catalog;
    use crate::game::state::{FaceState, ObjectRef, SeatId, State};
    use crate::game::wire::Error;
    pub use np_rules_actions_casting::library_top_life::Authorization as Authorized;

    pub(super) fn authorize(s: &mut State, c: &Catalog, a: SeatId, src: ObjectRef, face: FaceState) -> Result<Authorized, Error> { facade::library_top_life::authorize(&RuntimeActionsHost, s, c, a, src, face) }
    pub(super) fn pay(s: &mut State, c: &Catalog, a: SeatId, auth: Authorized) -> Result<(), Error> { facade::library_top_life::pay(&RuntimeActionsHost, s, c, a, auth) }
}

pub(crate) mod ninjutsu {
    use super::facade;
    use crate::game::artifacts::{AbilityDefinition, Catalog};
    use crate::game::artifacts::cost::PaidCostReceipt;
    use crate::game::events::EventId;
    use crate::game::scheduler::StackEntry;
    use crate::game::state::State;
    use crate::game::wire::Error;
    use np_rules_actions_payment::host::PaidUnblockedDeparture;

    #[allow(clippy::too_many_arguments)]
    pub(crate) fn validate_paid_ninjutsu_return(host: &np_rules_host_actions::ActionsAdapter<super::hosts::RuntimeActionsCallbacks>, s: &State, c: &Catalog, e: &StackEntry, ab: &AbilityDefinition, p: &PaidCostReceipt, id: EventId) -> Result<Option<PaidUnblockedDeparture>, Error> { facade::ninjutsu::validate_paid_ninjutsu_return(host, s, c, e, ab, p, id) }
    pub(crate) fn execute_ninjutsu_entry(s: &mut State, c: &Catalog, e: &StackEntry) -> Result<bool, Error> { facade::ninjutsu::execute_ninjutsu_entry(&super::RuntimeActionsHost, s, c, e) }
}

pub(crate) mod prepared_cast {
    use super::{facade, RuntimeActionsHost};
    use crate::game::artifacts::{Catalog, ManaColor};
    use crate::game::events::EventId;
    use crate::game::state::{ObjectRef, SeatId, State};
    use crate::game::wire::Error;
    pub use np_rules_actions_casting::prepared_cast::{has_binding, hybrid_colors};

    pub(super) fn target_preview(s: &State, c: &Catalog, a: SeatId, src: ObjectRef) -> Result<(State, ObjectRef), Error> { facade::prepared_cast::target_preview(&RuntimeActionsHost, s, c, a, src) }
    #[allow(clippy::too_many_arguments)]
    pub(super) fn make_stack_copy(s: &mut State, c: &Catalog, a: SeatId, src: ObjectRef, ab: &str, pt: u64, h: Option<ManaColor>, f: [u32; 6]) -> Result<(ObjectRef, EventId), Error> { facade::prepared_cast::make_stack_copy(&RuntimeActionsHost, s, c, a, src, ab, pt, h, f) }
}

pub(crate) mod rooms {
    use super::{ActionOutcome, facade, funding::FundingGroup, PaymentQuote, PriorityContext, RuntimeActionsHost};
    use crate::game::artifacts::Catalog;
    use crate::game::state::{ObjectRef, Player, RoomDoor, SeatId, State};
    use crate::game::wire::{Error, Offer, Selection};

    pub(super) fn append_offers(s: &State, c: &Catalog, p: &Player, ctx: PriorityContext, fu: &[FundingGroup], o: &mut Vec<Offer>) -> Result<(), Error> { facade::rooms::append_offers(&RuntimeActionsHost, s, c, p, ctx, fu, o) }
    #[allow(clippy::too_many_arguments)]
    pub(super) fn quote(s: &State, c: &Catalog, p: &Player, ctx: PriorityContext, src: ObjectRef, d: RoomDoor, o: &Offer, px: &Selection) -> Result<PaymentQuote, Error> { facade::rooms::quote(&RuntimeActionsHost, s, c, p, ctx, src, d, o, px) }
    #[allow(clippy::too_many_arguments)]
    pub(super) fn unlock(s: &mut State, c: &Catalog, a: SeatId, ctx: PriorityContext, src: ObjectRef, d: RoomDoor, sel: &Selection) -> Result<ActionOutcome, Error> { facade::rooms::unlock(&RuntimeActionsHost, s, c, a, ctx, src, d, sel) }
}

pub(crate) mod sneak {
    use super::{facade, RuntimeActionsHost};
    use crate::game::scheduler::StackEntry;
    use crate::game::state::State;
    use crate::game::wire::Error;
    pub use np_rules_actions_casting::sneak::{is_cast, resolution_options};

    pub(crate) fn proof(s: &State, e: &StackEntry) -> Result<Option<np_rules_actions_casting::host::PaidUnblockedDeparture>, Error> { facade::sneak::proof(&RuntimeActionsHost, s, e) }
}

// Re-exports preserving exact crate::game::actions::* surface
pub(crate) use activation::{can_ignore_ordinary_mana, creature_can_attack_or_use_tap, validate_paid_activation_price};
pub(crate) use cast_costs::{buyback_price, offered_quote, spell_default_destination};
pub use cast_paths::{OfferedCastRoute, offered_cast_route, spell_mana_spent, spell_treasure_mana_spent};
pub(crate) use cast_paths::{has_route_bound_life_price, paid_mana_counter_prohibition, sealed_counter_prohibition, suspend_hand_opportunity, validate_cast_method_receipt};
pub use declaration::offers_paid_kicker;
pub(crate) use exile_for_later::{validate_hand_special_exiles, validate_suspend_action};
pub(crate) use grouped_targets::{rebind_copy_groups, validate_resolution_shared_types};
pub use grouped_targets::{DeclarationSlot, bound_group, declaration_slot};
pub(crate) use land_entry::{LandAnnouncement, PendingLandPlay, commit_land_play};
pub(crate) use modal_targets::{
    BoundAbilityBody, DeclaredTriggerTargets, announced_reflexive_trigger_declaration,
    announced_trigger_declaration, bound_ability_body, bound_mode_parts_for_entry,
    quote_reflexive_trigger_targets, quote_trigger_targets, reflexive_trigger_target_slots,
    validate_reflexive_stack_declaration, validate_stack_declaration, validate_stack_declaration_with_x,
};
pub use modal_targets::{mode_id, mode_target_index, offered_modal_branches};
pub(crate) use object_payment::sacrifice_or_mana as supported_sacrifice_or_mana;
pub use payment::{PaymentQuote, QuoteDomainUpdate, QuotedManaPrice, QuotedSlotDomain};
pub(crate) use resolution_payment::{
    PreparedWard, ResolutionManaRequest, ResolutionPaymentAnswer, WardPaymentAnswer,
    WardPaymentOffer, WardPaymentRequest, WardResolutionOutcome, commit_resolution_mana,
    open_ward_payment, prepare_ward_triggers, quote_ward_payment, resolution_mana_quote,
    resolution_mana_slots, submit_ward_payment,
};
pub use resolution_payment::WardPaymentCost;
pub use rules::{ActionRuleModes, AnnouncementTiming, CastSourcePlacement, LegendarySorceryRule};
pub use targets::{TargetContext, target_index, target_is_legal};
pub(crate) use targets::{
    announced_targets, bind_copy_announced_target, count_legal_targets, legal_target_candidates,
    matches_damage_history_before, stack_spell_mana_value, trigger_target_slots,
};

use super::artifacts::{Catalog, TargetRequirement};
use super::scheduler::ProvisionalCast;
use super::state::{SeatId, State};
use super::wire::{Error, Offer, Selection, Target};

pub use np_rules_actions_targets::actions::{ActionAdvice, PriorityContext};
pub type ActionOutcome = np_rules_host_actions::actions::ActionOutcome<ProvisionalCast>;

#[inline] pub(in crate::game) fn uses_native_mana_receipts(s: &State) -> bool { np_rules_host_actions::actions::uses_native_mana_receipts(&RuntimeActionsHost, s) }
#[inline] pub(in crate::game) fn uses_native_prepayment_placement(s: &State) -> bool { np_rules_host_actions::actions::uses_native_prepayment_placement(&RuntimeActionsHost, s) }
#[inline] pub fn is_legal_target(s: &State, c: &Catalog, a: SeatId, r: &TargetRequirement, t: &Target) -> Result<bool, Error> { np_rules_host_actions::actions::is_legal_target(&RuntimeActionsHost, s, c, a, r, t) }
#[inline] pub fn requires_declaration_quote(o: &Offer) -> bool { np_rules_host_actions::actions::requires_declaration_quote(&RuntimeActionsHost, o) }
#[inline] pub fn offer_quote_dependencies(o: &Offer) -> Vec<(String, Vec<String>)> { np_rules_host_actions::actions::offer_quote_dependencies(&RuntimeActionsHost, o) }
#[inline] pub(crate) fn offer_advice(s: &State, c: &Catalog, a: SeatId, ctx: PriorityContext, o: &Offer) -> Result<Option<ActionAdvice>, Error> { np_rules_host_actions::actions::offer_advice(&RuntimeActionsHost, s, c, a, ctx, o) }
#[inline] pub(crate) fn priority_offers(s: &State, c: &Catalog, a: &SeatId, ctx: PriorityContext) -> Result<Vec<Offer>, Error> {
    #[cfg(feature = "native-profile")]
    let _profile = crate::game::profile::scope("actions.offers");
    np_rules_host_actions::actions::priority_offers(&RuntimeActionsHost, s, c, a, ctx)
}
#[inline] pub(crate) fn apply_priority_offer(s: &mut State, c: &Catalog, a: &SeatId, ctx: PriorityContext, o: &Offer, sel: &Selection) -> Result<ActionOutcome, Error> { np_rules_host_actions::actions::apply_priority_offer(&RuntimeActionsHost, s, c, a, ctx, o, sel) }
#[inline] pub(crate) fn quote_payment(s: &State, c: &Catalog, a: &SeatId, ctx: PriorityContext, o: &Offer, px: &Selection) -> Result<PaymentQuote, Error> { np_rules_host_actions::actions::quote_payment(&RuntimeActionsHost, s, c, a, ctx, o, px) }
#[inline] pub(crate) fn quote_payment_for_window(s: &State, c: &Catalog, a: &SeatId, ctx: PriorityContext, o: &Offer, px: &Selection, ch: Option<crate::game::scheduler::child_cast::ChildMana>) -> Result<PaymentQuote, Error> {
    #[cfg(feature = "native-profile")]
    let _profile = crate::game::profile::scope("actions.quote");
    np_rules_host_actions::actions::quote_payment_for_window(&RuntimeActionsHost, s, c, a, ctx, o, px, ch)
}

#[cfg(test)]
use super::artifacts::activation_requirements::{PaidActivationPrice, PriceOptionId};
#[cfg(test)]
use super::artifacts::cast_permissions::{CastMethod, CastPermission};
#[cfg(test)]
use super::layers::CharacteristicRead;
#[cfg(test)]
use payment::{PaymentWindow, Price};
#[cfg(test)]
use resources::SpendScope;
#[cfg(test)]
use np_rules_actions_targets::actions::gift_options;
#[cfg(test)]
use np_rules_host_actions::actions::{expected_flashback_life_total, flashback_life_payment, promised_opponent};
#[cfg(test)]
fn spell_cost_blocker(cost: &CostSpec, hybrid: Option<ManaColor>, printed_symbol: bool) -> Result<Option<&'static str>, Error> {
    np_rules_actions_targets::actions::spell_cost_blocker(&hosts::RuntimeTargetsHost, cost, hybrid, printed_symbol)
}
#[cfg(test)]
fn commit_flashback_life_payment(state: &mut State, catalog: &Catalog, actor: SeatId, spell: ObjectRef, total: u32) -> Result<EventId, Error> {
    np_rules_host_actions::actions::commit_flashback_life_payment(&RuntimeActionsHost, state, catalog, actor, spell, total)
}
#[cfg(test)]
#[allow(clippy::too_many_arguments)]
fn seal_paid_cost_receipt(
    payer: SeatId,
    announced_source: ObjectRef,
    ability: String,
    declaration: CostDeclaration,
    mana_spent: ManaPool,
    spent_sources: Vec<super::state::SpentManaPortion>,
    default_destination: Option<Zone>,
    intrinsic_counter_prohibition: bool,
    objects: Vec<PaidObjectCost>,
    activation_price: Option<PaidActivationPrice>,
    cost: Option<&CostSpec>,
    granted_play: Option<PaidGrantedPlay>,
) -> Result<super::artifacts::cost::PaidCostReceipt, Error> {
    np_rules_host_actions::actions::seal_paid_cost_receipt(
        &RuntimeActionsHost,
        payer,
        announced_source,
        ability,
        declaration,
        mana_spent,
        spent_sources,
        default_destination,
        intrinsic_counter_prohibition,
        objects,
        activation_price,
        cost,
        granted_play,
    )
}
#[cfg(test)]
use super::artifacts::cost::{CostDeclaration, CostSlotId, CostSpec, ObjectCost, ObjectCostChoice, PaidGrantedPlay, PaidObjectCost};
#[cfg(test)]
use super::artifacts::selected_cost::SelectedCost;
#[cfg(test)]
use super::artifacts::{AbilityKind, ActivationResult, CardDefinition, ManaColor};
#[cfg(test)]
use super::events::{DepartureCause, DepartureDemand, EventId, EventKind, PaidDepartureKind, ZoneArrival, ZoneDraft, ZoneProgress, ZoneProposal, move_zone, move_zones_for_cost};
#[cfg(test)]
use super::state::{Card, ConsumedPlayPermission, ManaPool, ObjectId, ObjectRef, PlayPermissionId, Player, Zone};
#[cfg(test)]
use super::wire::{Action, ChoiceSlot, ChoiceValue, ErrorCode, ErrorContext, OfferId};
#[cfg(test)]
use super::scheduler::{ProgramRef, StackKind, StackObject};
#[cfg(test)]
use std::collections::BTreeSet;
#[cfg(test)]
mod tests;

#[cfg(test)]
mod announced_x_life_tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::artifacts::{
        AbilityDefinition, CardProvenance, CardType, ManaColor, ManaCost, fixture_catalog_v6,
    };
    use crate::game::events::{event_at, events_after, tail};
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};
    use crate::game::wire::ChoiceInput;

    fn deluge_state(life: i32) -> (Catalog, State, CostSpec) {
        let pin = "1".repeat(64);
        let card_id = "00000000-0000-0000-0000-000000000101";
        let spec = CostSpec {
            objects: vec![ObjectCost::AnnouncedXLife],
            x_units: 0,
            kicker: None,
            addons: Vec::new(),
            payment_modifiers: Vec::new(),
            extended_mana: None,
            ..Default::default()
        };
        let card_def = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: card_id.into(),
            name: "Toxic Deluge Fixture".into(),
            card_types: vec![CardType::Sorcery],
            legendary: false,
            basic: false,
            token: false,
            snow: false,
            world: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: vec![ManaColor::Black],
            color_identity: vec![ManaColor::Black],
            mana_cost: Some(ManaCost {
                generic: 2,
                colored: [0, 0, 1, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![AbilityDefinition {
                id: format!("{card_id}:spell"),
                kind: AbilityKind::Spell,
                targets: Vec::new(),
                instructions: vec![crate::game::artifacts::instruction::Operation::Draw {
                    amount: 1,
                }],
                costs: Some(spec.clone()),
                modes: Vec::new(),
                mode_count: None,
                min_modes: None,
                max_modes: None,
                allow_repeat_modes: false,
                target_groups: Vec::new(),
            }],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        };
        let catalog = fixture_catalog_v6(vec![card_def]).expect("v6 catalog");
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "toxic-deluge-cast-test".into(),
                seed: 7,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "P0".into(),
                        life,
                    },
                    FixturePlayer {
                        label: "P1".into(),
                        life: 20,
                    },
                ],
                cards: vec![FixtureCard {
                    definition: card_id.into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone: Zone::Hand,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .expect("fixture state");
        state
            .add_mana(SeatId(0), [0, 0, 3, 0, 0, 0])
            .expect("seed mana pool");
        (catalog, state, spec)
    }

    fn main_phase_ctx() -> PriorityContext {
        PriorityContext {
            is_active_player: true,
            in_main_phase: true,
            stack_is_empty: true,
        }
    }

    #[test]
    fn secondary_cast_seals_the_exact_face_and_restore_rejects_a_front_alias() {
        use crate::game::Game;
        use crate::game::artifacts::{CardFaceDefinition, CardLayout, Operation, fixture_ability};
        use crate::game::scheduler::stack;
        use crate::game::state::{FaceState, Snapshot};
        use crate::game::wire::{Command, Viewer};
        use std::sync::Arc;

        let (fixture_catalog, _, _) = deluge_state(20);
        let mut definition = fixture_catalog.cards().next().unwrap().clone();
        let id = definition.id.clone();
        let front = format!("{id}:spell:Dawn");
        let back = format!("{id}:spell:Dusk");
        definition.name = "Dawn".into();
        definition.layout = CardLayout::ModalDfc;
        definition.mana_cost = Some(ManaCost { generic: 0, colored: [0, 0, 1, 0, 0, 0] });
        definition.abilities = vec![fixture_ability(
            front.clone(), AbilityKind::Spell, vec![], vec![Operation::GainLife { amount: 1 }],
        )];
        definition.secondary_face = Some(CardFaceDefinition {
            face_id: "Dusk".into(),
            name: "Dusk".into(),
            card_types: vec![CardType::Instant],
            legendary: false,
            basic: false,
            snow: false,
            world: false,
            subtypes: vec![],
            power: None,
            toughness: None,
            loyalty: None,
            defense: None,
            keywords: vec![],
            colors: vec![ManaColor::Black],
            mana_cost: Some(ManaCost { generic: 0, colored: [0, 0, 2, 0, 0, 0] }),
            aura_enchant: None,
            saga_final_chapter: None,
            abilities: vec![fixture_ability(
                back.clone(), AbilityKind::Spell, vec![], vec![Operation::GainLife { amount: 2 }],
            )],
        });
        let resolving = child_cast::resolution_spell_faces(&definition);
        assert_eq!(resolving.len(), 2);
        assert_eq!(resolving[0].0, FaceState::Front);
        assert_eq!(resolving[0].1.id, front);
        assert_eq!(resolving[0].2.unwrap().colored[2], 1);
        assert_eq!(resolving[1].0, FaceState::Back);
        assert_eq!(resolving[1].1.id, back);
        assert_eq!(resolving[1].2.unwrap().colored[2], 2);
        let catalog = Arc::new(fixture_catalog_v6(vec![definition]).unwrap());
        let caster = SeatId(0);
        let opponent = SeatId(1);
        let mut game = Game::from_checked_fixture(Arc::clone(&catalog), Fixture {
            game_id: "secondary-cast".into(),
            seed: 91,
            first_player: caster,
            config: GameConfig::default(),
            players: vec![
                FixturePlayer { label: "A".into(), life: 20 },
                FixturePlayer { label: "B".into(), life: 20 },
            ],
            cards: vec![FixtureCard {
                definition: id.clone(), owner: caster, controller: caster,
                zone: Zone::Hand, tapped: false, commander: false,
            }],
        }).unwrap();
        game.state.add_mana(caster, [0, 0, 2, 0, 0, 0]).unwrap();
        let command = |game: &Game, actor, matches: &dyn Fn(&Action) -> bool| {
            let decision = game.observe(Viewer::Seat(actor)).unwrap().decision.unwrap();
            let offer = decision.offers.iter().find(|offer| matches(&offer.action)).unwrap();
            Command {
                pilot: actor, expected_revision: decision.revision, decision_id: decision.id,
                offer_id: offer.id, selection: Selection { choices: vec![] },
            }
        };
        let cast = command(&game, caster, &|action|
            matches!(action, Action::Cast { ability, .. } if ability == &back));
        game.submit(&cast).unwrap();
        let entry = stack(game.trusted_state()).last().unwrap();
        assert_eq!(entry.object.program.ability.as_deref(), Some(back.as_str()));
        let spell = entry.object.source.unwrap();
        assert_eq!(game.trusted_state().object(spell).unwrap().face_state(), FaceState::Back);
        assert_eq!(game.trusted_state().player(caster).unwrap().mana, [0; 6]);
        let saved = game.snapshot();
        let mut forged = serde_json::to_value(&saved).unwrap();
        let cards = forged["state"]["cards"].as_object_mut().unwrap();
        let wrong_face = cards.values_mut().find(|card| card["definition"] == id).unwrap();
        wrong_face["face_state"] = serde_json::json!("front");
        let alias: Snapshot = serde_json::from_value(forged).unwrap();
        assert!(Game::restore(Arc::clone(&catalog), alias).is_err());

        let mut restored = Game::restore(Arc::clone(&catalog), saved).unwrap();
        for player in [caster, opponent] {
            let pass = command(&restored, player, &|action| *action == Action::Pass);
            restored.submit(&pass).unwrap();
        }
        assert_eq!(restored.trusted_state().player(caster).unwrap().life, 22);
        let grave = restored.trusted_state().objects_in(caster, Zone::Graveyard)[0];
        assert_eq!(restored.trusted_state().card(grave).unwrap().face_state(), FaceState::Front);
    }

    #[test]
    fn permanent_gift_requires_one_live_opponent_or_no_promise() {
        use crate::game::artifacts::cost::{GiftCostSpec, GiftKind};
        let cost = CostSpec { gift: Some(GiftCostSpec { kind: GiftKind::Octopus }), ..Default::default() };
        let actor = SeatId(0);
        let seats = || [actor, SeatId(1), SeatId(2)].into_iter();
        let choices = gift_options(actor, seats());
        assert_eq!(choices.len(), 2);
        let values: Vec<_> = choices.into_iter().map(|(_, option)| option).collect();
        assert_eq!(promised_opponent(actor, seats(), Some(&cost), &[]).unwrap(), None);
        assert_eq!(promised_opponent(actor, seats(), Some(&cost), &values[1..]).unwrap(), Some(SeatId(2)));
        assert!(promised_opponent(actor, seats(), Some(&cost), &values).is_err());
        assert!(promised_opponent(actor, seats(), None, &values[..1]).is_err());
        assert!(promised_opponent(actor, seats().take(2), Some(&cost), &values[1..]).is_err());
        assert!(promised_opponent(actor, seats(), Some(&cost),
            &[ChoiceValue::Option { id: "opponent_0".into() }]).is_err());
    }

    fn selection_with_x(x: u32) -> Selection {
        Selection {
            choices: vec![ChoiceInput {
                slot: declaration::X_SLOT.into(),
                values: vec![ChoiceValue::Number { value: x }],
            }],
        }
    }

    #[test]
    fn spell_cost_blocker_unblocks_only_pure_announced_x_life() {
        let announced_only = CostSpec {
            objects: vec![ObjectCost::AnnouncedXLife],
            x_units: 0,
            kicker: None,
            addons: Vec::new(),
            payment_modifiers: Vec::new(),
            extended_mana: None,
            ..Default::default()
        };
        assert_eq!(spell_cost_blocker(&announced_only, None, false).unwrap(), None);

        let fixed_only = CostSpec {
            objects: vec![ObjectCost::LifePayment { amount: 2 }],
            ..announced_only.clone()
        };
        assert!(spell_cost_blocker(&fixed_only, None, false).unwrap().is_some());

        let mixed = CostSpec {
            objects: vec![
                ObjectCost::LifePayment { amount: 2 },
                ObjectCost::AnnouncedXLife,
            ],
            ..announced_only
        };
        assert!(spell_cost_blocker(&mixed, None, false).unwrap().is_some());
    }

    #[test]
    fn cast_announced_x_life_pays_three_allows_zero_and_rejects_excess_atomically() {
        // Legal X = 3 pays 3 life and seals the committed event receipt.
        let (catalog, mut state, spec) = deluge_state(20);
        let offers =
            priority_offers(&state, &catalog, &SeatId(0), main_phase_ctx()).expect("offers");
        let offer = offers
            .iter()
            .find(|offer| matches!(offer.action, Action::Cast { .. }))
            .expect("AnnouncedXLife cast offer");
        let outcome = apply_priority_offer(
            &mut state,
            &catalog,
            &SeatId(0),
            main_phase_ctx(),
            offer,
            &selection_with_x(3),
        )
        .expect("cast with X = 3");
        assert!(outcome.stack.is_some() || outcome.provisional_cast.is_some());
        assert_eq!(state.player(SeatId(0)).unwrap().life, 17);
        assert_eq!(state.player(SeatId(0)).unwrap().mana, [0, 0, 0, 0, 0, 0]);
        let paid = outcome.paid_cost.expect("paid cost receipt");
        assert_eq!(paid.declaration.announced_x, Some(3));
        assert!(paid.validate_for(Some(&spec)).is_ok());
        assert_eq!(paid.validate_life_payment_receipt(Some(&spec)).unwrap(), 3);
        let event_id = paid
            .activation_price
            .and_then(|price| price.life_payment)
            .expect("life payment event id");
        assert!(matches!(
            event_at(&state, event_id).map(|row| &row.kind),
            Some(EventKind::LifeChanged {
                seat: SeatId(0),
                delta: -3,
            })
        ));

        // X > life is rejected atomically with no life, mana, zone, or event mutation.
        let (catalog, mut state, _) = deluge_state(20);
        let offers =
            priority_offers(&state, &catalog, &SeatId(0), main_phase_ctx()).expect("offers");
        let offer = offers
            .iter()
            .find(|offer| matches!(offer.action, Action::Cast { .. }))
            .expect("AnnouncedXLife cast offer");
        let cursor = tail(&state);
        assert!(
            apply_priority_offer(
                &mut state,
                &catalog,
                &SeatId(0),
                main_phase_ctx(),
                offer,
                &selection_with_x(21),
            )
            .is_err()
        );
        assert_eq!(state.player(SeatId(0)).unwrap().life, 20);
        assert_eq!(state.player(SeatId(0)).unwrap().mana, [0, 0, 3, 0, 0, 0]);
        assert_eq!(state.objects_in(SeatId(0), Zone::Hand).len(), 1);
        assert!(events_after(&state, cursor).is_empty());

        // Legal X = 0 casts without paying life or emitting a life-payment event.
        let (catalog, mut state, spec) = deluge_state(20);
        let offers =
            priority_offers(&state, &catalog, &SeatId(0), main_phase_ctx()).expect("offers");
        let offer = offers
            .iter()
            .find(|offer| matches!(offer.action, Action::Cast { .. }))
            .expect("AnnouncedXLife cast offer");
        let cursor = tail(&state);
        let outcome = apply_priority_offer(
            &mut state,
            &catalog,
            &SeatId(0),
            main_phase_ctx(),
            offer,
            &selection_with_x(0),
        )
        .expect("cast with X = 0");
        assert_eq!(state.player(SeatId(0)).unwrap().life, 20);
        let paid = outcome.paid_cost.expect("paid cost receipt");
        assert_eq!(paid.declaration.announced_x, Some(0));
        assert!(paid.activation_price.is_none());
        assert_eq!(paid.validate_life_payment_receipt(Some(&spec)).unwrap(), 0);
        assert!(
            !events_after(&state, cursor).iter().any(|row| matches!(
                row.kind,
                EventKind::LifeChanged { .. } | EventKind::LifeLost { .. }
            ))
        );
    }
}

#[cfg(test)]
mod intrinsic_mana_offer_tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::artifacts::continuous::{
        AttachedFormChange, ContinuousModifier, QualifiedContinuousModifier, RecipientBinding,
    };
    use crate::game::artifacts::activation::{ActivationCost, ActivationSpec};
    use crate::game::artifacts::activation_requirements::ActivationRequirements;
    use crate::game::artifacts::entry::BasicLandType;
    use crate::game::artifacts::object_predicate::ObjectPredicate;
    use crate::game::artifacts::{
        ActivationAccess, ActivationResult, ActivationTiming, CardProvenance, CardType, ManaCost,
        ManaOutput, fixture_ability, fixture_catalog_v6,
    };
    use crate::game::layers::Modifier;
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

    #[test]
    fn priority_offers_chains_synthesized_intrinsic_mana_and_activates_island() {
        let pin = "2".repeat(64);
        let prov = || CardProvenance {
            oracle_source_hash: pin.clone(),
            rulings_source_hash: pin.clone(),
            card_program_fingerprint: pin.clone(),
            commander_legal: true,
        };
        let wastes_id = "00000000-0000-0000-0000-000000000201";
        let stormtide_id = "00000000-0000-0000-0000-000000000202";
        let wastes_def = CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: wastes_id.into(),
            name: "Wastes Fixture".into(),
            card_types: vec![CardType::Land],
            legendary: false,
            basic: true,
            token: false,
            snow: false,
            world: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: None,
            aura_enchant: None,
            abilities: vec![fixture_ability(
                format!("{wastes_id}:mana"),
                AbilityKind::Activated {
                    activation: ActivationSpec {
                        access: ActivationAccess::BattlefieldController,
                        timing: ActivationTiming::Priority,
                        cost: ActivationCost {
                            mana: ManaCost {
                                generic: 0,
                                colored: [0; 6],
                            },
                            tap_source: true,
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
                        result: ActivationResult::Mana(ManaOutput::FixedBundle([0, 0, 0, 0, 0, 1])),
                        spend_restriction: None,
                        requirements: ActivationRequirements::default(),
                    },
                },
                Vec::new(),
                Vec::new(),
            )],
            source: prov(),
            saga_final_chapter: None,
        };
        let stormtide_def = CardDefinition {
            id: stormtide_id.into(),
            name: "Stormtide Fixture".into(),
            card_types: vec![CardType::Creature],
            legendary: false,
            basic: false,
            token: false,
            snow: false,
            world: false,
            subtypes: vec!["Leviathan".into()],
            power: Some(8),
            toughness: Some(8),
            keywords: Vec::new(),
            colors: Vec::new(),
            color_identity: Vec::new(),
            mana_cost: None,
            aura_enchant: None,
            abilities: vec![
                fixture_ability(
                    format!("{stormtide_id}:spell"),
                    AbilityKind::Spell,
                    Vec::new(),
                    Vec::new(),
                ),
                fixture_ability(
                    format!("{stormtide_id}:static:front:n1"),
                AbilityKind::QualifiedContinuous {
                    modifier: QualifiedContinuousModifier {
                        control_change: None,
                        base: ContinuousModifier {
                            recipients: RecipientBinding::Battlefield {
                                predicate: ObjectPredicate {
                                    zones: vec![Zone::Battlefield],
                                    types_all: vec![CardType::Land],
                                    ..ObjectPredicate::default()
                                },
                            },
                            modifier: Modifier {
                                granted_abilities: Vec::new(),
                                power: 0,
                                toughness: 0,
                                keywords: Vec::new(),
                                remove_keywords: Vec::new(),
                                protection: Vec::new(),
                            },
                        },
                        condition: None,
                        quantity: None,
                        exclude_recipient_from_quantity: false,
                        recipient_quantity: None,
                        protection: Vec::new(),
                        declaration_rules: Vec::new(),
                        form: None,
                        form_changes: vec![AttachedFormChange::AddBasicLandTypes {
                            basic_types: vec![BasicLandType::Island],
                        }],
                        hexproof_from: Vec::new(),
                        hexproof_from_qualities: Vec::new(),
                        granted_abilities: Vec::new(),
                        all_creature_types: false,
                        leveler_bands: None,
                        station_symbols: None,
                    },
                },
                Vec::new(),
                Vec::new(),
            )],
            source: prov(),
            saga_final_chapter: None,
            layout: Default::default(),
            secondary_face: None,
        };
        let catalog = fixture_catalog_v6(vec![wastes_def, stormtide_def]).expect("v6 catalog");
        let mut state = State::from_fixture(
            &catalog,
            Fixture {
                game_id: "intrinsic-mana-offer-test".into(),
                seed: 11,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "P0".into(),
                        life: 20,
                    },
                    FixturePlayer {
                        label: "P1".into(),
                        life: 20,
                    },
                ],
                cards: vec![
                    FixtureCard {
                        definition: wastes_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                    FixtureCard {
                        definition: stormtide_id.into(),
                        owner: SeatId(0),
                        controller: SeatId(0),
                        zone: Zone::Battlefield,
                        tapped: false,
                        commander: false,
                    },
                ],
            },
        )
        .expect("fixture state");
        let ctx = PriorityContext {
            is_active_player: true,
            in_main_phase: true,
            stack_is_empty: true,
        };
        let expected_id = activation::intrinsic_mana_ability_id(wastes_id, BasicLandType::Island);
        let offers = priority_offers(&state, &catalog, &SeatId(0), ctx).expect("offers");
        let offer = offers
            .iter()
            .find(|offer| {
                matches!(
                    &offer.action,
                    Action::Activate { ability, .. } if ability == &expected_id
                )
            })
            .expect("synthesized Island mana offer");
        let wastes_ref = match offer.action {
            Action::Activate { source, .. } => source,
            _ => unreachable!(),
        };
        apply_priority_offer(
            &mut state,
            &catalog,
            &SeatId(0),
            ctx,
            offer,
            &Selection {
                choices: Vec::new(),
            },
        )
        .expect("activate synthesized Island");
        assert!(state.object(wastes_ref).unwrap().tapped);
        assert_eq!(state.player(SeatId(0)).unwrap().mana, [0, 1, 0, 0, 0, 0]);
    }
}

#[cfg(test)]
mod flashback_life_payment_tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;
    use crate::game::artifacts::{
        AbilityDefinition, CapabilityProfile, CardProvenance, CardType, ManaColor, ManaCost,
        Operation, fixture_catalog_v6,
    };
    use crate::game::events::{event_at, events_after, tail};
    use crate::game::state::{Fixture, FixtureCard, FixturePlayer, GameConfig};

    fn flashback_card(id: &str, life_payment: u32, cost: Option<CostSpec>) -> CardDefinition {
        let pin = "4".repeat(64);
        CardDefinition {
            layout: Default::default(),
            secondary_face: None,
            id: id.into(),
            name: "Deep Analysis Fixture".into(),
            card_types: vec![CardType::Sorcery],
            legendary: false,
            basic: false,
            token: false,
            snow: false,
            world: false,
            subtypes: Vec::new(),
            power: None,
            toughness: None,
            keywords: Vec::new(),
            colors: vec![ManaColor::Blue],
            color_identity: vec![ManaColor::Blue],
            mana_cost: Some(ManaCost {
                generic: 3,
                colored: [0, 1, 0, 0, 0, 0],
            }),
            aura_enchant: None,
            abilities: vec![
                AbilityDefinition {
                    id: format!("{id}:spell"),
                    kind: AbilityKind::Spell,
                    targets: Vec::new(),
                    instructions: vec![Operation::Draw { amount: 1 }],
                    costs: cost,
                    modes: Vec::new(),
                    mode_count: None,
                    min_modes: None,
                    max_modes: None,
                    allow_repeat_modes: false,
                    target_groups: Vec::new(),
                },
                AbilityDefinition {
                    id: format!("{id}:flashback"),
                    kind: AbilityKind::CastPermission {
                        permission: CastPermission::Flashback {
                            mana: ManaCost {
                                generic: 1,
                                colored: [0, 1, 0, 0, 0, 0],
                            },
                            life_payment,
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
                },
            ],
            source: CardProvenance {
                oracle_source_hash: pin.clone(),
                rulings_source_hash: pin.clone(),
                card_program_fingerprint: pin,
                commander_legal: true,
            },
            saga_final_chapter: None,
        }
    }

    fn flashback_state(catalog: &Catalog, card_id: &str, life: i32, zone: Zone) -> (State, ObjectRef) {
        let state = State::from_fixture(
            catalog,
            Fixture {
                game_id: "flashback-life-payment-test".into(),
                seed: 9,
                first_player: SeatId(0),
                config: GameConfig::default(),
                players: vec![
                    FixturePlayer {
                        label: "P0".into(),
                        life,
                    },
                    FixturePlayer {
                        label: "P1".into(),
                        life: 20,
                    },
                ],
                cards: vec![FixtureCard {
                    definition: card_id.into(),
                    owner: SeatId(0),
                    controller: SeatId(0),
                    zone,
                    tapped: false,
                    commander: false,
                }],
            },
        )
        .expect("fixture state");
        let obj_id = state.objects_in(SeatId(0), zone)[0];
        let obj_ref = state.card(obj_id).expect("fixture card").reference();
        (state, obj_ref)
    }

    #[test]
    fn flashback_life_payment_extracts_and_validates_totals() {
        let free_id = "00000000-0000-0000-0000-000000000401";
        let paid_id = "00000000-0000-0000-0000-000000000402";
        let free_def = flashback_card(free_id, 0, None);
        let paid_def = flashback_card(paid_id, 3, None);
        let v5_catalog = Catalog::from_lowered_card(
            free_def.clone(),
            Vec::new(),
            5,
            CapabilityProfile::CommanderReview,
        )
        .expect("v5 catalog");
        let v6_catalog = fixture_catalog_v6(vec![paid_def.clone()]).expect("v6 catalog");
        let decl = CostDeclaration {
            cast_method: CastMethod::Flashback,
            ..CostDeclaration::default()
        };

        assert_eq!(flashback_life_payment(&free_def, CastMethod::Flashback), 0);
        assert_eq!(flashback_life_payment(&paid_def, CastMethod::Flashback), 3);
        assert_eq!(flashback_life_payment(&paid_def, CastMethod::Printed), 0);

        assert_eq!(
            expected_flashback_life_total(&v5_catalog, None, &decl, 0).unwrap(),
            0
        );
        assert!(expected_flashback_life_total(&v5_catalog, None, &decl, 3).is_err());
        assert_eq!(
            expected_flashback_life_total(&v6_catalog, None, &decl, 3).unwrap(),
            3
        );
        assert!(expected_flashback_life_total(&v6_catalog, None, &decl, i32::MAX as u32 + 1).is_err());

        let x_spec = CostSpec {
            objects: vec![ObjectCost::AnnouncedXLife],
            x_units: 0,
            kicker: None,
            addons: Vec::new(),
            payment_modifiers: Vec::new(),
            extended_mana: None,
            ..Default::default()
        };
        assert!(expected_flashback_life_total(&v6_catalog, Some(&x_spec), &decl, 3).is_err());
        let x_decl = CostDeclaration {
            announced_x: Some(2),
            ..decl.clone()
        };
        assert_eq!(
            expected_flashback_life_total(&v6_catalog, Some(&x_spec), &x_decl, 3).unwrap(),
            5
        );
        let overflow_decl = CostDeclaration {
            announced_x: Some(i32::MAX as u32),
            ..decl.clone()
        };
        assert!(
            expected_flashback_life_total(&v6_catalog, Some(&x_spec), &overflow_decl, 3).is_err()
        );

        let fixed_spec = CostSpec {
            objects: vec![ObjectCost::LifePayment { amount: 1 }],
            ..x_spec
        };
        assert!(expected_flashback_life_total(&v6_catalog, Some(&fixed_spec), &decl, 3).is_err());
    }

    #[test]
    fn commit_flashback_life_payment_emits_life_changed_and_fails_closed() {
        let free_id = "00000000-0000-0000-0000-000000000403";
        let paid_id = "00000000-0000-0000-0000-000000000404";
        let v5_catalog = Catalog::from_lowered_card(
            flashback_card(free_id, 0, None),
            Vec::new(),
            5,
            CapabilityProfile::CommanderReview,
        )
        .expect("v5");
        let v6_catalog = fixture_catalog_v6(vec![flashback_card(paid_id, 3, None)]).expect("v6");

        // Rejects non-stack zone, schema < v6, zero/overflow, and insufficient life atomically.
        let (mut gy_state, gy_ref) = flashback_state(&v6_catalog, paid_id, 20, Zone::Graveyard);
        let gy_cursor = tail(&gy_state);
        assert!(
            commit_flashback_life_payment(&mut gy_state, &v6_catalog, SeatId(0), gy_ref, 3)
                .is_err()
        );
        assert_eq!(gy_state.player(SeatId(0)).unwrap().life, 20);
        assert!(events_after(&gy_state, gy_cursor).is_empty());

        let (mut state, source) = flashback_state(&v6_catalog, paid_id, 20, Zone::Graveyard);
        let movement =
            ZoneProposal::for_object(&state, source, Zone::Stack, Some(SeatId(0))).unwrap();
        let arrival = move_zone(&mut state, &v6_catalog, movement).expect("move to stack");
        let spell = arrival.object;

        let cursor = tail(&state);
        assert!(commit_flashback_life_payment(&mut state, &v5_catalog, SeatId(0), spell, 3).is_err());
        assert!(commit_flashback_life_payment(&mut state, &v6_catalog, SeatId(0), spell, 0).is_err());
        assert!(
            commit_flashback_life_payment(
                &mut state,
                &v6_catalog,
                SeatId(0),
                spell,
                i32::MAX as u32 + 1
            )
            .is_err()
        );
        assert_eq!(state.player(SeatId(0)).unwrap().life, 20);
        assert!(events_after(&state, cursor).is_empty());

        // Succeeds under v6, deducts 3 life, and seals a nonzero LifeChanged event.
        let event_id =
            commit_flashback_life_payment(&mut state, &v6_catalog, SeatId(0), spell, 3)
                .expect("commit flashback life");
        assert_ne!(event_id.0, 0);
        assert_eq!(state.player(SeatId(0)).unwrap().life, 17);
        assert!(matches!(
            event_at(&state, event_id).map(|row| &row.kind),
            Some(EventKind::LifeChanged {
                seat: SeatId(0),
                delta: -3,
            })
        ));
        let decl = CostDeclaration {
            cast_method: CastMethod::Flashback,
            ..CostDeclaration::default()
        };
        let paid = seal_paid_cost_receipt(
            SeatId(0),
            source,
            format!("{paid_id}:spell"),
            decl,
            [0, 1, 0, 0, 0, 1],
            Vec::new(),
            Some(Zone::Graveyard),
            false,
            Vec::new(),
            Some(PaidActivationPrice {
                option: PriceOptionId(0),
                life_payment: Some(event_id),
            }),
            None,
            None,
        )
        .expect("seal flashback paid cost receipt");
        assert_eq!(
            paid.activation_price.and_then(|price| price.life_payment),
            Some(event_id)
        );
        assert_eq!(paid.validate_life_payment_receipt(None).unwrap(), 0);

        // Insufficient life fails closed with zero mutation.
        let (mut low_state, low_source) = flashback_state(&v6_catalog, paid_id, 2, Zone::Graveyard);
        let low_move =
            ZoneProposal::for_object(&low_state, low_source, Zone::Stack, Some(SeatId(0))).unwrap();
        let low_spell = move_zone(&mut low_state, &v6_catalog, low_move)
            .expect("move to stack")
            .object;
        let low_cursor = tail(&low_state);
        assert!(
            commit_flashback_life_payment(&mut low_state, &v6_catalog, SeatId(0), low_spell, 3)
                .is_err()
        );
        assert_eq!(low_state.player(SeatId(0)).unwrap().life, 2);
        assert!(events_after(&low_state, low_cursor).is_empty());
    }
}
