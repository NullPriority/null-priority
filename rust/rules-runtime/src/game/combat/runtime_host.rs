//! Zero-sized host adapter wiring `np-rules-combat` back into `np-rules-native`.

use std::collections::BTreeMap;

use np_rules_combat::combat::{
    AttackAssignment,
    attack_events::{AttackDeclaration, DeclaredBlockPair},
    enlist::EnlistReceipt,
};
use np_rules_combat::host::{
    ActiveAbilities, CombatHost, EffectiveCreature, MatchContext, Modifier, ReadStage,
};

use crate::game::{
    actions,
    artifacts::{
        Catalog, ObjectPredicate, TargetRequirement,
        protection::ProtectionQuality,
        quantity::{PublicCondition, QueryQuantity},
    },
    events::{self, CommittedTapCause, EventError, EventId, EventKind},
    layers,
    scheduler,
    state::{
        Card, ManaPool, ObjectRef, SeatId, State, StateError, StateGoadExt as _,
        StateManaExt as _, StateObjectsExt as _, StateObjectsPureExt as _, StateTransactionExt as _,
    },
    wire::{Error, Target},
};

pub(crate) struct RuntimeCombatHost;

impl CombatHost for RuntimeCombatHost {
    // --- Layers / characteristics ---

    fn protection_for_existing_attachment(
        &self,
        state: &State,
        catalog: &Catalog,
        target: ObjectRef,
        attachment: ObjectRef,
        is_aura_or_equipment: bool,
    ) -> Result<Option<Vec<ProtectionQuality>>, Error> {
        layers::CharacteristicRead::new(state, catalog).protection_for_existing_attachment(
            target,
            attachment,
            is_aura_or_equipment,
        )
    }

    fn ability_available(
        &self,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
        ability: &str,
    ) -> Result<bool, Error> {
        layers::CharacteristicRead::new(state, catalog).ability_available(source, ability)
    }

    fn current_characteristics(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<np_rules_state_data::layers::CharacteristicFacts>, Error> {
        layers::current_characteristics(state, catalog, object)
    }

    fn effective_creature(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<EffectiveCreature>, Error> {
        Ok(layers::effective_creature(state, catalog, object)?.map(|c| EffectiveCreature {
            power: c.power,
            toughness: c.toughness,
            keywords: c.keywords,
        }))
    }

    fn active_source_abilities(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<ActiveAbilities>, Error> {
        Ok(
            layers::active_source_abilities(&layers::CharacteristicRead::new(state, catalog), object)?
                .map(|a| ActiveAbilities {
                    registry_owner: a.registry_owner.id.clone(),
                    programs: a.programs.into_iter().cloned().collect(),
                }),
        )
    }

    fn player_has_protection_from_opponents(
        &self,
        state: &State,
        catalog: &Catalog,
        seat: SeatId,
    ) -> Result<bool, Error> {
        layers::player_has_protection_from_opponents(
            &layers::CharacteristicRead::new(state, catalog),
            seat,
        )
    }

    fn public_condition_holds(
        &self,
        state: &State,
        catalog: &Catalog,
        condition: &PublicCondition,
        ctx: MatchContext,
        subject: Option<ObjectRef>,
    ) -> Result<bool, Error> {
        layers::public_condition_holds(
            state,
            catalog,
            condition,
            layers::MatchContext {
                controller: ctx.controller,
                source: ctx.source,
            },
            subject,
        )
    }

    fn has_granted_enchant_creature(&self, state: &State, source: ObjectRef) -> bool {
        layers::has_granted_enchant_creature(state, source)
    }

    fn granted_as_unblocked(
        &self,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
    ) -> Result<bool, Error> {
        layers::granted_as_unblocked(&layers::CharacteristicRead::new(state, catalog), source)
    }

    fn read_quantity_wide(
        &self,
        state: &State,
        catalog: &Catalog,
        quantity: &QueryQuantity,
        ctx: MatchContext,
        stage: ReadStage,
    ) -> Result<Option<i64>, Error> {
        layers::read_quantity_wide(
            state,
            catalog,
            quantity,
            layers::MatchContext {
                controller: ctx.controller,
                source: ctx.source,
            },
            match stage {
                ReadStage::StablePublic => layers::ReadStage::StablePublic,
                ReadStage::Complete => layers::ReadStage::Complete,
            },
        )
    }

    fn players_attacked_by_source(
        &self,
        state: &State,
        source: ObjectRef,
    ) -> Result<Vec<SeatId>, Error> {
        Ok(layers::players_attacked_by_source(state, source)?
            .into_iter()
            .collect())
    }

    fn current_creature_counts(
        &self,
        state: &State,
        catalog: &Catalog,
    ) -> Result<BTreeMap<SeatId, usize>, Error> {
        Ok(layers::current_creature_counts(state, catalog)?
            .into_iter()
            .map(|(seat, count)| (seat, usize::try_from(count).unwrap_or(0)))
            .collect())
    }

    fn select_battlefield(
        &self,
        state: &State,
        catalog: &Catalog,
        predicate: &ObjectPredicate,
        ctx: MatchContext,
    ) -> Result<Vec<ObjectRef>, Error> {
        layers::select_battlefield(
            state,
            catalog,
            predicate,
            layers::MatchContext {
                controller: ctx.controller,
                source: ctx.source,
            },
        )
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

    fn matches_predicate_with_state(
        &self,
        state: &State,
        catalog: &Catalog,
        card: &Card,
        facts: &np_rules_state_data::layers::CharacteristicFacts,
        predicate: &ObjectPredicate,
        ctx: MatchContext,
    ) -> bool {
        layers::predicates::matches_with_state(
            state,
            catalog,
            card,
            facts,
            predicate,
            layers::MatchContext {
                controller: ctx.controller,
                source: ctx.source,
            },
        )
    }

    fn attachment_flags(
        &self,
        state: &State,
        catalog: &Catalog,
        card: &Card,
    ) -> (bool, bool, bool) {
        layers::predicates::attachment_flags(state, catalog, card)
    }

    fn add_until_end_of_turn(
        &self,
        state: &mut State,
        catalog: &Catalog,
        target: ObjectRef,
        modifier: Modifier,
    ) -> Result<(), Error> {
        layers::add_until_end_of_turn(state, catalog, target, modifier)
    }

    fn add_until_end_of_turn_set(
        &self,
        state: &mut State,
        catalog: &Catalog,
        targets: &[ObjectRef],
        modifier: Modifier,
    ) -> Result<(), Error> {
        layers::add_until_end_of_turn_set(state, catalog, targets, modifier)
    }

    // --- Events ---

    fn emit(&self, state: &mut State, kind: EventKind) -> Result<EventId, EventError> {
        events::emit(state, kind)
    }

    fn emit_caused(
        &self,
        state: &mut State,
        cause: EventId,
        kind: EventKind,
    ) -> Result<EventId, EventError> {
        events::emit_caused(state, cause, kind)
    }

    fn commit_ordinary_taps(
        &self,
        state: &mut State,
        catalog: &Catalog,
        objects: &[ObjectRef],
        tapped: bool,
        cause: CommittedTapCause,
    ) -> Result<Vec<EventId>, EventError> {
        events::commit_ordinary_taps(state, catalog, objects, tapped, cause)
    }

    fn publish_exerted(
        &self,
        state: &mut State,
        catalog: &Catalog,
        permanent: ObjectRef,
        linked_program: &str,
    ) -> Result<Option<EventId>, EventError> {
        events::publish_exerted(state, catalog, permanent, linked_program)
    }

    fn publish_attack_declaration(
        &self,
        state: &mut State,
        catalog: &Catalog,
        declaration: AttackDeclaration,
        attackers: Vec<AttackAssignment>,
    ) -> Result<EventId, EventError> {
        events::publish_attack_declaration(state, catalog, declaration, attackers)
    }

    fn publish_blocking_pairs(
        &self,
        state: &mut State,
        catalog: &Catalog,
        declaration: EventId,
        pairs: Vec<DeclaredBlockPair>,
    ) -> Result<EventId, EventError> {
        events::publish_blocking_pairs(state, catalog, declaration, pairs)
    }

    fn publish_enlisted(
        &self,
        state: &mut State,
        catalog: &Catalog,
        receipt: EnlistReceipt,
    ) -> Result<EventId, EventError> {
        events::publish_enlisted(state, catalog, receipt)
    }

    fn discover_unblocked_attackers(
        &self,
        state: &mut State,
        catalog: &Catalog,
        event: EventId,
        declaration: EventId,
        attackers: &[ObjectRef],
    ) -> Result<(), EventError> {
        events::discover_unblocked_attackers(state, catalog, event, declaration, attackers)
    }

    fn discover_effect_block(
        &self,
        state: &mut State,
        catalog: &Catalog,
        event: EventId,
        attacker: ObjectRef,
        controller: SeatId,
        attached: &[ObjectRef],
    ) -> Result<(), EventError> {
        events::occurrences::discover_effect_block(
            state,
            catalog,
            event,
            attacker,
            controller,
            attached,
        )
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
        events::bound_enlist_donor(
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

    fn opponent_dealt_damage_this_turn(
        &self,
        state: &State,
        controller: SeatId,
    ) -> Result<bool, EventError> {
        events::opponent_dealt_damage_this_turn(state, controller)
    }

    // --- Actions & Scheduler ---

    fn creature_can_attack_or_use_tap(
        &self,
        state: &State,
        actor: SeatId,
        card: &Card,
        has_haste: bool,
    ) -> Result<bool, Error> {
        actions::creature_can_attack_or_use_tap(state, actor, card, has_haste)
    }

    fn target_is_legal(
        &self,
        state: &State,
        catalog: &Catalog,
        context: np_rules_combat::host::TargetContext,
        requirement: &TargetRequirement,
        target: &Target,
    ) -> Result<bool, Error> {
        let rt_ctx = actions::TargetContext {
            actor: context.actor,
            source: context.source,
            source_stack: context.source_stack,
        };
        actions::target_is_legal(state, catalog, rt_ctx, requirement, target)
    }

    fn apnap_order(&self, state: &State) -> Vec<SeatId> {
        scheduler::apnap_order(state)
    }

    // --- State runtime mutations / queries ---

    fn attached_goaders(
        &self,
        state: &State,
        catalog: &Catalog,
        card: &Card,
    ) -> Result<Vec<SeatId>, Error> {
        state.attached_goaders(catalog, card.reference())
    }

    fn set_tapped(
        &self,
        state: &mut State,
        reference: ObjectRef,
        tapped: bool,
    ) -> Result<(), StateError> {
        state.set_tapped(reference, tapped)
    }

    fn exert_permanent(&self, state: &mut State, reference: ObjectRef) -> Result<(), StateError> {
        state.exert_permanent(reference)
    }

    fn spend_mana(
        &self,
        state: &mut State,
        seat: SeatId,
        total: ManaPool,
        creature_only: ManaPool,
    ) -> Result<(), StateError> {
        state.spend_mana(seat, total, creature_only)
    }

    fn run_transaction(
        &self,
        state: &mut State,
        body: &mut dyn FnMut(&mut State) -> Result<(), Error>,
    ) -> Result<(), Error> {
        let mut tx = state.stage_transaction();
        let res = body(tx.state_mut());
        if res.is_ok() {
            tx.commit();
        }
        res
    }
}
