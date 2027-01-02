//! Zero-sized host adapters wiring `np-rules-view` back into `np-rules-native`.

use std::sync::Arc;

use np_rules_view::host::{
    ActionAdvice, ActiveYieldView, AuthorizedLibraryPrompt, AuthorizedPrivatePrompt,
    BrowserGameHost, DeclarationSlot, EventScope, EventTimeStamp, MatchContext,
    OpeningDecisionKind, OpeningDecisionScope, PaymentQuoteSummary, PrivateDrawOccurrence,
    PriorityContext, QuoteDomainUpdate, QuotedPrice, QuotedSlotDomain, StaticPermissionSource,
    SubmitTransition, TombPrompt, ViewHost,
};

use crate::game::{
    Game,
    actions::{self, DeclarationSlot as RtDeclarationSlot, QuotedSlotDomain as RtQuotedSlotDomain},
    artifacts::{
        AbilityDefinition, CardDefinition, CardId, CardPrinting, CardType, Catalog, ManaColor,
        Operation, cost::ModeId, object_predicate::ObjectPredicate, protection::ProtectionQuality,
    },
    combat,
    effects::{self, static_permissions::StaticPermissionSource as RtStaticPermissionSource},
    events::{self, Event, EventId, EventScope as RtEventScope, ZoneChoice},
    layers,
    scheduler::{
        self, DecisionRole, OpeningDecisionKind as RtOpeningDecisionKind, PriorityEdit,
        PriorityStatus, ProgramRef, StackEntry, TurnState,
    },
    state::{
        Card, CardExt as _, CardObjectsExt as _, CommanderDesignationId, ExileDesignationKind,
        FaceDownForm, GameConfigExt as _, ObjectRef, SeatId, SiegeMode, State,
        StateExileLinksExt as _, StateExileLinksPureExt as _, StateExt as _,
        StateLibraryDisclosureExt as _, StateLibraryDisclosurePureExt as _, StateLibraryExt as _,
        StateLibraryPureExt as _, StateObjectFormsExt as _, StateObjectFormsPureExt as _,
        StateObjectsExt as _, StateObjectsPureExt as _, StatePlayPermissionsExt as _,
        StatePlayPermissionsPureExt as _, StatePureExt as _, StateRegistrationExt as _,
        StateRegistrationPureExt as _,
    },
    wire::{
        ChoiceValue, Command, Error, ErrorCode, Offer, OfferId, PaymentQuoteRequest, Viewer,
    },
};

pub(crate) struct RuntimeViewHost;

impl ViewHost for RuntimeViewHost {
    // --- Scheduler ---
    fn decision_role(&self, state: &State, viewer: SeatId) -> Result<Option<DecisionRole>, Error> {
        scheduler::decision_role(state, viewer)
    }

    fn opening_decision_scope(
        &self,
        state: &State,
        viewer: SeatId,
    ) -> Result<Option<OpeningDecisionScope>, Error> {
        Ok(scheduler::opening_decision_scope(state, viewer)?.map(|s| OpeningDecisionScope {
            kind: match s.kind {
                RtOpeningDecisionKind::Declare => OpeningDecisionKind::Declare,
                RtOpeningDecisionKind::Bottom => OpeningDecisionKind::Bottom,
            },
            simultaneous: s.simultaneous,
            round: s.round,
            penalty: s.penalty,
        }))
    }

    fn library_prompt<'a>(
        &self,
        catalog: &Catalog,
        state: &'a State,
        viewer: SeatId,
    ) -> Result<Option<(OfferId, AuthorizedLibraryPrompt)>, Error> {
        Ok(scheduler::library_prompt(catalog, state, viewer)?.map(|(offer, p)| {
            (
                offer,
                AuthorizedLibraryPrompt {
                    owner: p.owner,
                    instruction: p.instruction,
                    observed: p.observed,
                },
            )
        }))
    }

    fn private_selection_prompt(
        &self,
        catalog: &Catalog,
        state: &State,
        viewer: SeatId,
    ) -> Result<Option<(OfferId, AuthorizedPrivatePrompt)>, Error> {
        Ok(
            scheduler::private_selection_prompt(catalog, state, viewer)?.map(|(offer, p)| {
                (
                    offer,
                    AuthorizedPrivatePrompt {
                        owner: p.owner,
                        operand: p.operand,
                        ordered: p.ordered,
                        observed: p.observed,
                    },
                )
            }),
        )
    }

    fn entry_prompt<'a>(
        &self,
        catalog: &Catalog,
        state: &'a State,
        viewer: SeatId,
    ) -> Result<Option<(OfferId, &'a ZoneChoice)>, Error> {
        scheduler::entry_prompt(catalog, state, viewer)
    }

    fn tomb_prompt(
        &self,
        catalog: &Catalog,
        state: &State,
        viewer: SeatId,
    ) -> Result<Option<TombPrompt>, Error> {
        Ok(scheduler::tomb_prompt(catalog, state, viewer)?.map(|p| TombPrompt {
            title: p.title,
            prior: p.prior,
        }))
    }

    fn priority_pass_count(&self, state: &State) -> usize {
        scheduler::priority_pass_count(state)
    }

    fn turn<'a>(&self, state: &'a State) -> &'a TurnState {
        scheduler::turn(state)
    }

    fn priority_auto_pass_empty(&self, state: &State) -> bool {
        scheduler::priority_auto_pass_empty(state)
    }

    fn active_yield_for_seat(&self, state: &State, seat: SeatId) -> Option<ActiveYieldView> {
        scheduler::active_yield_for_seat(state, seat)
            .and_then(|v| serde_json::to_value(v).ok())
            .map(ActiveYieldView)
    }

    fn manual_active_main(&self, state: &State, seat: SeatId) -> bool {
        scheduler::manual_active_main(state, seat)
    }

    fn decision_owner(&self, state: &State) -> Option<SeatId> {
        scheduler::decision_owner(state)
    }

    fn miracle_reveal_source(&self, state: &State, viewer: SeatId) -> Option<ObjectRef> {
        scheduler::miracle_reveal_source(state, viewer)
    }

    fn miracle_public_hand_source(
        &self,
        state: &State,
        catalog: &Catalog,
        reference: ObjectRef,
    ) -> bool {
        scheduler::miracle::public_hand_source(state, catalog, reference)
    }

    fn stack<'a>(&self, state: &'a State) -> &'a [StackEntry] {
        scheduler::stack(state)
    }

    fn public_stack_card<'a>(
        &self,
        catalog: &'a Catalog,
        state: &State,
        entry: &StackEntry,
    ) -> Option<&'a CardDefinition> {
        scheduler::public_stack_card(catalog, state, entry)
    }

    fn stack_note<'a>(
        &self,
        state: &'a State,
        entry: &StackEntry,
        author: SeatId,
    ) -> Option<&'a str> {
        scheduler::stack_note(state, entry, author).map(|n| n.text.as_str())
    }

    fn equivalent_trigger_order(
        &self,
        catalog: &Catalog,
        state: &State,
        viewer: SeatId,
    ) -> Result<Option<Vec<ChoiceValue>>, Error> {
        scheduler::equivalent_trigger_order(catalog, state, viewer)
    }

    fn trigger_order_previews(
        &self,
        state: &State,
        viewer: SeatId,
    ) -> Vec<(ChoiceValue, ObjectRef)> {
        scheduler::trigger_order_previews(state, viewer)
    }

    fn priority_context(&self, state: &State, actor: SeatId) -> PriorityContext {
        let ctx = scheduler::priority_context(state, actor);
        PriorityContext {
            is_active_player: ctx.is_active_player,
            in_main_phase: ctx.in_main_phase,
            stack_is_empty: ctx.stack_is_empty,
        }
    }

    fn optional_effect_body<'a>(
        &self,
        catalog: &'a Catalog,
        state: &State,
        seat: SeatId,
    ) -> Option<(OfferId, &'a [Operation])> {
        scheduler::optional_effect_body(catalog, state, seat)
    }

    fn is_cascade_program(&self, program: &ProgramRef) -> bool {
        scheduler::cascade::is_program(program)
    }

    fn is_inherent_speed_program(&self, program: &ProgramRef) -> bool {
        events::player_speed::is_inherent_program(program)
    }

    fn is_library_remainder_order(&self, slot_id: &str) -> bool {
        scheduler::replies::is_library_remainder_order(slot_id)
    }

    // --- Combat ---
    fn public_damage_step(&self, state: &State) -> (u8, bool) {
        combat::public_damage_step(state)
    }

    fn protected_from(
        &self,
        protection: &[ProtectionQuality],
        source_is_creature: bool,
        source_colors: &[ManaColor],
    ) -> Option<bool> {
        let mut bits = 0u8;
        for color in source_colors
            .iter()
            .filter(|&&c| c != ManaColor::Colorless)
        {
            bits |= 1u8 << color.index();
        }
        let colors = events::SourceColors(bits);
        let source = combat::protection::ProtectionSource::new(source_is_creature, colors);
        combat::protection::protected_from(protection, Some(source)).ok()
    }

    fn declaration_slot_id(&self, source: ObjectRef) -> String {
        combat::declaration_slot_id(source)
    }

    fn parse_attack_aim_option_id(
        &self,
        id: &str,
    ) -> Option<(ObjectRef, np_rules_state_data::combat::AttackedPermanentKind)> {
        combat::parse_attack_aim_option_id(id)
    }

    // --- Events ---
    fn event_tail(&self, state: &State) -> EventId {
        events::tail(state)
    }

    fn event_time(&self, state: &State, event: EventId) -> Option<EventTimeStamp> {
        events::event_time(state, event).map(|t| EventTimeStamp {
            revision: t.revision,
            turn_sequence: t.turn_sequence,
            active_player: t.active_player,
            phase: t.phase,
            step: t.step,
            step_occurrence: t.step_occurrence,
        })
    }

    fn event_journal<'a>(&self, state: &'a State) -> &'a [Event] {
        events::journal(state)
    }

    fn event_scope(&self, event: &Event) -> EventScope {
        match events::event_scope(event) {
            RtEventScope::Public => EventScope::Public,
            RtEventScope::Seat(s) => EventScope::Seat(s),
            RtEventScope::Internal => EventScope::Internal,
        }
    }

    fn owner_draw_occurrence(
        &self,
        state: &State,
        viewer: &Viewer,
        event: EventId,
    ) -> Option<PrivateDrawOccurrence> {
        events::owner_draw_occurrence(state, viewer, event).map(|o| PrivateDrawOccurrence {
            event: o.event,
            object: o.object,
            definition: o.definition,
            facts: o.facts,
            reason: format!("{:?}", o.reason),
        })
    }

    fn event_at<'a>(&self, state: &'a State, id: EventId) -> Option<&'a Event> {
        events::event_at(state, id)
    }

    fn drawn_card_matches(
        &self,
        state: &State,
        owner: SeatId,
        card: ObjectRef,
        event: EventId,
    ) -> bool {
        events::drawn_card_matches(state, owner, card, event)
    }

    // --- Actions ---
    fn is_disguised_spell(&self, entry: &StackEntry) -> bool {
        actions::disguise::is_disguised_spell(entry)
    }

    fn offered_modal_branches<'a>(
        &self,
        offer: &'a Offer,
        ability: &'a AbilityDefinition,
    ) -> Vec<&'a np_rules_state_data::artifacts::ModeDefinition> {
        actions::offered_modal_branches(offer, ability).collect()
    }

    fn offer_advice(
        &self,
        state: &State,
        catalog: &Catalog,
        actor: SeatId,
        context: PriorityContext,
        offer: &Offer,
    ) -> Result<Option<ActionAdvice>, Error> {
        let rt_ctx = actions::PriorityContext {
            is_active_player: context.is_active_player,
            in_main_phase: context.in_main_phase,
            stack_is_empty: context.stack_is_empty,
        };
        Ok(
            actions::offer_advice(state, catalog, actor, rt_ctx, offer)?.map(|a| ActionAdvice {
                is_mana: a.is_mana,
                tap_source: a.tap_source,
                sacrifice_source: a.sacrifice_source,
                mana_cost: a.mana_cost,
            }),
        )
    }

    fn target_index(&self, slot_id: &str) -> Option<usize> {
        actions::target_index(slot_id)
    }

    fn offers_paid_kicker(&self, offer: &Offer) -> bool {
        actions::offers_paid_kicker(offer)
    }

    fn requires_declaration_quote(&self, offer: &Offer) -> bool {
        actions::requires_declaration_quote(offer)
    }

    fn mode_id(&self, choice: &ChoiceValue) -> Option<ModeId> {
        actions::mode_id(choice)
    }

    fn offer_quote_dependencies(&self, offer: &Offer) -> Vec<(String, Vec<String>)> {
        actions::offer_quote_dependencies(offer)
    }

    fn declaration_slot(&self, slot: &str) -> Option<DeclarationSlot> {
        actions::declaration_slot(slot).map(|s| match s {
            RtDeclarationSlot::Mode => DeclarationSlot::Mode,
            RtDeclarationSlot::X => DeclarationSlot::X,
            RtDeclarationSlot::TargetGroup(g) => DeclarationSlot::TargetGroup(g),
            RtDeclarationSlot::DamageShare { group, occurrence } => {
                DeclarationSlot::DamageShare { group, occurrence }
            }
            RtDeclarationSlot::Addon(c) => DeclarationSlot::Addon(c),
            RtDeclarationSlot::PriceOption => DeclarationSlot::PriceOption,
        })
    }

    // --- Layers ---
    fn current_characteristics(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<np_rules_state_data::layers::CharacteristicFacts>, Error> {
        layers::current_characteristics(state, catalog, object)
    }

    fn active_source_abilities<'a>(
        &self,
        state: &State,
        catalog: &'a Catalog,
        object: ObjectRef,
    ) -> Result<Option<(&'a CardDefinition, Vec<AbilityDefinition>)>, Error> {
        let Some(active) = layers::active_source_abilities(
            &layers::CharacteristicRead::new(state, catalog),
            object,
        )?
        else {
            return Ok(None);
        };
        let owner = catalog.card(&active.registry_owner.id).ok_or_else(|| {
            Error::new(
                ErrorCode::InvalidState,
                format!("unknown active source owner definition: {}", active.registry_owner.id),
            )
        })?;
        Ok(Some((owner, active.programs.into_iter().cloned().collect())))
    }

    fn matches_predicate(
        &self,
        facts: &np_rules_state_data::layers::CharacteristicFacts,
        predicate: &ObjectPredicate,
        context: MatchContext,
    ) -> bool {
        layers::matches(
            facts,
            predicate,
            layers::MatchContext {
                controller: context.controller,
                source: context.source,
            },
        )
    }

    fn matches_with_state(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
        predicate: &ObjectPredicate,
        context: MatchContext,
    ) -> Result<bool, Error> {
        let card = state.object(object)?;
        let Some(facts) = layers::current_characteristics(state, catalog, object)? else {
            return Ok(false);
        };
        Ok(layers::predicates::matches_with_state(
            state,
            catalog,
            card,
            &facts,
            predicate,
            layers::MatchContext {
                controller: context.controller,
                source: context.source,
            },
        ))
    }

    fn select_battlefield(
        &self,
        state: &State,
        catalog: &Catalog,
        query: &ObjectPredicate,
        context: MatchContext,
    ) -> Result<Vec<ObjectRef>, Error> {
        layers::select_battlefield(
            state,
            catalog,
            query,
            layers::MatchContext {
                controller: context.controller,
                source: context.source,
            },
        )
    }

    fn component_ability_active(
        &self,
        state: &State,
        card: &Card,
        owner: &CardDefinition,
        ability_id: &str,
    ) -> bool {
        layers::component_ability_active(state, card, owner, ability_id)
    }

    fn live_soulbond_partner(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<ObjectRef>, Error> {
        layers::live_soulbond_partner(&layers::CharacteristicRead::new(state, catalog), object)
    }

    fn printed_mana_value(&self, definition: &CardDefinition) -> u32 {
        layers::printed_mana_value(definition)
    }

    // --- Effects / Permissions ---
    fn public_group_destruction(
        &self,
        state: &State,
        catalog: &Catalog,
        entry: &StackEntry,
    ) -> Result<Vec<ObjectRef>, Error> {
        effects::public_group_destruction(state, catalog, entry)
    }

    fn visible_library_top_for_viewer(
        &self,
        state: &State,
        viewer: Viewer,
        owner: SeatId,
        sources: &[StaticPermissionSource],
    ) -> Option<ObjectRef> {
        let rt: Vec<RtStaticPermissionSource> = sources
            .iter()
            .map(|s| RtStaticPermissionSource {
                source: s.source,
                controller: s.controller,
                permission: s.permission.clone(),
            })
            .collect();
        effects::static_permissions::visible_library_top_for_viewer(state, viewer, owner, &rt)
    }

    fn is_hand_publicly_visible_to_viewer(
        &self,
        state: &State,
        viewer: Viewer,
        owner: SeatId,
        sources: &[StaticPermissionSource],
    ) -> bool {
        let rt: Vec<RtStaticPermissionSource> = sources
            .iter()
            .map(|s| RtStaticPermissionSource {
                source: s.source,
                controller: s.controller,
                permission: s.permission.clone(),
            })
            .collect();
        effects::static_permissions::is_hand_publicly_visible_to_viewer(state, viewer, owner, &rt)
    }

    // --- State helpers ---
    fn is_prepared(&self, card: &Card) -> bool {
        card.is_prepared()
    }

    fn permanent_case_solved(&self, card: &Card) -> bool {
        card.permanent_statuses().case_solved
    }

    fn world_supertype_timestamp(&self, card: &Card) -> Option<u64> {
        card.world_supertype_timestamp()
    }

    fn live_programs<'a>(
        &self,
        definition: &'a CardDefinition,
        card: &Card,
    ) -> Vec<&'a AbilityDefinition> {
        use crate::game::artifacts::CardDefinitionExt as _;
        definition.live_programs(card).into_iter().collect()
    }

    fn has_library_top_life_play_turn(&self, state: &State, seat: SeatId) -> bool {
        state.has_library_top_life_play_turn(seat)
    }

    fn top_of_library(&self, state: &State, seat: SeatId) -> Option<ObjectRef> {
        state.top_of_library(seat)
    }

    fn departed_life(&self, state: &State, seat: SeatId) -> Option<i32> {
        state.departed_life(seat)
    }

    fn library_candidate<'a>(
        &self,
        state: &'a State,
        owner: SeatId,
        object: ObjectRef,
    ) -> Result<&'a Card, Error> {
        state.library_candidate(owner, object).map_err(Into::into)
    }

    fn library_top_is_revealed(&self, state: &State, object: ObjectRef) -> bool {
        state.library_top_is_revealed(object)
    }

    fn library_known_to(&self, state: &State, seat: SeatId, object: ObjectRef) -> bool {
        state.library_known_to(seat, object)
    }

    fn face_down_form(&self, state: &State, object: ObjectRef) -> Option<FaceDownForm> {
        state.face_down_form(object)
    }

    fn exile_designation_kind(
        &self,
        state: &State,
        object: ObjectRef,
    ) -> Option<ExileDesignationKind> {
        state.exile_designation(object).map(|d| d.kind)
    }

    fn public_encoded_host(&self, state: &State, object: ObjectRef) -> Option<ObjectRef> {
        state.public_encoded_host(object)
    }

    fn copied_token_form_present(&self, state: &State, object: ObjectRef) -> bool {
        state.copied_token_form(object).is_some()
    }

    fn controlled_since_own_turn_start(&self, state: &State, card: &Card) -> Option<bool> {
        state.controlled_since_own_turn_start(card).ok()
    }

    fn synthetic_token_info(
        &self,
        state: &State,
        object: ObjectRef,
    ) -> Option<(String, Vec<CardType>, (i32, i32), Vec<ManaColor>)> {
        let form = state.synthetic_token_form(object)?;
        Some((
            form.name(),
            form.card_types().to_vec(),
            (0, 0),
            form.colors().to_vec(),
        ))
    }

    fn registered_printing<'a>(
        &self,
        state: &'a State,
        catalog: &'a Catalog,
        object: ObjectRef,
    ) -> Option<&'a CardPrinting> {
        state.registered_printing(catalog, object)
    }

    fn chosen_siege_mode(&self, state: &State, object: ObjectRef) -> Option<SiegeMode> {
        state.chosen_siege_mode(object)
    }

    fn soulbond_pairs_empty(&self, state: &State) -> bool {
        state.soulbond_pairs().is_empty()
    }

    fn uses_commander_designation(&self, state: &State) -> bool {
        use crate::game::combat::CombatRuleModesExt as _;
        state
            .rules_profile()
            .combat_modes()
            .uses_commander_designation()
    }

    fn commander_definition(
        &self,
        state: &State,
        id: CommanderDesignationId,
    ) -> Option<CardId> {
        state.commander_definition(id).map(str::to_owned)
    }

    fn starting_player(&self, state: &State) -> SeatId {
        state.starting_player()
    }

    fn effective_first_player_draws(&self, state: &State, seats: usize) -> bool {
        state.config().effective_first_player_draws(seats)
    }

    fn effective_free_mulligans(&self, state: &State, seats: usize) -> u32 {
        state.config().effective_free_mulligans(seats)
    }
}

fn convert_quote(quote: actions::PaymentQuote) -> PaymentQuoteSummary {
    PaymentQuoteSummary {
        can_finish: quote.can_finish,
        next: quote.next,
        price: quote.price.map(|p| QuotedPrice {
            generic: p.generic,
            colored: p.colored,
        }),
        updates: quote
            .updates
            .into_iter()
            .map(|u| QuoteDomainUpdate {
                slot: u.slot,
                domain: match u.domain {
                    RtQuotedSlotDomain::Unchanged => QuotedSlotDomain::Unchanged,
                    RtQuotedSlotDomain::Inactive => QuotedSlotDomain::Inactive,
                    RtQuotedSlotDomain::Constrained { min, max, options } => {
                        QuotedSlotDomain::Constrained { min, max, options }
                    }
                },
            })
            .collect(),
    }
}

pub(super) struct ReadGameHost<'a>(pub(super) &'a Game);

impl BrowserGameHost for ReadGameHost<'_> {
    fn view_host(&self) -> &dyn ViewHost {
        &RuntimeViewHost
    }

    fn priority_status(&self, viewer: Viewer) -> Result<PriorityStatus, Error> {
        self.0.priority_status(viewer)
    }

    fn observe_viewer(&self, viewer: Viewer) -> Result<np_rules_view::Observation, Error> {
        self.0.observe(viewer)
    }

    fn quote_payment(
        &self,
        viewer: Viewer,
        request: &PaymentQuoteRequest,
    ) -> Result<PaymentQuoteSummary, Error> {
        self.0.quote_payment(viewer, request).map(convert_quote)
    }

    fn decision_owner(&self) -> Option<SeatId> {
        self.0.decision_owner()
    }

    fn submit_command(&mut self, _command: &Command) -> Result<SubmitTransition, Error> {
        Err(Error::new(
            ErrorCode::InvalidState,
            "Read-only browser host cannot submit commands",
        ))
    }

    fn is_over(&self) -> bool {
        self.0.is_over()
    }

    fn edit_priority(
        &mut self,
        _viewer: Viewer,
        _edit: &PriorityEdit,
    ) -> Result<PriorityStatus, Error> {
        Err(Error::new(
            ErrorCode::InvalidState,
            "Read-only browser host cannot edit priority",
        ))
    }
}

pub(super) struct MutGameHost<'a>(pub(super) &'a mut Game);

impl BrowserGameHost for MutGameHost<'_> {
    fn view_host(&self) -> &dyn ViewHost {
        &RuntimeViewHost
    }

    fn priority_status(&self, viewer: Viewer) -> Result<PriorityStatus, Error> {
        self.0.priority_status(viewer)
    }

    fn observe_viewer(&self, viewer: Viewer) -> Result<np_rules_view::Observation, Error> {
        self.0.observe(viewer)
    }

    fn quote_payment(
        &self,
        viewer: Viewer,
        request: &PaymentQuoteRequest,
    ) -> Result<PaymentQuoteSummary, Error> {
        self.0.quote_payment(viewer, request).map(convert_quote)
    }

    fn decision_owner(&self) -> Option<SeatId> {
        self.0.decision_owner()
    }

    fn submit_command(&mut self, command: &Command) -> Result<SubmitTransition, Error> {
        let transition = self.0.submit(command)?;
        Ok(SubmitTransition {
            revision: transition.revision,
            events: transition.events,
        })
    }

    fn is_over(&self) -> bool {
        self.0.is_over()
    }

    fn edit_priority(
        &mut self,
        viewer: Viewer,
        edit: &PriorityEdit,
    ) -> Result<PriorityStatus, Error> {
        self.0.edit_priority(viewer, edit)
    }
}
