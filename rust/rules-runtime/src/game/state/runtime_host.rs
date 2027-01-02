//! Zero-sized host adapter wiring `np-rules-state` back into `np-rules-native`.

use np_rules_state::host::{MatchContext, PreparedSoulbond, StateHost};

use crate::game::{
    actions,
    artifacts::{AbilityId, CardDefinition, Catalog, ManaCost, ObjectPredicate},
    combat,
    effects::{self, ControlEffect},
    events::{self, EventId},
    layers,
    scheduler,
    state::{
        ExileLink, ManaPool, ObjectRef, PermittedPlayPrice, PlayPermissionDuration, SeatId, State,
        StateError,
    },
    wire,
};

pub(crate) struct RuntimeStateHost;

impl StateHost for RuntimeStateHost {
    // -- scheduler --
    fn decision_owner(&self, state: &State) -> Option<SeatId> {
        scheduler::decision_owner(state)
    }

    fn decision_kind(&self, state: &State) -> Option<wire::DecisionKind> {
        scheduler::decision_kind(state)
    }

    fn has_departed_turn_visit_after(&self, state: &State, owner: SeatId, created: EventId) -> bool {
        scheduler::has_departed_turn_visit_after(state, owner, created)
    }

    fn validates_foreign_resolution_cast(
        &self,
        state: &State,
        catalog: &Catalog,
        reference: ObjectRef,
        controller: SeatId,
    ) -> bool {
        scheduler::child_cast::validates_foreign_resolution_cast(
            state, catalog, reference, controller,
        )
    }

    // -- layers --
    fn attached_goaders(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Vec<SeatId>, wire::Error> {
        use crate::game::state::{AttachmentTarget, StateExt as _, StateObjectsExt as _, Zone};
        let Ok(card) = state.require_battlefield_object(object) else {
            return Ok(Vec::new());
        };
        if card.phased_out || card.attachments.is_empty() {
            return Ok(Vec::new());
        }
        let read = layers::CharacteristicRead::new(state, catalog);
        let is_creature = read.current(object)?.is_some_and(|facts| {
            facts.types.contains(&crate::game::artifacts::CardType::Creature)
        });
        if !is_creature {
            return Ok(Vec::new());
        }
        let mut goaders = std::collections::BTreeSet::new();
        for &att_ref in &card.attachments {
            let Ok(att_card) = state.object(att_ref) else {
                continue;
            };
            if att_card.zone != Zone::Battlefield
                || att_card.phased_out
                || att_card.face_down
                || att_card.attached_to != Some(AttachmentTarget::Object(card.reference()))
                || !state.player(att_card.controller).is_ok_and(|p| p.in_game)
            {
                continue;
            }
            let Some(active) = layers::active_source_abilities(&read, att_ref)? else {
                continue;
            };
            let matched = active.programs.iter().any(|ability| {
                let crate::game::artifacts::AbilityKind::AttachedGoad { source_subtype } =
                    &ability.kind
                else {
                    return false;
                };
                let expected = match source_subtype {
                    crate::game::artifacts::AttachedGoadSubtype::Aura => "aura",
                    crate::game::artifacts::AttachedGoadSubtype::Equipment => "equipment",
                };
                active
                    .registry_owner
                    .subtypes
                    .iter()
                    .any(|subtype| subtype.eq_ignore_ascii_case(expected))
            });
            if matched {
                goaders.insert(att_card.controller);
            }
        }
        Ok(goaders.into_iter().collect())
    }

    fn current_characteristics(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<np_rules_state_data::layers::CharacteristicFacts>, wire::Error> {
        layers::current_characteristics(state, catalog, object)
    }

    fn matches_predicate(
        &self,
        facts: &np_rules_state_data::layers::CharacteristicFacts,
        predicate: &ObjectPredicate,
        ctx: MatchContext,
    ) -> bool {
        layers::matches(
            facts,
            predicate,
            layers::MatchContext {
                controller: ctx.controller,
                source: ctx.source,
            },
        )
    }

    fn has_granted_enchant_creature(&self, state: &State, reference: ObjectRef) -> bool {
        layers::has_granted_enchant_creature(state, reference)
    }

    fn expire_tapped_source_modifiers(&self, state: &mut State, reference: ObjectRef) {
        layers::expire_tapped_source_modifiers(state, reference);
    }

    fn expire_bound_land_source(
        &self,
        state: &mut State,
        reference: ObjectRef,
        for_zone_change: bool,
    ) {
        layers::expire_bound_land_source(state, reference, for_zone_change);
    }

    fn validate_layers_journal(&self, state: &State, catalog: &Catalog) -> Result<(), StateError> {
        layers::validate_journal(state, catalog)
            .map_err(|_| StateError::InvalidSnapshot("invalid continuous journal"))
    }

    fn prepare_soulbond(
        &self,
        state: &State,
        catalog: &Catalog,
        first: ObjectRef,
        second: ObjectRef,
        controller: SeatId,
    ) -> Result<PreparedSoulbond, wire::Error> {
        let prepared = layers::prepare_soulbond(
            &layers::CharacteristicRead::new(state, catalog),
            first,
            second,
            controller,
        )?;
        Ok(PreparedSoulbond {
            controller: prepared.controller,
            first: prepared.first,
            second: prepared.second,
        })
    }

    fn expired_soulbond_pairs(
        &self,
        state: &State,
        catalog: &Catalog,
    ) -> Result<Vec<np_rules_state_data::layers::SoulbondPair>, wire::Error> {
        layers::expired_soulbond_pairs(&layers::CharacteristicRead::new(state, catalog))
    }

    fn validate_soulbond_book(
        &self,
        state: &State,
        catalog: &Catalog,
    ) -> Result<(), wire::Error> {
        layers::validate_soulbond_book(&layers::CharacteristicRead::new(state, catalog))
    }

    // -- combat --
    fn begin_combat(&self, state: &mut State) {
        combat::begin_combat(state);
    }

    fn validate_removal_from_combat(
        &self,
        state: &State,
        reference: ObjectRef,
    ) -> Result<(), StateError> {
        combat::validate_removal_from_combat(state, reference).map_err(|_| {
            StateError::InvalidMutation("object cannot safely leave combat")
        })
    }

    fn remove_from_combat(
        &self,
        state: &mut State,
        reference: ObjectRef,
    ) -> Result<(), wire::Error> {
        combat::remove_from_combat(state, reference).map(|_| ())
    }

    // -- events --
    fn normalize_legacy_departures(&self, state: &mut State) -> Result<(), StateError> {
        use crate::game::events::EventStateExt as _;
        state
            .events
            .normalize_legacy_departures()
            .map_err(|_| StateError::InvalidSnapshot("invalid historical event departure history"))
    }

    fn install_verified_event_prefix(
        &self,
        state: &mut State,
        through: EventId,
    ) -> Result<(), StateError> {
        use crate::game::events::EventStateExt as _;
        state
            .events
            .install_verified_prefix(through)
            .map_err(|_| StateError::InvalidSnapshot("invalid verified event prefix"))
    }

    fn validate_events_for_state(
        &self,
        state: &State,
        catalog: &Catalog,
    ) -> Result<(), StateError> {
        use crate::game::events::EventStateExt as _;
        use crate::game::state::{StateExt as _, StatePureExt as _};
        state
            .events
            .validate()
            .and_then(|()| state.events.validate_catalog(catalog))
            .and_then(|()| state.events.validate_timing(state.turn_sequence()))
            .and_then(|()| events::validate_turn_occurrences(state))
            .and_then(|()| events::validate_regeneration_targets(state))
            .and_then(|()| events::validate_event_time(state, catalog))
            .and_then(|()| effects::day_night::validate_journal(state, catalog))
            .and_then(|()| effects::spell_grants::validate_journal(state, catalog))
            .and_then(|()| events::chosen_type::validate_journal(state, catalog))
            .and_then(|()| effects::static_payment::validate_history(state, catalog))
            .and_then(|()| actions::colored_life::validate_history(state, catalog))
            .and_then(|()| actions::printed_symbol::validate_history(state, catalog))
            .and_then(|()| effects::validate_optional_hand_redraw_history(&crate::game::effects::host_library::RuntimeEffectsLibraryHost, state, catalog))
            .map_err(|_| StateError::InvalidSnapshot("invalid event state"))
    }

    fn validate_player_speed_designations(
        &self,
        state: &State,
        catalog: &Catalog,
    ) -> Result<(), StateError> {
        events::player_speed::validate_designations(state, catalog)
    }

    fn validate_initiative_history(
        &self,
        state: &State,
        catalog: &Catalog,
    ) -> Result<(), StateError> {
        events::initiative::validate_history(state, catalog)
            .map_err(|_| StateError::InvalidSnapshot("initiative history or trigger changed"))
    }

    fn public_library_top_matches(
        &self,
        state: &State,
        event: EventId,
        owner: SeatId,
        occurrence: ObjectRef,
    ) -> bool {
        events::public_library_top_matches(state, event, owner, occurrence)
    }

    fn mana_bundle_before(
        &self,
        state: &State,
        id: EventId,
        skip: Option<EventId>,
        produced: [u32; 6],
    ) -> [u32; 6] {
        events::mana_bundle_before(state, id, skip, produced)
    }

    fn exact_mana_cost_payment(&self, spent: &ManaPool, price: &ManaCost) -> bool {
        events::exact_mana_cost_payment(spent, price)
    }

    fn historical_battlefield_control(
        &self,
        state: &State,
        event: EventId,
        permanent: ObjectRef,
        controller: SeatId,
    ) -> bool {
        events::historical_battlefield_control(state, event, permanent, controller)
    }

    fn enchantment_return_authorized(
        &self,
        state: &State,
        catalog: &Catalog,
        cause: Option<EventId>,
        death: EventId,
        graveyard: ObjectRef,
    ) -> bool {
        events::enchantment_return_authorized(state, catalog, cause, death, graveyard)
    }

    // -- actions --
    fn uses_native_mana_receipts(&self, state: &State) -> bool {
        actions::uses_native_mana_receipts(state)
    }

    fn disguise_turn_price(&self, definition: &CardDefinition) -> Option<ManaCost> {
        actions::disguise::turn_price(definition)
    }

    fn disguise_arrival(&self, state: &State, reference: ObjectRef) -> Option<EventId> {
        actions::disguise::arrival(state, reference)
    }

    fn is_disguised_spell(&self, entry: &scheduler::StackEntry) -> bool {
        actions::disguise::is_disguised_spell(entry)
    }

    fn validate_disguise_turn_receipt(
        &self,
        state: &State,
        catalog: &Catalog,
        event: EventId,
        permanent: ObjectRef,
        controller: SeatId,
        facts: &np_rules_state_data::layers::CharacteristicFacts,
        spent: &ManaPool,
    ) -> bool {
        actions::disguise::validate_turn_receipt(
            state, catalog, event, permanent, controller, facts, spent,
        )
    }

    fn validate_disguise_reveals(
        &self,
        state: &State,
        catalog: &Catalog,
    ) -> Result<(), StateError> {
        actions::disguise::validate_reveals(state, catalog)
    }

    fn validate_hand_special_exiles(
        &self,
        state: &State,
        catalog: &Catalog,
    ) -> Result<(), StateError> {
        actions::validate_hand_special_exiles(state, catalog)
    }

    fn validate_action_histories(
        &self,
        state: &State,
        catalog: &Catalog,
    ) -> Result<(), StateError> {
        actions::colored_life::validate_history(state, catalog)
            .and_then(|()| actions::printed_symbol::validate_history(state, catalog))
            .map_err(|_| StateError::InvalidSnapshot("invalid event state"))
    }

    // -- effects --
    fn validate_designations(&self, state: &State) -> Result<(), StateError> {
        use crate::game::effects::DesignationStateExt as _;
        state
            .designations
            .validate(state)
            .map_err(|_| StateError::InvalidSnapshot("invalid match designations"))
    }

    fn validate_dungeon_state(&self, state: &State) -> Result<(), StateError> {
        use crate::game::effects::DungeonStateExt as _;
        if let Some(dungeon) = &state.dungeon_state {
            dungeon
                .validate(state)
                .map_err(|_| StateError::InvalidSnapshot("invalid dungeon state"))?;
        }
        Ok(())
    }

    fn validate_dungeon_rooms_history(
        &self,
        catalog: &Catalog,
        state: &State,
    ) -> Result<(), StateError> {
        effects::dungeon::rooms::validate_history(catalog, state)
            .map_err(|_| StateError::InvalidSnapshot("dungeon history or command source changed"))
    }

    fn validate_spell_name_ledger(
        &self,
        state: &State,
        catalog: &Catalog,
    ) -> Result<(), StateError> {
        use crate::game::effects::SpellNameLedgerExt as _;
        use crate::game::state::{StateExt as _, StatePureExt as _};
        if let Some(ledger) = state.spell_name_ledger() {
            np_rules_effects_permissions::spell_names::SpellNameLedgerExt::validate(
                ledger,
                &crate::game::effects::host_rules::RuntimeEffectsRulesHost,
                state,
                catalog,
            )
            .map_err(|_| StateError::InvalidSnapshot("invalid spell name history"))?;
        }
        Ok(())
    }

    fn validate_effect_histories(
        &self,
        state: &State,
        catalog: &Catalog,
    ) -> Result<(), StateError> {
        effects::day_night::validate_journal(state, catalog)
            .and_then(|()| effects::spell_grants::validate_journal(state, catalog))
            .and_then(|()| effects::static_payment::validate_history(state, catalog))
            .and_then(|()| effects::validate_optional_hand_redraw_history(&crate::game::effects::host_library::RuntimeEffectsLibraryHost, state, catalog))
            .map_err(|_| StateError::InvalidSnapshot("invalid event state"))
    }

    fn validate_control_journal(
        &self,
        state: &State,
        catalog: &Catalog,
    ) -> Result<(), StateError> {
        effects::validate_control_journal(state, catalog, &state.control_effects)
            .map_err(|_| StateError::InvalidSnapshot("invalid control journal"))
    }

    fn is_attached_source_control(&self, effect: &ControlEffect) -> bool {
        effects::gain_control::is_attached_source_control(effect)
    }

    fn synchronize_control_effects(&self, state: &mut State) -> Result<(), StateError> {
        let mut journal = std::mem::take(&mut state.control_effects);
        let result = effects::synchronize_control_effects(&crate::game::effects::host_permanents::RuntimeEffectsPermanentsHost, state, &mut journal, None);
        state.control_effects = journal;
        result
            .map(|_| ())
            .map_err(|_| StateError::InvalidMutation("failed to synchronize control effects"))
    }

    fn valid_cipher_encoding(&self, state: &State, catalog: &Catalog, link: ExileLink) -> bool {
        effects::cipher::valid_encoding(state, catalog, link)
    }

    fn controller_at_payment(
        &self,
        state: &State,
        event: EventId,
        source: ObjectRef,
    ) -> Option<SeatId> {
        effects::static_payment::controller_at_payment(state, event, source)
    }

    fn is_printed_case(&self, definition: &CardDefinition) -> bool {
        effects::cases::is_printed_case(definition)
    }

    fn has_siege_back_spell(&self, definition: &CardDefinition) -> bool {
        effects::siege_defeat::back_spell(definition).is_some()
    }

    fn face_up_exile_proof_matches_timing(
        &self,
        state: &State,
        event: EventId,
        actor: SeatId,
        object: ObjectRef,
        price: PermittedPlayPrice,
        issued_own_turn: u64,
        duration: PlayPermissionDuration,
        issued_turn: Option<u64>,
    ) -> bool {
        events::face_up_exile_proof_matches_timing(
            state,
            event,
            actor,
            object,
            price,
            issued_own_turn,
            duration,
            issued_turn,
        )
    }
}
