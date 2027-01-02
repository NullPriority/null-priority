//! Host boundary trait decoupling `np-rules-combat` from unextracted `np-rules-native` modules.
//!
//! All calls into `layers`, `events`, `actions`, `scheduler`, and non-trivial `state`
//! mutations flow through [`CombatHost`], keeping `np-rules-combat` pure, deterministic,
//! `#![forbid(unsafe_code)]`, and free of circular dependencies.

use std::collections::BTreeMap;

pub use crate::actions::TargetContext;
use crate::artifacts::quantity::{PublicCondition, QueryQuantity};
use crate::artifacts::{AbilityDefinition, Catalog, Keyword, ObjectPredicate, TargetRequirement};
use crate::combat::attack_events::{AttackDeclaration, DeclaredBlockPair};
use crate::combat::enlist::EnlistReceipt;
use crate::combat::AttackAssignment;
use crate::events::{CommittedTapCause, EventError, EventId, EventKind};
use crate::layers::CharacteristicFacts;
use crate::state::{Card, ManaPool, ObjectRef, SeatId, State, StateError};
use crate::wire::{Error, Target};

pub use np_card_program::layer_spec::Modifier;

/// Read stage passed to `read_quantity_wide`.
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

/// Owned active-abilities snapshot returned across the object-safe `CombatHost` boundary.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct ActiveAbilities {
    pub registry_owner: String,
    pub programs: Vec<AbilityDefinition>,
}

/// Object-safe boundary into unextracted `np-rules-native` subsystems
/// (`layers`, `events`, `actions`, `scheduler`, and `state` mutations).
pub trait CombatHost {
    // --- Layers / characteristics ---

    fn protection_for_existing_attachment(
        &self,
        state: &State,
        catalog: &Catalog,
        target: ObjectRef,
        attachment: ObjectRef,
        is_aura_or_equipment: bool,
    ) -> Result<Option<Vec<crate::artifacts::protection::ProtectionQuality>>, Error>;

    fn ability_available(
        &self,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
        ability: &str,
    ) -> Result<bool, Error>;

    fn current_characteristics(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<CharacteristicFacts>, Error>;

    fn effective_creature(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<EffectiveCreature>, Error>;

    fn active_source_abilities(
        &self,
        state: &State,
        catalog: &Catalog,
        object: ObjectRef,
    ) -> Result<Option<ActiveAbilities>, Error>;

    fn player_has_protection_from_opponents(
        &self,
        state: &State,
        catalog: &Catalog,
        seat: SeatId,
    ) -> Result<bool, Error>;

    fn public_condition_holds(
        &self,
        state: &State,
        catalog: &Catalog,
        condition: &PublicCondition,
        ctx: MatchContext,
        subject: Option<ObjectRef>,
    ) -> Result<bool, Error>;

    fn has_granted_enchant_creature(&self, state: &State, source: ObjectRef) -> bool;

    fn granted_as_unblocked(
        &self,
        state: &State,
        catalog: &Catalog,
        source: ObjectRef,
    ) -> Result<bool, Error>;

    fn read_quantity_wide(
        &self,
        state: &State,
        catalog: &Catalog,
        quantity: &QueryQuantity,
        ctx: MatchContext,
        stage: ReadStage,
    ) -> Result<Option<i64>, Error>;

    fn players_attacked_by_source(
        &self,
        state: &State,
        source: ObjectRef,
    ) -> Result<Vec<SeatId>, Error>;

    fn current_creature_counts(
        &self,
        state: &State,
        catalog: &Catalog,
    ) -> Result<BTreeMap<SeatId, usize>, Error>;

    fn select_battlefield(
        &self,
        state: &State,
        catalog: &Catalog,
        predicate: &ObjectPredicate,
        ctx: MatchContext,
    ) -> Result<Vec<ObjectRef>, Error>;

    fn matches_predicate(
        &self,
        facts: &CharacteristicFacts,
        predicate: &ObjectPredicate,
        ctx: MatchContext,
    ) -> bool;

    fn matches_predicate_with_state(
        &self,
        state: &State,
        catalog: &Catalog,
        card: &Card,
        facts: &CharacteristicFacts,
        predicate: &ObjectPredicate,
        ctx: MatchContext,
    ) -> bool;

    fn attachment_flags(
        &self,
        state: &State,
        catalog: &Catalog,
        card: &Card,
    ) -> (bool, bool, bool);

    fn add_until_end_of_turn(
        &self,
        state: &mut State,
        catalog: &Catalog,
        target: ObjectRef,
        modifier: Modifier,
    ) -> Result<(), Error>;

    fn add_until_end_of_turn_set(
        &self,
        state: &mut State,
        catalog: &Catalog,
        targets: &[ObjectRef],
        modifier: Modifier,
    ) -> Result<(), Error>;

    // --- Events ---

    fn emit(&self, state: &mut State, kind: EventKind) -> Result<EventId, EventError>;

    fn emit_caused(
        &self,
        state: &mut State,
        cause: EventId,
        kind: EventKind,
    ) -> Result<EventId, EventError>;

    fn commit_ordinary_taps(
        &self,
        state: &mut State,
        catalog: &Catalog,
        objects: &[ObjectRef],
        tapped: bool,
        cause: CommittedTapCause,
    ) -> Result<Vec<EventId>, EventError>;

    fn publish_exerted(
        &self,
        state: &mut State,
        catalog: &Catalog,
        permanent: ObjectRef,
        linked_program: &str,
    ) -> Result<Option<EventId>, EventError>;

    fn publish_attack_declaration(
        &self,
        state: &mut State,
        catalog: &Catalog,
        declaration: AttackDeclaration,
        attackers: Vec<AttackAssignment>,
    ) -> Result<EventId, EventError>;

    fn publish_blocking_pairs(
        &self,
        state: &mut State,
        catalog: &Catalog,
        declaration: EventId,
        pairs: Vec<DeclaredBlockPair>,
    ) -> Result<EventId, EventError>;

    fn publish_enlisted(
        &self,
        state: &mut State,
        catalog: &Catalog,
        receipt: EnlistReceipt,
    ) -> Result<EventId, EventError>;

    fn discover_unblocked_attackers(
        &self,
        state: &mut State,
        catalog: &Catalog,
        event: EventId,
        declaration: EventId,
        attackers: &[ObjectRef],
    ) -> Result<(), EventError>;

    fn discover_effect_block(
        &self,
        state: &mut State,
        catalog: &Catalog,
        event: EventId,
        attacker: ObjectRef,
        controller: SeatId,
        attached: &[ObjectRef],
    ) -> Result<(), EventError>;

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
    ) -> Option<ObjectRef>;

    fn opponent_dealt_damage_this_turn(
        &self,
        state: &State,
        controller: SeatId,
    ) -> Result<bool, EventError>;

    // --- Actions & Scheduler ---

    fn creature_can_attack_or_use_tap(
        &self,
        state: &State,
        actor: SeatId,
        card: &Card,
        has_haste: bool,
    ) -> Result<bool, Error>;

    fn target_is_legal(
        &self,
        state: &State,
        catalog: &Catalog,
        context: TargetContext,
        requirement: &TargetRequirement,
        target: &Target,
    ) -> Result<bool, Error>;

    fn apnap_order(&self, state: &State) -> Vec<SeatId>;

    // --- State runtime mutations / queries ---

    fn attached_goaders(
        &self,
        state: &State,
        catalog: &Catalog,
        card: &Card,
    ) -> Result<Vec<SeatId>, Error>;

    fn set_tapped(
        &self,
        state: &mut State,
        reference: ObjectRef,
        tapped: bool,
    ) -> Result<(), StateError>;

    fn exert_permanent(&self, state: &mut State, reference: ObjectRef) -> Result<(), StateError>;

    fn spend_mana(
        &self,
        state: &mut State,
        seat: SeatId,
        total: ManaPool,
        creature_only: ManaPool,
    ) -> Result<(), StateError>;

    fn run_transaction(
        &self,
        state: &mut State,
        body: &mut dyn FnMut(&mut State) -> Result<(), Error>,
    ) -> Result<(), Error>;
}

/// Borrowed read frame pairing immutable state, catalog, and [`CombatHost`].
#[derive(Clone, Copy)]
pub struct CharacteristicRead<'a> {
    state: &'a State,
    catalog: &'a Catalog,
    host: &'a dyn CombatHost,
}

impl<'a> CharacteristicRead<'a> {
    #[inline]
    pub fn new(state: &'a State, catalog: &'a Catalog, host: &'a dyn CombatHost) -> Self {
        Self { state, catalog, host }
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
    pub fn host(&self) -> &'a dyn CombatHost {
        self.host
    }

    #[inline]
    pub fn current(&self, object: ObjectRef) -> Result<Option<CharacteristicFacts>, Error> {
        self.host.current_characteristics(self.state, self.catalog, object)
    }

    #[inline]
    pub fn protection_for_existing_attachment(
        &self,
        target: ObjectRef,
        attachment: ObjectRef,
        is_aura_or_equipment: bool,
    ) -> Result<Option<Vec<crate::artifacts::protection::ProtectionQuality>>, Error> {
        self.host.protection_for_existing_attachment(
            self.state,
            self.catalog,
            target,
            attachment,
            is_aura_or_equipment,
        )
    }

    #[inline]
    pub fn ability_available(&self, source: ObjectRef, ability: &str) -> Result<bool, Error> {
        self.host.ability_available(self.state, self.catalog, source, ability)
    }
}

#[cfg(test)]
pub(crate) struct TestStubHost;

#[cfg(test)]
impl CombatHost for TestStubHost {
    fn protection_for_existing_attachment(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _target: ObjectRef,
        _attachment: ObjectRef,
        _is_aura_or_equipment: bool,
    ) -> Result<Option<Vec<crate::artifacts::protection::ProtectionQuality>>, Error> {
        unimplemented!("requires np-rules-native runtime")
    }
    fn ability_available(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _source: ObjectRef,
        _ability: &str,
    ) -> Result<bool, Error> {
        unimplemented!("requires np-rules-native runtime")
    }
    fn current_characteristics(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _object: ObjectRef,
    ) -> Result<Option<CharacteristicFacts>, Error> {
        unimplemented!("requires np-rules-native runtime")
    }
    fn effective_creature(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _object: ObjectRef,
    ) -> Result<Option<EffectiveCreature>, Error> {
        unimplemented!("requires np-rules-native runtime")
    }
    fn active_source_abilities(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _object: ObjectRef,
    ) -> Result<Option<ActiveAbilities>, Error> {
        unimplemented!("requires np-rules-native runtime")
    }
    fn player_has_protection_from_opponents(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _seat: SeatId,
    ) -> Result<bool, Error> {
        unimplemented!("requires np-rules-native runtime")
    }
    fn public_condition_holds(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _condition: &PublicCondition,
        _ctx: MatchContext,
        _subject: Option<ObjectRef>,
    ) -> Result<bool, Error> {
        unimplemented!("requires np-rules-native runtime")
    }
    fn has_granted_enchant_creature(&self, _state: &State, _source: ObjectRef) -> bool {
        false
    }
    fn granted_as_unblocked(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _source: ObjectRef,
    ) -> Result<bool, Error> {
        Ok(false)
    }
    fn read_quantity_wide(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _quantity: &QueryQuantity,
        _ctx: MatchContext,
        _stage: ReadStage,
    ) -> Result<Option<i64>, Error> {
        unimplemented!("requires np-rules-native runtime")
    }
    fn players_attacked_by_source(
        &self,
        _state: &State,
        _source: ObjectRef,
    ) -> Result<Vec<SeatId>, Error> {
        Ok(Vec::new())
    }
    fn current_creature_counts(
        &self,
        _state: &State,
        _catalog: &Catalog,
    ) -> Result<BTreeMap<SeatId, usize>, Error> {
        unimplemented!("requires np-rules-native runtime")
    }
    fn select_battlefield(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _predicate: &ObjectPredicate,
        _ctx: MatchContext,
    ) -> Result<Vec<ObjectRef>, Error> {
        unimplemented!("requires np-rules-native runtime")
    }
    fn matches_predicate(
        &self,
        facts: &CharacteristicFacts,
        predicate: &ObjectPredicate,
        _ctx: MatchContext,
    ) -> bool {
        if !predicate.zones.is_empty() && !predicate.zones.contains(&facts.zone) {
            return false;
        }
        if predicate.types_all.iter().any(|t| !facts.types.contains(t)) {
            return false;
        }
        if let Some(bound) = &predicate.power {
            let Some(power) = facts.power else {
                return false;
            };
            match bound {
                crate::artifacts::PowerBound::AtMost(max) if power > *max => return false,
                crate::artifacts::PowerBound::AtLeast(min) if power < *min => return false,
                _ => {}
            }
        }
        true
    }
    fn matches_predicate_with_state(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _card: &Card,
        facts: &CharacteristicFacts,
        predicate: &ObjectPredicate,
        ctx: MatchContext,
    ) -> bool {
        self.matches_predicate(facts, predicate, ctx)
    }
    fn attachment_flags(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _card: &Card,
    ) -> (bool, bool, bool) {
        (false, false, false)
    }
    fn add_until_end_of_turn(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _target: ObjectRef,
        _modifier: Modifier,
    ) -> Result<(), Error> {
        unimplemented!("requires np-rules-native runtime")
    }
    fn add_until_end_of_turn_set(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _targets: &[ObjectRef],
        _modifier: Modifier,
    ) -> Result<(), Error> {
        unimplemented!("requires np-rules-native runtime")
    }
    fn emit(&self, _state: &mut State, _kind: EventKind) -> Result<EventId, EventError> {
        unimplemented!("requires np-rules-native runtime")
    }
    fn emit_caused(
        &self,
        _state: &mut State,
        _cause: EventId,
        _kind: EventKind,
    ) -> Result<EventId, EventError> {
        unimplemented!("requires np-rules-native runtime")
    }
    fn commit_ordinary_taps(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _objects: &[ObjectRef],
        _tapped: bool,
        _cause: CommittedTapCause,
    ) -> Result<Vec<EventId>, EventError> {
        unimplemented!("requires np-rules-native runtime")
    }
    fn publish_exerted(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _permanent: ObjectRef,
        _linked_program: &str,
    ) -> Result<Option<EventId>, EventError> {
        unimplemented!("requires np-rules-native runtime")
    }
    fn publish_attack_declaration(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _declaration: AttackDeclaration,
        _attackers: Vec<AttackAssignment>,
    ) -> Result<EventId, EventError> {
        unimplemented!("requires np-rules-native runtime")
    }
    fn publish_blocking_pairs(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _declaration: EventId,
        _pairs: Vec<DeclaredBlockPair>,
    ) -> Result<EventId, EventError> {
        unimplemented!("requires np-rules-native runtime")
    }
    fn publish_enlisted(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _receipt: EnlistReceipt,
    ) -> Result<EventId, EventError> {
        unimplemented!("requires np-rules-native runtime")
    }
    fn discover_unblocked_attackers(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _event: EventId,
        _declaration: EventId,
        _attackers: &[ObjectRef],
    ) -> Result<(), EventError> {
        unimplemented!("requires np-rules-native runtime")
    }
    fn discover_effect_block(
        &self,
        _state: &mut State,
        _catalog: &Catalog,
        _event: EventId,
        _attacker: ObjectRef,
        _controller: SeatId,
        _attached: &[ObjectRef],
    ) -> Result<(), EventError> {
        unimplemented!("requires np-rules-native runtime")
    }
    fn bound_enlist_donor(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _cause: EventId,
        _source: ObjectRef,
        _controller: SeatId,
        _definition: &str,
        _program: &str,
        _require_live: bool,
    ) -> Option<ObjectRef> {
        None
    }
    fn opponent_dealt_damage_this_turn(
        &self,
        _state: &State,
        _controller: SeatId,
    ) -> Result<bool, EventError> {
        Ok(false)
    }
    fn creature_can_attack_or_use_tap(
        &self,
        _state: &State,
        _actor: SeatId,
        _card: &Card,
        _has_haste: bool,
    ) -> Result<bool, Error> {
        unimplemented!("requires np-rules-native runtime")
    }
    fn target_is_legal(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _context: TargetContext,
        _requirement: &TargetRequirement,
        _target: &Target,
    ) -> Result<bool, Error> {
        unimplemented!("requires np-rules-native runtime")
    }
    fn apnap_order(&self, _state: &State) -> Vec<SeatId> {
        unimplemented!("requires np-rules-native runtime")
    }
    fn attached_goaders(
        &self,
        _state: &State,
        _catalog: &Catalog,
        _card: &Card,
    ) -> Result<Vec<SeatId>, Error> {
        Ok(Vec::new())
    }
    fn set_tapped(
        &self,
        _state: &mut State,
        _reference: ObjectRef,
        _tapped: bool,
    ) -> Result<(), StateError> {
        unimplemented!("requires np-rules-native runtime")
    }
    fn exert_permanent(&self, _state: &mut State, _reference: ObjectRef) -> Result<(), StateError> {
        unimplemented!("requires np-rules-native runtime")
    }
    fn spend_mana(
        &self,
        _state: &mut State,
        _seat: SeatId,
        _total: ManaPool,
        _creature_only: ManaPool,
    ) -> Result<(), StateError> {
        unimplemented!("requires np-rules-native runtime")
    }
    fn run_transaction(
        &self,
        _state: &mut State,
        _body: &mut dyn FnMut(&mut State) -> Result<(), Error>,
    ) -> Result<(), Error> {
        unimplemented!("requires np-rules-native runtime")
    }
}
