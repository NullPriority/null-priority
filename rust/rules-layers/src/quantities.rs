//! Facade delegating authoritative quantity/condition evaluation to
//! `np-rules-layers-queries` while preserving `np-rules-layers`'s exact public API.

use std::collections::BTreeMap;

use np_rules_layers_queries::{
    CharacteristicReader, EarlyQueryFacts, LayersQueriesHost, quantities as inner,
};
use np_rules_state_data::artifacts::quantity::{
    EffectiveStat, PlayerMaximumMetric, PublicCondition, QuantityModifier, QueryQuantity,
};
use np_rules_state_data::artifacts::{CardType, Catalog, ObjectPredicate};
use np_rules_state_data::state::{Card, ObjectRef, SeatId, State, Zone};
use np_rules_state_data::wire::Error;

pub use np_rules_layers_queries::quantities::{
    BASIC_LAND_TYPES, ExtendedReduction, ReadStage, count_devotion, current_turn_events,
    distinct_attackers_this_turn, players_attacked_by_source,
};

use super::facts::{CharacteristicFacts, CharacteristicRead, battlefield_card, effective_creature};
use super::forms::early_facts;
use super::host::LayerHost;
use super::predicates::{ExtendedObjectFilters, MatchContext, PredicateFacts, matches, select_battlefield};

struct FrameAdapter<'a, 'b>(&'b CharacteristicRead<'a>);

impl<'a> CharacteristicReader<'a> for FrameAdapter<'a, '_> {
    fn host(&self) -> &'a dyn LayerHost {
        self.0.host()
    }

    fn state(&self) -> &'a State {
        self.0.state()
    }

    fn catalog(&self) -> &'a Catalog {
        self.0.catalog()
    }

    fn current(&self, target: ObjectRef) -> Result<Option<CharacteristicFacts>, Error> {
        self.0.current(target)
    }
}

struct OwnedFrame<'a>(CharacteristicRead<'a>);

impl<'a> CharacteristicReader<'a> for OwnedFrame<'a> {
    fn host(&self) -> &'a dyn LayerHost {
        self.0.host()
    }

    fn state(&self) -> &'a State {
        self.0.state()
    }

    fn catalog(&self) -> &'a Catalog {
        self.0.catalog()
    }

    fn current(&self, target: ObjectRef) -> Result<Option<CharacteristicFacts>, Error> {
        self.0.current(target)
    }
}

struct QueriesBridge;

impl LayersQueriesHost for QueriesBridge {
    fn open_frame<'a>(
        &self,
        host: &'a dyn LayerHost,
        state: &'a State,
        catalog: &'a Catalog,
    ) -> Box<dyn CharacteristicReader<'a> + 'a> {
        Box::new(OwnedFrame(CharacteristicRead::new(host, state, catalog)))
    }

    fn battlefield_card<'s>(
        &self,
        host: &dyn LayerHost,
        state: &'s State,
        reference: ObjectRef,
    ) -> Result<Option<&'s Card>, Error> {
        battlefield_card(host, state, reference)
    }

    fn early_facts(
        &self,
        host: &dyn LayerHost,
        state: &State,
        catalog: &Catalog,
        card: &Card,
    ) -> Result<EarlyQueryFacts, Error> {
        let early = early_facts(host, state, catalog, card)?;
        let name = early.name().to_owned();
        let mana_value = early.mana_value();
        Ok(EarlyQueryFacts {
            name,
            types: early.types.into_owned(),
            subtypes: early.subtypes.into_owned(),
            colors: early.colors.into_owned(),
            all_creature_types: early.all_creature_types,
            mana_value,
        })
    }

    fn effective_creature(
        &self,
        host: &dyn LayerHost,
        state: &State,
        catalog: &Catalog,
        target: ObjectRef,
    ) -> Result<Option<np_rules_layers_queries::EffectiveCreature>, Error> {
        effective_creature(host, state, catalog, target)
    }

    fn matches_early_predicate(
        &self,
        host: &dyn LayerHost,
        state: &State,
        catalog: &Catalog,
        card: &Card,
        predicate: &ObjectPredicate,
        context: MatchContext,
        include_attachment_facts: Option<bool>,
    ) -> Result<bool, Error> {
        let early = early_facts(host, state, catalog, card)?;
        let need_attachments = include_attachment_facts.unwrap_or_else(|| {
            ExtendedObjectFilters::from_object_predicate(predicate).needs_attachment_facts()
        });
        Ok(PredicateFacts::before_modifiers_with_state(
            host,
            state,
            catalog,
            card,
            &early,
            need_attachments,
            predicate.combat_state.is_some(),
            context.source,
        )
        .matches(predicate, context))
    }

    fn matches_facts(
        &self,
        facts: &CharacteristicFacts,
        predicate: &ObjectPredicate,
        context: MatchContext,
    ) -> bool {
        matches(facts, predicate, context)
    }

    fn select_battlefield(
        &self,
        host: &dyn LayerHost,
        state: &State,
        catalog: &Catalog,
        predicate: &ObjectPredicate,
        context: MatchContext,
    ) -> Result<Vec<ObjectRef>, Error> {
        select_battlefield(host, state, catalog, predicate, context)
    }
}

pub fn read_source_stat(
    host: &dyn LayerHost,
    state: &State,
    catalog: &Catalog,
    source: ObjectRef,
    characteristic: EffectiveStat,
) -> Result<Option<i32>, Error> {
    inner::read_source_stat(&QueriesBridge, host, state, catalog, source, characteristic)
}

pub fn read_target_stat(
    host: &dyn LayerHost,
    state: &State,
    catalog: &Catalog,
    target: ObjectRef,
    characteristic: EffectiveStat,
) -> Result<Option<i32>, Error> {
    inner::read_target_stat(&QueriesBridge, host, state, catalog, target, characteristic)
}

pub fn read_quantity(
    host: &dyn LayerHost,
    state: &State,
    catalog: &Catalog,
    quantity: &QueryQuantity,
    context: MatchContext,
    stage: ReadStage,
) -> Result<Option<i32>, Error> {
    inner::read_quantity(&QueriesBridge, host, state, catalog, quantity, context, stage)
}

pub fn read_quantity_wide(
    host: &dyn LayerHost,
    state: &State,
    catalog: &Catalog,
    quantity: &QueryQuantity,
    context: MatchContext,
    stage: ReadStage,
) -> Result<Option<i64>, Error> {
    inner::read_quantity_wide(&QueriesBridge, host, state, catalog, quantity, context, stage)
}

pub fn count_zone_objects(
    host: &dyn LayerHost,
    state: &State,
    catalog: &Catalog,
    seat: Option<SeatId>,
    zone: Zone,
    predicate: &ObjectPredicate,
    context: MatchContext,
    stage: ReadStage,
) -> Result<Option<i64>, Error> {
    inner::count_zone_objects(&QueriesBridge, host, state, catalog, seat, zone, predicate, context, stage)
}

pub fn count_graveyard_distinct_types(
    host: &dyn LayerHost,
    state: &State,
    catalog: &Catalog,
    owner: SeatId,
) -> Result<Option<i64>, Error> {
    inner::count_graveyard_distinct_types(&QueriesBridge, host, state, catalog, owner)
}

pub fn count_controlled_distinct_basic_land_types(
    host: &dyn LayerHost,
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
) -> Result<Option<i64>, Error> {
    inner::count_controlled_distinct_basic_land_types(&QueriesBridge, host, state, catalog, controller)
}

pub fn reduce_extended<'a>(
    host: &dyn LayerHost,
    frame: &CharacteristicRead<'a>,
    predicate: &ObjectPredicate,
    reduction: ExtendedReduction,
    context: MatchContext,
    stage: ReadStage,
    members: impl Iterator<Item = Result<Option<&'a Card>, Error>>,
) -> Result<i64, Error> {
    let adapter = FrameAdapter(frame);
    inner::reduce_extended(&QueriesBridge, host, &adapter, predicate, reduction, context, stage, members)
}

pub fn current_creature_counts(
    host: &dyn LayerHost,
    state: &State,
    catalog: &Catalog,
) -> Result<BTreeMap<SeatId, i64>, Error> {
    inner::current_creature_counts(&QueriesBridge, host, state, catalog)
}

pub fn unique_player_maximum(
    host: &dyn LayerHost,
    state: &State,
    catalog: &Catalog,
    metric: &PlayerMaximumMetric,
) -> Result<Option<SeatId>, Error> {
    inner::unique_player_maximum(&QueriesBridge, host, state, catalog, metric)
}

pub fn controller_largest_creature_type_group(
    host: &dyn LayerHost,
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
) -> Result<u32, Error> {
    inner::controller_largest_creature_type_group(&QueriesBridge, host, state, catalog, controller)
}

pub fn public_effect_condition_holds(
    host: &dyn LayerHost,
    state: &State,
    catalog: &Catalog,
    condition: &PublicCondition,
    context: MatchContext,
    recipient: Option<ObjectRef>,
) -> Result<bool, Error> {
    inner::public_effect_condition_holds(&QueriesBridge, host, state, catalog, condition, context, recipient)
}

pub fn public_condition_holds(
    host: &dyn LayerHost,
    state: &State,
    catalog: &Catalog,
    condition: &PublicCondition,
    context: MatchContext,
    recipient: Option<ObjectRef>,
) -> Result<bool, Error> {
    inner::public_condition_holds(&QueriesBridge, host, state, catalog, condition, context, recipient)
}

pub fn quantity_stat_deltas(
    host: &dyn LayerHost,
    state: &State,
    catalog: &Catalog,
    modifier: &QuantityModifier,
    context: MatchContext,
) -> Result<Option<(i32, i32)>, Error> {
    inner::quantity_stat_deltas(&QueriesBridge, host, state, catalog, modifier, context)
}

pub(super) fn quantity_stat_deltas_excluding_recipient(
    host: &dyn LayerHost,
    state: &State,
    catalog: &Catalog,
    modifier: &QuantityModifier,
    context: MatchContext,
    excluded_recipient: Option<ObjectRef>,
) -> Result<Option<(i32, i32)>, Error> {
    inner::quantity_stat_deltas_excluding_recipient(
        &QueriesBridge,
        host,
        state,
        catalog,
        modifier,
        context,
        excluded_recipient,
    )
}

pub fn object_exceeds_reference_stats(
    host: &dyn LayerHost,
    state: &State,
    catalog: &Catalog,
    reference: ObjectRef,
    candidate: ObjectRef,
) -> Result<Option<bool>, Error> {
    inner::object_exceeds_reference_stats(&QueriesBridge, host, state, catalog, reference, candidate)
}

pub fn count_controlled_type(
    host: &dyn LayerHost,
    state: &State,
    catalog: &Catalog,
    controller: SeatId,
    card_type: CardType,
) -> Result<i32, Error> {
    inner::count_controlled_type(&QueriesBridge, host, state, catalog, controller, card_type)
}
