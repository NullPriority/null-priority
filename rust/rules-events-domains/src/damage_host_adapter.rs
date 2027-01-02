//! Zero-cost adapter bridging [`EventsDomainsHost`] to
//! [`np_rules_events_damage::host::EventsDamageHost`] so downstream crates keep
//! implementing only `EventsDomainsHost` with zero edits.

use crate::events::{CounterAmountUpdate, DamageSource, EventError, EventId};
use crate::game::artifacts::{CardType, Catalog};
use crate::game::layers::CharacteristicFacts;
use crate::game::state::{ObjectRef, SeatId, State, StateError};
use crate::game::wire::Error;
use crate::host::EventsDomainsHost;
use np_card_program::artifacts::damage_rules::PreventionProhibition;
use np_card_program::artifacts::trigger::LifeDirection;
use np_rules_events_damage::host::{ActiveAbilities, AttachmentLink, EventsDamageHost};
use np_rules_state_data::events::damage::{CounterRemovalSpec, DamageModifier, DamageProposal, DamageTarget, ModifierId};
use np_rules_state_data::events::modifiers::{CatalogModifier, ScopedPreventionRule};

pub(crate) struct DamageHostAdapter<'a>(pub(crate) &'a dyn EventsDomainsHost);

impl EventsDamageHost for DamageHostAdapter<'_> {
    fn current_characteristics(&self, s: &State, c: &Catalog, o: ObjectRef) -> Result<Option<CharacteristicFacts>, Error> {
        self.0.current_characteristics(s, c, o)
    }
    fn active_source_abilities(&self, s: &State, c: &Catalog, o: ObjectRef) -> Result<Option<ActiveAbilities>, Error> {
        Ok(self.0.active_source_abilities(s, c, o)?.map(|a| ActiveAbilities { registry_owner: a.registry_owner, programs: a.programs }))
    }
    fn player_has_protection_from_opponents(&self, s: &State, c: &Catalog, seat: SeatId) -> Result<bool, Error> {
        self.0.player_has_protection_from_opponents(s, c, seat)
    }
    fn current_attackers(&self, s: &State) -> Vec<ObjectRef> { self.0.current_attackers(s) }
    fn current_object_attachment(&self, s: &State, src: ObjectRef) -> Result<Option<AttachmentLink>, Error> {
        Ok(self.0.current_object_attachment(s, src)?.map(|l| AttachmentLink { source: l.source, recipient: l.recipient }))
    }
    fn gather_with_counter_removals(&self, s: &State, c: &Catalog, p: &[DamageProposal], a: &[DamageModifier]) -> Result<(Vec<CatalogModifier>, Vec<(ModifierId, CounterRemovalSpec)>), EventError> {
        self.0.gather_with_counter_removals(s, c, p, a)
    }
    fn gather_prevention_prohibitions(&self, s: &State, c: &Catalog) -> Result<Vec<(SeatId, PreventionProhibition)>, EventError> {
        self.0.gather_prevention_prohibitions(s, c)
    }
    fn gather_scoped_prevention_prohibitions(&self, s: &State, c: &Catalog, p: &[DamageProposal], a: &[DamageModifier]) -> Result<Vec<ScopedPreventionRule>, EventError> {
        self.0.gather_scoped_prevention_prohibitions(s, c, p, a)
    }
    fn is_goaded_including_attached(&self, s: &State, c: &Catalog, o: ObjectRef) -> Result<bool, Error> {
        self.0.is_goaded_including_attached(s, c, o)
    }
    fn catalog_modifier_matches_with_subtypes(&self, p: &CatalogModifier, src: DamageSource, combat: bool, to: Option<ObjectRef>, tc: SeatId, tp: bool, tt: &[CardType], ts: bool, ta: bool, tsub: &[String]) -> bool {
        self.0.catalog_modifier_matches_with_subtypes(p, src, combat, to, tc, tp, tt, ts, ta, tsub)
    }
    fn live_soulbond_partner(&self, s: &State, c: &Catalog, r: ObjectRef) -> Result<Option<ObjectRef>, Error> {
        self.0.live_soulbond_partner(s, c, r)
    }
    fn discover_dealt(&self, s: &mut State, c: &Catalog, e: EventId, t: DamageTarget, combat: bool) -> Result<(), EventError> {
        self.0.discover_dealt(s, c, e, t, combat)
    }
    fn discover_life(&self, s: &mut State, c: &Catalog, e: EventId, seat: SeatId, d: LifeDirection) -> Result<(), EventError> {
        self.0.discover_life(s, c, e, seat, d)
    }
    fn commit_ordered_counter_amounts(&self, s: &mut State, u: &[np_rules_events_damage::events::CounterAmountUpdate]) -> Result<(), StateError> {
        let converted: Vec<CounterAmountUpdate> = u.iter().map(|x| CounterAmountUpdate {
            object: x.object,
            counter: x.counter,
            before: x.before,
            after: x.after,
        }).collect();
        self.0.commit_ordered_counter_amounts(s, &converted)
    }
    fn remove_counters_of_name(&self, s: &mut State, o: ObjectRef, n: &str, amt: u32) -> Result<u32, StateError> {
        self.0.remove_counters_of_name(s, o, n, amt)
    }
    fn add_counters(&self, s: &mut State, o: ObjectRef, n: &str, amt: u32) -> Result<u32, StateError> {
        self.0.add_counters(s, o, n, amt)
    }
    fn mill_with_cause(&self, s: &mut State, c: &Catalog, owner: SeatId, count: usize, cause: EventId) -> Result<(), EventError> {
        self.0.mill_with_cause(s, c, owner, count, cause)
    }
    fn create_and_publish_tokens(&self, s: &mut State, c: &Catalog, ctrl: SeatId, tok: &str, count: usize) -> Result<(), EventError> {
        self.0.create_and_publish_tokens(s, c, ctrl, tok, count)
    }
}
