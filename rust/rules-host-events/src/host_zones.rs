//! [`EventsZonesHost`] implementation on [`EventsAdapter<C>`].

use std::collections::{BTreeMap, BTreeSet};

use np_card_program::artifacts::attachment::AuraEnchant;
use np_card_program::artifacts::cost::{CostSlotId, CostSpec, KickerEntryCounterSpec};
use np_card_program::artifacts::instruction::ReanimatedForm;
use np_card_program::artifacts::quantity::{EffectiveStat, PublicCondition, QueryQuantity};
use np_card_program::artifacts::{
    AbilityDefinition, CardDefinition, CardId, CounterKind, Keyword, ManaBundle, ManaColor,
    ManaCost, ObjectPredicate,
};
use np_card_program::layer_spec::Modifier;
use np_rules_events_departures::data_ext::CounterAmountUpdate as DepCounterAmountUpdate;
use np_rules_events_departures::events::departures::{
    DepartureCause as DepDepartureCause, DepartureDemand as DepDepartureDemand,
    DepartureRequests as DepDepartureRequests,
};
use np_rules_events_departures::events::library_disclosure::FaceUpExileProof as DepFaceUpExileProof;
use np_rules_events_departures::events::library_results::{
    CommittedLibraryAction as DepCommittedLibraryAction, EntryRequirement as DepEntryRequirement,
};
use np_rules_events_departures::host::{
    ActiveAbilities as DepActiveAbilities, Candidate as DepCandidate,
    EventsDeparturesHost, MatchContext as DepMatchContext, ReadStage as DepReadStage,
    ReplacementClass as DepReplacementClass, ReplacementOffer as DepReplacementOffer,
    TapPlan as DepTapPlan, UmbraLink as DepUmbraLink,
    ZoneBeforeWindow as DepZoneBeforeWindow, ZoneDraftHandle as DepZoneDraftHandle,
    ZoneDraftObject as DepZoneDraftObject,
};
use np_rules_events_zones::data_ext::{
    CounterAmountUpdate as ZoneCounterAmountUpdate, DepartureDemand as ZoneDepartureDemand,
    Observer as ZoneObserver,
};
use np_rules_events_zones::events::zone::ResolvedZoneMoves as ZoneResolvedZoneMoves;
use np_rules_events_zones::host::{
    ActiveAbilities as ZoneActiveAbilities, AuraPlacement as ZoneAuraPlacement,
    Candidate as ZoneCandidate, CapturedDepartures as ZoneCapturedDepartures,
    EnteringAttack as ZoneEnteringAttack, EntryAim as ZoneEntryAim,
    EventsZonesHost, MatchContext as ZoneMatchContext,
    PaidUnblockedDeparture as ZonePaidUnblockedDeparture,
    PreparedAuraAttachment as ZonePreparedAuraAttachment, ReadStage as ZoneReadStage,
    ReplacementClass as ZoneReplacementClass, ReplacementOffer as ZoneReplacementOffer,
    ZoneBeforeWindow as HostZoneBeforeWindow,
};
use np_rules_state::{
    StateCountersExt2 as _, StateEntryDesignationExt as _, StateLibraryDisclosureExt as _,
    StateLinksExt as _, StateLinksPureExt as _, StateObjectFormsExt as _,
    StateObjectFormsPureExt as _, StateObjectsExt as _, StateObjectsPureExt as _,
    StatePlayPermissionsExt as _, StatePlayPermissionsPureExt as _, StatePreparationExt as _,
    StateRngExt as _,
};
use np_rules_state_data::artifacts::cost::PaidCostReceipt;
use np_rules_state_data::artifacts::Catalog;
use np_rules_state_data::combat::AttackRecipient;
use np_rules_state_data::events::occurrences::TriggerContext;
use np_rules_state_data::events::replacement_order::Application;
use np_rules_state_data::events::subscriptions::{EntryPaidMethod, Subscription};
use np_rules_state_data::events::tap::CommittedTapCause;
use np_rules_state_data::events::zone::ZoneOptions;
use np_rules_state_data::events::{EventError, EventId, ZoneArrival, ZoneDeparture, ZoneProposal};
use np_rules_state_data::layers::CharacteristicFacts;
use np_rules_state_data::scheduler::child_cast::ChildQuote;
use np_rules_state_data::scheduler::{StackEntry, Step};
use np_rules_state_data::state::{
    Card, ConsumedPlayPermission, ExileDesignationKind, FaceDownForm, ObjectId, ObjectRef,
    PlayPermissionId, RoomDoor, SeatId, SiegeMode, State, StateError, Zone,
};
use np_rules_state_data::wire::Error;

use crate::{EventsAdapter, EventsHostCallbacks};

#[inline]
fn from_zone_match_context(ctx: ZoneMatchContext) -> np_rules_layers::MatchContext {
    np_rules_layers::MatchContext {
        controller: ctx.controller,
        source: ctx.source,
    }
}

#[inline]
fn from_zone_read_stage(stage: ZoneReadStage) -> np_rules_layers::ReadStage {
    match stage {
        ZoneReadStage::StablePublic => np_rules_layers::ReadStage::StablePublic,
        ZoneReadStage::Complete => np_rules_layers::ReadStage::Complete,
    }
}

#[inline]
fn from_zone_counter_updates(
    updates: &[ZoneCounterAmountUpdate],
) -> Vec<np_rules_state::host::CounterAmountUpdate> {
    updates
        .iter()
        .map(|u| np_rules_state::host::CounterAmountUpdate {
            object: u.object,
            counter: u.counter,
            before: u.before,
            after: u.after,
        })
        .collect()
}

#[inline]
fn from_zone_paid_unblocked(
    p: ZonePaidUnblockedDeparture,
) -> np_rules_combat::combat::PaidUnblockedDeparture {
    np_rules_combat::combat::PaidUnblockedDeparture {
        attacker: p.attacker,
        combat: p.combat,
        aim: p.aim,
        cause: p.cause,
    }
}

#[inline]
fn from_zone_replacement_class(
    c: ZoneReplacementClass,
) -> np_rules_events_core::replacement_order::ReplacementClass {
    match c {
        ZoneReplacementClass::SelfReplacement => {
            np_rules_events_core::replacement_order::ReplacementClass::SelfReplacement
        }
        ZoneReplacementClass::EntersControl => {
            np_rules_events_core::replacement_order::ReplacementClass::EntersControl
        }
        ZoneReplacementClass::EntersCopy => {
            np_rules_events_core::replacement_order::ReplacementClass::EntersCopy
        }
        ZoneReplacementClass::EntersBackFace => {
            np_rules_events_core::replacement_order::ReplacementClass::EntersBackFace
        }
        ZoneReplacementClass::Other => {
            np_rules_events_core::replacement_order::ReplacementClass::Other
        }
    }
}

#[inline]
fn from_dep_match_context(ctx: DepMatchContext) -> np_rules_layers::MatchContext {
    np_rules_layers::MatchContext {
        controller: ctx.controller,
        source: ctx.source,
    }
}

#[inline]
fn from_dep_read_stage(stage: DepReadStage) -> np_rules_layers::ReadStage {
    match stage {
        DepReadStage::StablePublic => np_rules_layers::ReadStage::StablePublic,
        DepReadStage::Complete => np_rules_layers::ReadStage::Complete,
    }
}

#[inline]
fn from_dep_counter_updates(
    updates: &[DepCounterAmountUpdate],
) -> Vec<np_rules_state::host::CounterAmountUpdate> {
    updates
        .iter()
        .map(|u| np_rules_state::host::CounterAmountUpdate {
            object: u.object,
            counter: u.counter,
            before: u.before,
            after: u.after,
        })
        .collect()
}

#[inline]
fn from_dep_replacement_class(
    c: DepReplacementClass,
) -> np_rules_events_core::replacement_order::ReplacementClass {
    match c {
        DepReplacementClass::SelfReplacement => {
            np_rules_events_core::replacement_order::ReplacementClass::SelfReplacement
        }
        DepReplacementClass::EntersControl => {
            np_rules_events_core::replacement_order::ReplacementClass::EntersControl
        }
        DepReplacementClass::EntersCopy => {
            np_rules_events_core::replacement_order::ReplacementClass::EntersCopy
        }
        DepReplacementClass::EntersBackFace => {
            np_rules_events_core::replacement_order::ReplacementClass::EntersBackFace
        }
        DepReplacementClass::Other => {
            np_rules_events_core::replacement_order::ReplacementClass::Other
        }
    }
}

#[inline]
fn to_dep_departure_demand(d: ZoneDepartureDemand) -> DepDepartureDemand {
    DepDepartureDemand {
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
fn to_zone_departure_demand(d: DepDepartureDemand) -> ZoneDepartureDemand {
    ZoneDepartureDemand {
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

#[derive(Clone, Debug, Eq, PartialEq)]
struct ZoneDraftBox(np_rules_events_zones::events::zone::ZoneDraft);

impl DepZoneDraftObject for ZoneDraftBox {
    fn as_any(&self) -> &dyn std::any::Any {
        self
    }
    fn into_any(self: Box<Self>) -> Box<dyn std::any::Any> {
        Box::new(self.0)
    }
    fn clone_box(&self) -> Box<dyn DepZoneDraftObject> {
        Box::new(self.clone())
    }
    fn eq_box(&self, other: &dyn DepZoneDraftObject) -> bool {
        other.as_any().downcast_ref::<Self>().is_some_and(|o| o == self)
    }
}

impl<C: EventsHostCallbacks> EventsZonesHost for EventsAdapter<C> {
    fn current_characteristics(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<CharacteristicFacts>, Error> {
        np_rules_layers::current_characteristics(self.0.layer_host(), state, catalog, object)
    }

    fn active_source_abilities(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<ZoneActiveAbilities>, Error> {
        let read = np_rules_layers::CharacteristicRead::new(self.0.layer_host(), state, catalog);
        Ok(np_rules_layers::active_source_abilities(&read, object)?.map(|active| {
            ZoneActiveAbilities {
                registry_owner: active.registry_owner.id.clone(),
                programs: active.programs.into_iter().cloned().collect(),
            }
        }))
    }

    fn read_quantity_wide(
        &self,
        state: &State,
        catalog: &Catalog,
        quantity: &QueryQuantity,
        ctx: ZoneMatchContext,
        stage: ZoneReadStage,
    ) -> Result<Option<i64>, Error> {
        np_rules_layers::read_quantity_wide(
            self.0.layer_host(),
            state,
            catalog,
            quantity,
            from_zone_match_context(ctx),
            from_zone_read_stage(stage),
        )
    }

    fn select_battlefield(
        &self,
        state: &State,
        catalog: &Catalog,
        predicate: &ObjectPredicate,
        ctx: ZoneMatchContext,
    ) -> Result<Vec<ObjectRef>, Error> {
        np_rules_layers::select_battlefield(
            self.0.layer_host(),
            state,
            catalog,
            predicate,
            from_zone_match_context(ctx),
        )
    }

    fn is_enchantment_subtype(&self, subtype: &str) -> bool {
        np_rules_layers::is_enchantment_subtype(subtype)
    }

    fn is_current_resolving_spell(&self, state: &State, object: ObjectRef) -> bool {
        np_rules_layers::is_current_resolving_spell(state, object)
    }

    fn component_ability_active(
        &self,
        state: &State,
        source: ObjectRef,
        definition: &CardDefinition,
        ability: &str,
    ) -> bool {
        state.object(source).is_ok_and(|card| {
            np_rules_layers::component_ability_active(
                self.0.layer_host(),
                state,
                card,
                definition,
                ability,
            )
        })
    }

    fn stack_spell_color(&self, state: &State, object: ObjectRef) -> Option<Vec<ManaColor>> {
        np_rules_layers::stack_spell_color(state, object).map(|colors| colors.to_vec())
    }

    fn add_zone_object_keywords(
        &self,
        state: &mut State,
        catalog: &Catalog,
        recipient: ObjectRef,
        keywords: Vec<Keyword>,
    ) -> Result<(), Error> {
        np_rules_layers::add_zone_object_keywords(
            self.0.layer_host(),
            state,
            catalog,
            recipient,
            keywords,
        )
    }

    fn add_until_end_of_turn(
        &self,
        state: &mut State,
        catalog: &Catalog,
        recipient: ObjectRef,
        modifier: Modifier,
    ) -> Result<(), Error> {
        np_rules_layers::add_until_end_of_turn(
            self.0.layer_host(),
            state,
            catalog,
            recipient,
            modifier,
        )
    }

    fn kicker_counters_for(
        &self,
        spec: &KickerEntryCounterSpec,
        receipt: &PaidCostReceipt,
        cost: Option<&CostSpec>,
    ) -> Result<u32, Error> {
        self.0.artifacts_kicker_counters_for(spec, receipt, cost)
    }

    fn paid_cost_validate_for(
        &self,
        receipt: &PaidCostReceipt,
        cost: Option<&CostSpec>,
    ) -> Result<(), Error> {
        self.0.artifacts_paid_cost_validate_for(receipt, cost)
    }

    fn paid_cost_checked_addon_count(
        &self,
        receipt: &PaidCostReceipt,
        cost: Option<&CostSpec>,
        slot: CostSlotId,
    ) -> Result<u32, Error> {
        self.0
            .artifacts_paid_cost_checked_addon_count(receipt, cost, slot)
    }

    fn permits_foreign_exile_placement(
        &self,
        quote: &ChildQuote,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
        actor: SeatId,
    ) -> bool {
        self.0
            .scheduler_permits_foreign_exile_placement(quote, state, catalog, source, actor)
    }

    fn set_tapped(
        &self,
        state: &mut State,
        reference: ObjectRef,
        tapped: bool,
    ) -> Result<(), StateError> {
        state.set_tapped(self.0.state_host(), reference, tapped)
    }

    fn capture_departures(
        &self,
        state: &State,
        catalog: &Catalog,
        prior: &[ZoneDeparture],
        requests: BTreeMap<ObjectRef, (DepDepartureCause, ZoneDepartureDemand)>,
    ) -> Result<ZoneCapturedDepartures, EventError> {
        let converted: DepDepartureRequests = requests
            .into_iter()
            .map(|(object, (cause, demand))| (object, (cause, to_dep_departure_demand(demand))))
            .collect();
        let captured = np_rules_events_departures::events::departures::capture_batch(
            self, state, catalog, prior, converted,
        )?;
        Ok(ZoneCapturedDepartures(Box::new(captured)))
    }

    fn record_captured_departure(
        &self,
        state: &mut State,
        captures: &mut ZoneCapturedDepartures,
        subject: ObjectRef,
        event: EventId,
        destination: Zone,
        arrival: ObjectRef,
        include_event_time: bool,
    ) -> Result<(), EventError> {
        let Some(map) = captures.0.downcast_mut::<BTreeMap<
            ObjectRef,
            np_rules_events_departures::events::departures::CapturedDeparture,
        >>() else {
            return Err(EventError::Invalid("captured departures type mismatch"));
        };
        let Some(capture) = map.remove(&subject) else {
            return Ok(());
        };
        np_rules_events_departures::events::departures::record_captured(
            state,
            capture,
            event,
            destination,
            arrival,
            include_event_time,
        )
    }

    fn publish_selected_library_reveal(
        &self,
        state: &mut State,
        owner: SeatId,
        cards: &[ObjectRef],
        cause: Option<EventId>,
    ) -> Result<Option<EventId>, EventError> {
        np_rules_events_departures::events::library_disclosure::publish_selected_library_reveal(
            state, owner, cards, cause,
        )
    }

    fn shuffle_library_for_effect(
        &self,
        state: &mut State,
        owner: SeatId,
        cause: Option<EventId>,
    ) -> Result<EventId, EventError> {
        np_rules_events_departures::events::library_disclosure::shuffle_library_for_effect(
            self, state, owner, cause,
        )
    }

    fn commit_resolved_zone_moves(
        &self,
        state: &mut State,
        resolved: &ZoneResolvedZoneMoves,
    ) -> Result<Vec<ObjectRef>, StateError> {
        let converted = np_rules_state::host::ResolvedZoneMoves(
            resolved
                .movements()
                .iter()
                .map(|m| np_rules_state::host::ResolvedZoneMove {
                    reference: m.reference(),
                    origin: m.origin(),
                    owner: m.owner(),
                    commander: m.commander(),
                    destination: m.destination(),
                    library_position: m.library_position(),
                    play_permission: m.play_permission().cloned(),
                    resolving_exile_cast: m.is_resolving_exile_cast(),
                    controller: m.controller(),
                })
                .collect(),
        );
        state.commit_resolved_zone_moves(self.0.state_host(), &converted)
    }

    fn install_room_entry(
        &self,
        state: &mut State,
        catalog: &Catalog,
        object: ObjectRef,
        initial: Option<RoomDoor>,
    ) -> Result<(), StateError> {
        state.install_room_entry(catalog, object, initial)
    }

    fn install_face_down_manifest(
        &self,
        state: &mut State,
        object: ObjectRef,
    ) -> Result<(), StateError> {
        state.install_face_down_manifest(object)
    }

    fn install_face_down_form(
        &self,
        state: &mut State,
        catalog: &Catalog,
        object: ObjectRef,
        form: FaceDownForm,
        price: Option<ManaCost>,
    ) -> Result<(), StateError> {
        state
            .install_face_down_form(catalog, object, form, price)
            .map(|_| ())
    }

    fn attach_to_object(
        &self,
        state: &mut State,
        source: ObjectRef,
        target: ObjectRef,
    ) -> Result<(), StateError> {
        state.attach_to_object(self.0.state_host(), source, target)
    }

    fn attach_to_player(
        &self,
        state: &mut State,
        catalog: &Catalog,
        source: ObjectRef,
        target: SeatId,
    ) -> Result<(), StateError> {
        state.attach_to_player(self.0.state_host(), catalog, source, target)
    }

    fn install_bestowed_form(
        &self,
        state: &mut State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<(), StateError> {
        state.install_bestowed_form(catalog, object)
    }

    fn install_declared_back_face(
        &self,
        state: &mut State,
        catalog: &Catalog,
        object: ObjectRef,
        zone: Zone,
    ) -> Result<(), StateError> {
        state.install_declared_back_face(self.0.state_host(), catalog, object, zone)
    }

    fn install_transformed_entry(
        &self,
        state: &mut State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<(), StateError> {
        state.install_transformed_entry(catalog, object)
    }

    fn install_enchantment_return(
        &self,
        state: &mut State,
        object: ObjectRef,
        death: EventId,
    ) -> Result<(), StateError> {
        state.install_enchantment_return(object, death).map(|_| ())
    }

    fn commit_prepared(
        &self,
        state: &mut State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<(), StateError> {
        state.commit_prepared(catalog, object).map(|_| ())
    }

    fn install_entry_color(
        &self,
        state: &mut State,
        object: ObjectRef,
        color: ManaColor,
    ) -> Result<(), StateError> {
        state.install_entry_color(object, color)
    }

    fn install_entry_creature_type(
        &self,
        state: &mut State,
        object: ObjectRef,
        creature_type: &str,
    ) -> Result<(), StateError> {
        state.install_entry_creature_type(object, creature_type)
    }

    fn install_entry_player(
        &self,
        state: &mut State,
        object: ObjectRef,
        player: SeatId,
    ) -> Result<(), StateError> {
        state.install_entry_player(object, player)
    }

    fn install_entry_opponent(
        &self,
        state: &mut State,
        object: ObjectRef,
        opponent: SeatId,
    ) -> Result<(), StateError> {
        state.install_entry_opponent(object, opponent)
    }

    fn install_entry_siege_mode(
        &self,
        state: &mut State,
        object: ObjectRef,
        mode: SiegeMode,
    ) -> Result<(), StateError> {
        state.install_entry_siege_mode(object, mode)
    }

    fn reveal_hand_card_to(
        &self,
        state: &mut State,
        revealed: ObjectRef,
        controller: SeatId,
        viewers: &[SeatId],
    ) -> Result<(), EventError> {
        let hand_card = state.object_mut(revealed)?;
        if hand_card.zone != Zone::Hand || hand_card.owner != controller {
            return Err(EventError::Invalid(
                "revealed entry card is no longer in its controller's hand",
            ));
        }
        hand_card.revealed_to.extend(viewers.iter().copied());
        Ok(())
    }

    fn commit_counter_amounts(
        &self,
        state: &mut State,
        updates: &[ZoneCounterAmountUpdate],
    ) -> Result<(), StateError> {
        let local = from_zone_counter_updates(updates);
        state.commit_counter_amounts(&local)
    }

    fn mark_exile_designation(
        &self,
        state: &mut State,
        actor: SeatId,
        object: ObjectRef,
        kind: ExileDesignationKind,
    ) -> Result<(), StateError> {
        state.mark_exile_designation(actor, object, kind).map(|_| ())
    }

    fn mark_special_exile_face_down(
        &self,
        state: &mut State,
        object: ObjectRef,
        actor: SeatId,
        face_down: bool,
    ) -> Result<(), EventError> {
        let card = state.object_mut(object)?;
        if card.zone != Zone::Exile {
            return Err(EventError::Invalid(
                "special action did not arrive in exile",
            ));
        }
        if face_down {
            card.face_down = true;
            card.known_to = BTreeSet::from([actor]);
            card.revealed_to.clear();
        }
        Ok(())
    }

    fn bind_manifest_receipt(
        &self,
        state: &mut State,
        object: ObjectRef,
        event: EventId,
    ) -> Result<(), StateError> {
        state.bind_manifest_receipt(object, event)
    }

    fn install_disguised_stack_face(
        &self,
        state: &mut State,
        object: ObjectRef,
        actor: SeatId,
    ) -> Result<(), StateError> {
        state.install_disguised_stack_face(object, actor)
    }

    fn clear_stack_exile_on_departure(&self, state: &mut State, object: ObjectId) -> bool {
        state.clear_stack_exile_on_departure(object)
    }

    fn valid_play_permission_departure(
        &self,
        state: &State,
        permission: &ConsumedPlayPermission,
    ) -> bool {
        state.valid_play_permission_departure(self.0.state_host(), permission)
    }

    fn play_permission_consumed(
        &self,
        state: &State,
        permission: &ConsumedPlayPermission,
    ) -> bool {
        state.play_permission_consumed(self.0.state_host(), permission)
    }

    fn carry_stack_spell_color(&self, state: &mut State, from: ObjectRef, to: ObjectRef) {
        np_rules_layers::carry_stack_spell_color(state, from, to)
    }

    fn carry_suspend_haste(
        &self,
        state: &mut State,
        from: ObjectRef,
        to: ObjectRef,
        controller: SeatId,
    ) -> Result<(), Error> {
        np_rules_layers::carry_suspend_haste(self.0.layer_host(), state, from, to, controller)
    }

    fn install_reanimated_form(
        &self,
        state: &mut State,
        catalog: &Catalog,
        object: ObjectRef,
        form: ReanimatedForm,
    ) -> Result<(), Error> {
        np_rules_layers::install_reanimated_form(self.0.layer_host(), state, catalog, object, form)
    }

    fn prune_stale_modifiers(&self, state: &mut State) {
        let _ = np_rules_layers::prune_stale_modifiers(state);
    }

    fn bestowed_enchant(&self, catalog: &Catalog, card: &Card) -> Option<AuraEnchant> {
        np_rules_combat::attachments::bestowed_enchant(catalog, card)
    }

    fn validate_prepared_aura_attachment(
        &self,
        state: &State,
        catalog: &Catalog,
        spec: &AuraEnchant,
        prepared: &ZonePreparedAuraAttachment,
    ) -> Result<(), Error> {
        let local = np_rules_combat::attachments::PreparedAuraAttachment {
            source: prepared.source,
            origin: prepared.origin,
            controller: prepared.controller,
            recipient: prepared.recipient,
            placement: match prepared.placement {
                ZoneAuraPlacement::Spell => np_rules_combat::attachments::AuraPlacement::Spell,
                ZoneAuraPlacement::Effect => np_rules_combat::attachments::AuraPlacement::Effect,
            },
        };
        np_rules_combat::attachments::validate_prepared_aura_attachment(
            self.0.combat_host(),
            state,
            catalog,
            spec,
            &local,
        )
    }

    fn beginning_combat_receipt(&self, state: &State) -> Option<EventId> {
        np_rules_combat::combat::beginning_combat_receipt(state)
    }

    fn commit_attacking_entry(
        &self,
        state: &mut State,
        catalog: &Catalog,
        request: ZoneEnteringAttack,
    ) -> Result<(), Error> {
        let local = np_rules_combat::combat::EnteringAttack {
            controller: request.controller,
            arrival: request.arrival,
            arrival_event: request.arrival_event,
            combat: request.combat,
            aim: match request.aim {
                ZoneEntryAim::Chosen(r) => np_rules_combat::combat::EntryAim::Chosen(r),
                ZoneEntryAim::FromPaidAttacker(p) => {
                    np_rules_combat::combat::EntryAim::FromPaidAttacker(from_zone_paid_unblocked(p))
                }
            },
        };
        np_rules_combat::combat::commit_attacking_entry(
            self.0.combat_host(),
            state,
            catalog,
            local,
        )
        .map(|_| ())
    }

    fn cipher_authorizes_copy_cast_move(
        &self,
        state: &State,
        catalog: &Catalog,
        proposal: &ZoneProposal,
        creation: EventId,
    ) -> bool {
        self.0
            .effects_cipher_authorizes_copy_cast_move(state, catalog, proposal, creation)
    }

    fn day_night_enters_on_night_face(
        &self,
        state: &State,
        catalog: &Catalog,
        definition: &CardId,
        face_down: bool,
    ) -> bool {
        self.0
            .effects_day_night_enters_on_night_face(state, catalog, definition, face_down)
    }

    fn day_night_on_entry(
        &self,
        state: &mut State,
        catalog: &Catalog,
        object: ObjectRef,
        event: EventId,
    ) -> Result<(), Error> {
        self.0
            .effects_day_night_on_entry(state, catalog, object, event)
    }

    fn earthbend_record_zone_arrivals(&self, state: &mut State, arrivals: &[ZoneArrival]) {
        self.0
            .effects_earthbend_record_zone_arrivals(state, arrivals)
    }

    fn reconcile_departed_attachment_control(
        &self,
        state: &mut State,
        catalog: &Catalog,
        arrivals: &[ZoneArrival],
    ) -> Result<(), Error> {
        self.0
            .effects_reconcile_departed_attachment_control(state, catalog, arrivals)
    }

    fn is_reflexive_own_death_power(&self, ability: &AbilityDefinition) -> bool {
        use np_card_program::artifacts::instruction::OptionalPaymentCost;
        use np_card_program::artifacts::{
            AbilityKind, Operation, RecipientRef, TargetRequirement,
        };
        use np_card_program::event_spec::{
            Cardinality, SourceRoster, SubjectRelation, Timing, ZoneTiming,
        };
        let AbilityKind::Triggered { event } = &ability.kind else {
            return false;
        };
        let self_death = matches!(event.subscriptions(), [sub]
            if sub.source == SourceRoster::Battlefield && sub.cardinality == Cardinality::EachMember
                && sub.limit.is_none() && sub.intervening.is_none()
                && matches!(sub.timing, Timing::Zone {
                    transition: ZoneTiming::Dies, subject: SubjectRelation::Source, ..
                } | Timing::ZoneFiltered { transition: ZoneTiming::Dies, subject: SubjectRelation::Source, .. }));
        self_death
            && !ability.has_mode_shape()
            && ability.targets.is_empty()
            && ability.target_groups.is_empty()
            && matches!(ability.instructions.as_slice(), [
                Operation::OfferOptionalPayment {
                    payer: RecipientRef::Controller, cost: OptionalPaymentCost::PayEnergy { amount: 3 },
                    mandatory: false, then_body, else_body,
                },
            ] if else_body.is_empty() && matches!(then_body.as_slice(), [
                Operation::ReflexiveTrigger {
                    controller: RecipientRef::Controller, targets, target_groups, body,
                    target_schema_present: true, paid_x_binding: false, ..
                },
            ] if targets == &[TargetRequirement::AnyTarget] && target_groups.is_empty()
                && body == &[Operation::ReflexiveOwnDeathPowerDamage { target: 0 }]))
    }

    fn throne_validate_entry_option(
        &self,
        state: &State,
        catalog: &Catalog,
        options: &ZoneOptions,
        proposals: &[ZoneProposal],
    ) -> Result<(), Error> {
        self.0
            .effects_throne_validate_entry_option(state, catalog, options, proposals)
    }

    fn disguise_is_disguised_spell(&self, entry: &StackEntry) -> bool {
        self.0.actions_disguise_is_disguised_spell(entry)
    }

    fn disguise_turn_price(&self, definition: &CardDefinition) -> Option<ManaCost> {
        self.0.actions_disguise_turn_price(definition)
    }

    fn sneak_is_cast(&self, entry: &StackEntry) -> bool {
        self.0.actions_sneak_is_cast(entry)
    }

    fn sneak_proof(
        &self,
        state: &State,
        entry: &StackEntry,
    ) -> Result<Option<ZonePaidUnblockedDeparture>, Error> {
        Ok(self.0.actions_sneak_proof(state, entry)?.map(|p| {
            ZonePaidUnblockedDeparture {
                attacker: p.attacker,
                combat: p.combat,
                aim: p.aim,
                cause: p.cause,
            }
        }))
    }

    fn apply_intrinsic_entry_counters(
        &self,
        state: &mut State,
        catalog: &Catalog,
        arrived: ObjectRef,
        entry_event: EventId,
        counters: &[(CounterKind, u32)],
    ) -> Result<Vec<EventId>, EventError> {
        np_rules_events_core::entry::apply_intrinsic_entry_counters(
            self,
            state,
            catalog,
            arrived,
            entry_event,
            counters,
        )
    }

    fn assign_battle_entry_protector(
        &self,
        state: &mut State,
        catalog: &Catalog,
        arrived: ObjectRef,
        entry_event: EventId,
        protector: SeatId,
    ) -> Result<(), EventError> {
        np_rules_events_core::entry::assign_battle_entry_protector(
            self,
            state,
            catalog,
            arrived,
            entry_event,
            protector,
        )
    }

    fn record_entry_counters_with_catalog(
        &self,
        state: &mut State,
        catalog: &Catalog,
        arrived: ObjectRef,
        event: EventId,
        counter: CounterKind,
        amount: u32,
    ) -> Result<Option<EventId>, EventError> {
        np_rules_events_core::entry::record_entry_counters_with_catalog(
            self, state, catalog, arrived, event, counter, amount,
        )
    }

    fn apply_entry_life_payment(
        &self,
        state: &mut State,
        catalog: &Catalog,
        seat: SeatId,
        amount: u32,
        cause: Option<EventId>,
    ) -> Result<EventId, EventError> {
        np_rules_events_domains::life::apply_entry_life_payment(
            state, catalog, self, seat, amount, cause,
        )
    }

    fn mana_bundle_before(
        &self,
        state: &State,
        production: EventId,
        before: Option<EventId>,
        original: ManaBundle,
    ) -> ManaBundle {
        np_rules_events_domains::mana_production::mana_bundle_before(
            state, production, before, original,
        )
    }

    fn capture_entry(
        &self,
        state: &State,
        catalog: &Catalog,
        reference: ObjectRef,
    ) -> Result<Option<CharacteristicFacts>, EventError> {
        np_rules_events_occurrences::occurrences::capture_entry(self, state, catalog, reference)
    }

    fn capture_zone_before(
        &self,
        state: &State,
        catalog: &Catalog,
        departures: &[ZoneDeparture],
    ) -> Result<HostZoneBeforeWindow, EventError> {
        Ok(HostZoneBeforeWindow(Box::new(
            np_rules_events_occurrences::occurrences::capture_zone_before(
                self, state, catalog, departures,
            )?,
        )))
    }

    fn zone_before_needs_departure_counters(&self, window: &HostZoneBeforeWindow) -> bool {
        window
            .0
            .downcast_ref::<np_rules_events_occurrences::occurrences::ZoneBeforeWindow>()
            .is_some_and(
                np_rules_events_occurrences::occurrences::ZoneBeforeWindow::needs_departure_counters,
            )
    }

    fn zone_before_retain_death_facts(
        &self,
        window: &mut HostZoneBeforeWindow,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<(), EventError> {
        let Some(inner) = window
            .0
            .downcast_mut::<np_rules_events_occurrences::occurrences::ZoneBeforeWindow>()
        else {
            return Err(EventError::Invalid("zone before window type mismatch"));
        };
        inner.retain_death_facts(self, state, catalog, object)
    }

    fn zone_before_take_facts(
        &self,
        window: &mut HostZoneBeforeWindow,
        subject: ObjectRef,
    ) -> Option<CharacteristicFacts> {
        window
            .0
            .downcast_mut::<np_rules_events_occurrences::occurrences::ZoneBeforeWindow>()?
            .facts(subject)
    }

    fn zone_before_take_equipped(
        &self,
        window: &mut HostZoneBeforeWindow,
        subject: ObjectRef,
    ) -> Option<bool> {
        window
            .0
            .downcast_mut::<np_rules_events_occurrences::occurrences::ZoneBeforeWindow>()?
            .equipped(subject)
    }

    fn zone_before_needs_prior_blocking(
        &self,
        window: &HostZoneBeforeWindow,
        subject: ObjectRef,
    ) -> bool {
        window
            .0
            .downcast_ref::<np_rules_events_occurrences::occurrences::ZoneBeforeWindow>()
            .is_some_and(|w| w.needs_prior_blocking(subject))
    }

    fn publish_zone_subscriptions(
        &self,
        state: &mut State,
        catalog: &Catalog,
        before: HostZoneBeforeWindow,
        events: &[EventId],
    ) -> Result<(), EventError> {
        let inner = before
            .0
            .downcast::<np_rules_events_occurrences::occurrences::ZoneBeforeWindow>()
            .map_err(|_| EventError::Invalid("zone before window type mismatch"))?;
        np_rules_events_occurrences::occurrences::publish_zone_subscriptions(
            self, state, catalog, *inner, events,
        )
    }

    fn catalog_counts_filtered_deaths(&self, catalog: &Catalog) -> bool {
        np_rules_events_occurrences::occurrences::catalog_counts_filtered_deaths(catalog)
    }

    fn commit_departure_phase_returns(
        &self,
        state: &mut State,
        arrivals: &[ZoneArrival],
    ) -> Result<(), EventError> {
        np_rules_events_occurrences::occurrences::commit_departure_phase_returns(
            self, state, arrivals,
        )
    }

    fn discover_attachment_changed(
        &self,
        state: &mut State,
        catalog: &Catalog,
        event: EventId,
        attachment: ObjectRef,
        target_is_player: bool,
    ) -> Result<(), EventError> {
        np_rules_events_occurrences::occurrences::discover_attachment_changed(
            self,
            state,
            catalog,
            event,
            attachment,
            target_is_player,
        )
    }

    fn publish_timing_subscribers_with_read(
        &self,
        state: &mut State,
        catalog: &Catalog,
        event: EventId,
        zones: &[Zone],
        resolve: &mut dyn FnMut(
            &State,
            &Subscription,
            ZoneObserver,
        ) -> Result<Vec<TriggerContext>, EventError>,
    ) -> Result<(), EventError> {
        np_rules_events_occurrences::occurrences::publish_timing_subscribers_with_read(
            self,
            state,
            catalog,
            event,
            zones,
            |state, _, subscription, observer| {
                resolve(
                    state,
                    subscription,
                    ZoneObserver {
                        source: observer.source,
                        owner: observer.owner,
                        controller: observer.controller,
                        zone: observer.zone,
                    },
                )
            },
        )
    }

    fn record_entry_paid_method(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Option<EntryPaidMethod>, EventError> {
        np_rules_events_occurrences::occurrences::record_entry_paid_method(
            self, state, catalog, entry,
        )
    }

    fn source_programs(
        &self,
        state: &State,
        catalog: &Catalog,
        card: &Card,
    ) -> Result<Option<(CardDefinition, Vec<AbilityDefinition>)>, EventError> {
        let read = np_rules_events_occurrences::host::CharacteristicRead::new(self, state, catalog);
        Ok(
            np_rules_events_occurrences::occurrences::source_programs(&read, catalog, card)?
                .map(|(owner, abilities)| (owner.clone(), abilities.into_iter().cloned().collect())),
        )
    }

    fn publish_room_unlocked(
        &self,
        state: &mut State,
        catalog: &Catalog,
        cause: Option<EventId>,
        permanent: ObjectRef,
        door: RoomDoor,
        from_special_action: bool,
    ) -> Result<(), EventError> {
        np_rules_events_occurrences::occurrences::publish_room_unlocked(
            self,
            state,
            catalog,
            cause,
            permanent,
            door,
            from_special_action,
        )
    }

    fn enchantment_return_authorized(
        &self,
        state: &State,
        catalog: &Catalog,
        cause: Option<EventId>,
        death: EventId,
        object: ObjectRef,
    ) -> bool {
        np_rules_events_core::enchantment_return_authorized(
            self, state, catalog, cause, death, object,
        )
    }

    fn advance_entry_delays_at(
        &self,
        state: &mut State,
        event: EventId,
    ) -> Result<(), EventError> {
        np_rules_events_core::triggers::advance_entry_delays_at(self, state, event)
    }

    fn has_leave_to_exile(&self, state: &State, object: ObjectRef) -> bool {
        np_rules_events_core::triggers::reanimation::has_leave_to_exile(state, object)
    }

    fn opponent_dealt_damage_this_turn(
        &self,
        state: &State,
        controller: SeatId,
    ) -> Result<bool, EventError> {
        np_rules_events_occurrences::turn_occurrences::opponent_dealt_damage_this_turn(
            state, controller,
        )
    }

    fn record_created_tokens(
        &self,
        state: &mut State,
        creator: SeatId,
        arrivals: &[(ObjectRef, EventId)],
    ) -> Result<Option<EventId>, EventError> {
        np_rules_events_occurrences::turn_occurrences::record_created_tokens(
            state, creator, arrivals,
        )
    }

    fn replacement_order_next_offer(
        &self,
        candidates: Vec<ZoneCandidate>,
        apnap: &[SeatId],
        applied: &BTreeSet<Application>,
    ) -> Result<Option<ZoneReplacementOffer>, EventError> {
        let local: Vec<_> = candidates
            .into_iter()
            .map(|c| np_rules_events_core::replacement_order::Candidate {
                application: c.application,
                affected: c.affected,
                class: from_zone_replacement_class(c.class),
                optional: c.optional,
                shared_use: c.shared_use,
            })
            .collect();
        Ok(
            np_rules_events_core::replacement_order::next_offer(local, apnap, applied)?.map(|o| {
                ZoneReplacementOffer {
                    actor: o.actor,
                    choices: o.choices,
                }
            }),
        )
    }
}

impl<C: EventsHostCallbacks> EventsDeparturesHost for EventsAdapter<C> {
    fn current_characteristics(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<CharacteristicFacts>, Error> {
        np_rules_layers::current_characteristics(self.0.layer_host(), state, catalog, object)
    }

    fn active_source_abilities(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<DepActiveAbilities>, Error> {
        let read = np_rules_layers::CharacteristicRead::new(self.0.layer_host(), state, catalog);
        Ok(np_rules_layers::active_source_abilities(&read, object)?.map(|active| {
            DepActiveAbilities {
                registry_owner: active.registry_owner.id.clone(),
                programs: active.programs.into_iter().cloned().collect(),
            }
        }))
    }

    fn read_quantity(
        &self,
        state: &State,
        catalog: &Catalog,
        quantity: &QueryQuantity,
        ctx: DepMatchContext,
        stage: DepReadStage,
    ) -> Result<Option<i32>, Error> {
        np_rules_layers::read_quantity(
            self.0.layer_host(),
            state,
            catalog,
            quantity,
            from_dep_match_context(ctx),
            from_dep_read_stage(stage),
        )
    }

    fn read_source_stat(
        &self,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
        stat: EffectiveStat,
    ) -> Result<Option<i32>, Error> {
        np_rules_layers::read_target_stat(self.0.layer_host(), state, catalog, source, stat)
    }

    fn attachment_flags(
        &self,
        state: &State,
        catalog: &Catalog,
        card: &Card,
    ) -> (bool, bool, bool) {
        np_rules_layers::predicates::attachment_flags(self.0.layer_host(), state, catalog, card)
    }

    fn mana_value_of(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<u32>, Error> {
        np_rules_layers::predicates::mana_value_of(self.0.layer_host(), state, catalog, object)
    }

    fn current_fixed_mana_cost(
        &self,
        state: &State,
        catalog: &Catalog,
        card: &Card,
    ) -> Option<ManaCost> {
        np_rules_layers::current_fixed_mana_cost(self.0.layer_host(), state, catalog, card)
            .ok()
            .flatten()
    }

    fn bank_play_permissions(
        &self,
        state: &mut State,
        proof: &DepFaceUpExileProof,
    ) -> Result<Vec<PlayPermissionId>, StateError> {
        let state_proof = np_rules_state::host::FaceUpExileProof::new(
            proof.event(),
            proof.actor(),
            proof.price(),
            proof.issued_own_turn(),
            proof.duration(),
            proof.issued_turn(),
            proof.arrivals().to_vec(),
        );
        state.bank_play_permissions(self.0.state_host(), &state_proof)
    }

    fn set_tapped(
        &self,
        state: &mut State,
        reference: ObjectRef,
        tapped: bool,
    ) -> Result<(), StateError> {
        state.set_tapped(self.0.state_host(), reference, tapped)
    }

    fn clear_regeneration_damage(
        &self,
        state: &mut State,
        reference: ObjectRef,
    ) -> Result<(), StateError> {
        state.clear_regeneration_damage(reference)
    }

    fn commit_ordered_counter_amounts(
        &self,
        state: &mut State,
        updates: &[DepCounterAmountUpdate],
    ) -> Result<(), StateError> {
        let local = from_dep_counter_updates(updates);
        state.commit_ordered_counter_amounts(&local)
    }

    fn shuffle_library_under_top(
        &self,
        state: &mut State,
        owner: SeatId,
        top: &[ObjectRef],
    ) -> Result<(), StateError> {
        state.shuffle_library_under_top(owner, top)
    }

    fn reveal_exact_library_top(
        &self,
        state: &mut State,
        owner: SeatId,
        object: ObjectRef,
        event: EventId,
    ) -> Result<(), StateError> {
        state.reveal_exact_library_top(self.0.state_host(), owner, object, event)
    }

    fn attack_recipient_for_declaration(
        &self,
        state: &State,
        declaration: EventId,
        source: ObjectRef,
    ) -> Option<AttackRecipient> {
        np_rules_combat::combat::attack_recipient_for_declaration(state, declaration, source)
            .ok()
            .flatten()
    }

    fn validate_removal_from_combat(
        &self,
        state: &State,
        subject: ObjectRef,
    ) -> Result<(), Error> {
        np_rules_combat::combat::validate_removal_from_combat(state, subject)
    }

    fn remove_from_combat(&self, state: &mut State, subject: ObjectRef) -> Result<bool, Error> {
        np_rules_combat::combat::remove_from_combat(state, subject)
    }

    fn original_trigger_cause(
        &self,
        state: &State,
        entry: &StackEntry,
    ) -> Result<Option<EventId>, EventError> {
        self.0
            .scheduler_original_trigger_cause(state, entry)
            .map(Some)
            .map_err(EventError::Dependency)
    }

    fn ordered_removal_updates(
        &self,
        state: &State,
        counter: CounterKind,
        subjects: &[ObjectRef],
    ) -> Result<Vec<DepCounterAmountUpdate>, EventError> {
        Ok(
            np_rules_events_domains::counters::ordered_removal_updates(
                state,
                counter,
                subjects.iter().copied(),
            )?
            .into_iter()
            .map(|u| DepCounterAmountUpdate {
                object: u.object,
                counter: u.counter,
                before: u.before,
                after: u.after,
            })
            .collect(),
        )
    }

    fn capture_zone_before(
        &self,
        state: &State,
        catalog: &Catalog,
        departures: &[ZoneDeparture],
    ) -> Result<DepZoneBeforeWindow, EventError> {
        Ok(DepZoneBeforeWindow(Box::new(
            np_rules_events_occurrences::occurrences::capture_zone_before(
                self, state, catalog, departures,
            )?,
        )))
    }

    fn zone_before_needs_departure_counters(&self, window: &DepZoneBeforeWindow) -> bool {
        window
            .0
            .downcast_ref::<np_rules_events_occurrences::occurrences::ZoneBeforeWindow>()
            .is_some_and(
                np_rules_events_occurrences::occurrences::ZoneBeforeWindow::needs_departure_counters,
            )
    }

    fn zone_before_take_facts(
        &self,
        window: &mut DepZoneBeforeWindow,
        subject: ObjectRef,
    ) -> Option<CharacteristicFacts> {
        window
            .0
            .downcast_mut::<np_rules_events_occurrences::occurrences::ZoneBeforeWindow>()?
            .facts(subject)
    }

    fn zone_before_take_equipped(
        &self,
        window: &mut DepZoneBeforeWindow,
        subject: ObjectRef,
    ) -> Option<bool> {
        window
            .0
            .downcast_mut::<np_rules_events_occurrences::occurrences::ZoneBeforeWindow>()?
            .equipped(subject)
    }

    fn current_umbra_sources(
        &self,
        state: &State,
        catalog: &Catalog,
        wearer: ObjectRef,
    ) -> Result<Vec<DepUmbraLink>, Error> {
        let read = np_rules_combat::host::CharacteristicRead::new(
            state,
            catalog,
            self.0.combat_host(),
        );
        Ok(
            np_rules_combat::attachments::current_umbra_sources(&read, wearer)?
                .into_iter()
                .map(|link| DepUmbraLink {
                    aura: link.aura,
                    wearer: link.wearer,
                    aura_controller: link.aura_controller,
                    affected_controller: link.affected_controller,
                    attachment_timestamp: link.attachment_timestamp,
                    ability: link.ability,
                })
                .collect(),
        )
    }

    fn publish_prior_zone_subscriptions(
        &self,
        state: &mut State,
        before: DepZoneBeforeWindow,
        events: &[EventId],
    ) -> Result<(), EventError> {
        let inner = before
            .0
            .downcast::<np_rules_events_occurrences::occurrences::ZoneBeforeWindow>()
            .map_err(|_| EventError::Invalid("zone before window type mismatch"))?;
        np_rules_events_occurrences::occurrences::publish_prior_zone_subscriptions(
            self, state, *inner, events,
        )
    }

    fn attacking_opponent_for_exile(
        &self,
        state: &State,
        actor: SeatId,
        discovery: EventId,
    ) -> Option<SeatId> {
        np_rules_events_occurrences::occurrences::attacking_opponent_for_exile(
            state, actor, discovery,
        )
    }

    fn publish_discard_subscribers(
        &self,
        state: &mut State,
        catalog: &Catalog,
        event: EventId,
    ) -> Result<(), EventError> {
        np_rules_events_occurrences::occurrences::publish_discard_subscribers(
            self, state, catalog, event,
        )
    }

    fn publish_library_subscribers(
        &self,
        state: &mut State,
        catalog: &Catalog,
        event: EventId,
        result: DepCommittedLibraryAction,
    ) -> Result<(), EventError> {
        let local = np_rules_events_occurrences::events::CommittedLibraryAction {
            actor: result.actor,
            library_owner: result.library_owner,
            kind: result.kind,
            cause: result.cause,
        };
        np_rules_events_occurrences::occurrences::publish_library_subscribers(
            self, state, catalog, event, local,
        )
    }

    fn source_programs(
        &self,
        state: &State,
        catalog: &Catalog,
        card: &Card,
    ) -> Result<Option<(CardDefinition, Vec<AbilityDefinition>)>, EventError> {
        let read = np_rules_events_occurrences::host::CharacteristicRead::new(self, state, catalog);
        Ok(
            np_rules_events_occurrences::occurrences::source_programs(&read, catalog, card)?
                .map(|(owner, abilities)| (owner.clone(), abilities.into_iter().cloned().collect())),
        )
    }

    fn tracks_defended_attack(&self, ability: &AbilityDefinition) -> bool {
        np_rules_events_occurrences::occurrences::tracks_defended_attack(ability)
    }

    fn bound_enlist_donor(
        &self,
        state: &State,
        catalog: &Catalog,
        cause: EventId,
        source: ObjectRef,
        controller: SeatId,
        definition: &str,
        program: &str,
        require_live: bool,
    ) -> Option<ObjectRef> {
        np_rules_events_occurrences::occurrences::bound_enlist_donor(
            self,
            state,
            catalog,
            cause,
            source,
            controller,
            definition,
            program,
            require_live,
        )
    }

    fn exact_source_attack_power(&self, condition: &PublicCondition) -> Option<i32> {
        np_card_program::event_spec::subscriptions::exact_source_attack_power(condition)
    }

    fn append_committed_tap(
        &self,
        state: &mut State,
        plan: &DepTapPlan,
        cause: CommittedTapCause,
    ) -> Result<EventId, EventError> {
        let Some(inner) = plan.0.downcast_ref::<np_rules_events_domains::tap::TapPlan>() else {
            return Err(EventError::Invalid("tap plan type mismatch"));
        };
        np_rules_events_domains::tap::append_committed_tap(state, inner, cause)
    }

    fn publish_tap_observers(
        &self,
        state: &mut State,
        catalog: &Catalog,
        event: EventId,
        plan: &DepTapPlan,
        cause: CommittedTapCause,
    ) -> Result<bool, EventError> {
        let Some(inner) = plan.0.downcast_ref::<np_rules_events_domains::tap::TapPlan>() else {
            return Err(EventError::Invalid("tap plan type mismatch"));
        };
        np_rules_events_domains::tap::publish_tap_observers(state, catalog, self, event, inner, cause)
    }

    fn prepare_tap_plan(
        &self,
        state: &State,
        catalog: &Catalog,
        subject: ObjectRef,
        tapped: bool,
    ) -> Result<Option<DepTapPlan>, EventError> {
        Ok(
            np_rules_events_domains::tap::TapPlan::prepare(state, catalog, self, subject, tapped)?
                .map(|plan| DepTapPlan(Box::new(plan))),
        )
    }

    fn has_leave_to_exile(&self, state: &State, object: ObjectRef) -> bool {
        np_rules_events_core::triggers::reanimation::has_leave_to_exile(state, object)
    }

    fn is_step_begin(
        &self,
        state: &State,
        event: EventId,
        active: SeatId,
        step: Step,
    ) -> bool {
        np_rules_events_occurrences::turn_occurrences::is_step_begin(state, event, active, step)
    }

    fn replacement_order_next_offer(
        &self,
        candidates: Vec<DepCandidate>,
        apnap: &[SeatId],
        applied: &BTreeSet<Application>,
    ) -> Result<Option<DepReplacementOffer>, EventError> {
        let local: Vec<_> = candidates
            .into_iter()
            .map(|c| np_rules_events_core::replacement_order::Candidate {
                application: c.application,
                affected: c.affected,
                class: from_dep_replacement_class(c.class),
                optional: c.optional,
                shared_use: c.shared_use,
            })
            .collect();
        Ok(
            np_rules_events_core::replacement_order::next_offer(local, apnap, applied)?.map(|o| {
                DepReplacementOffer {
                    actor: o.actor,
                    choices: o.choices,
                }
            }),
        )
    }

    fn prepare_zone_with_options(
        &self,
        state: &State,
        catalog: &Catalog,
        proposals: Vec<ZoneProposal>,
        options: ZoneOptions,
    ) -> Result<Option<DepZoneDraftHandle>, EventError> {
        match np_rules_events_zones::events::zone::prepare_zone_with_options(
            self, state, catalog, proposals, options,
        )? {
            np_rules_events_zones::events::zone::ZoneProgress::Complete(draft) => {
                let proposals = draft.proposals().to_vec();
                Ok(Some(DepZoneDraftHandle::new(
                    proposals,
                    Box::new(ZoneDraftBox(draft)),
                )))
            }
            np_rules_events_zones::events::zone::ZoneProgress::Awaiting(_) => Ok(None),
        }
    }

    fn commit_zone_change_before_publication_with_demands(
        &self,
        state: &mut State,
        catalog: &Catalog,
        draft: DepZoneDraftHandle,
        demands: BTreeMap<ObjectRef, DepDepartureDemand>,
        together: &mut dyn FnMut(&mut State) -> Result<(), EventError>,
    ) -> Result<Vec<ZoneArrival>, EventError> {
        let real_draft = *draft
            .into_inner()
            .downcast::<np_rules_events_zones::events::zone::ZoneDraft>()
            .map_err(|_| EventError::Invalid("zone draft handle type mismatch"))?;
        let real_demands = demands
            .into_iter()
            .map(|(k, v)| (k, to_zone_departure_demand(v)))
            .collect();
        np_rules_events_zones::events::zone::commit_zone_change_before_publication_with_demands(
            self,
            state,
            catalog,
            real_draft,
            real_demands,
            together,
        )
    }

    fn move_zone_with_entry(
        &self,
        state: &mut State,
        catalog: &Catalog,
        proposal: ZoneProposal,
        entry: DepEntryRequirement,
    ) -> Result<ZoneArrival, EventError> {
        let zone_entry = match entry {
            DepEntryRequirement::Normal => np_rules_events_zones::events::EntryRequirement::Normal,
            DepEntryRequirement::Tapped => np_rules_events_zones::events::EntryRequirement::Tapped,
        };
        np_rules_events_zones::events::zone::move_zone_with_entry(
            self, state, catalog, proposal, zone_entry,
        )
    }
}
